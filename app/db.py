"""SQLite storage: settings, articles, source status and daily digests."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any, Iterable

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS articles (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    url          TEXT UNIQUE NOT NULL,
    title        TEXT NOT NULL,
    source       TEXT,
    snippet      TEXT,
    category     TEXT,
    published_at TEXT,
    fetched_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS source_status (
    name         TEXT PRIMARY KEY,
    status       TEXT,
    item_count   INTEGER DEFAULT 0,
    checked_at   TEXT,
    error        TEXT
);

CREATE TABLE IF NOT EXISTS stories (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    digest_date  TEXT NOT NULL,
    category     TEXT,
    headline     TEXT NOT NULL,
    summary      TEXT,
    importance   REAL DEFAULT 0,
    published_at TEXT,
    url          TEXT,
    sources_json TEXT,
    links_json   TEXT
);

CREATE TABLE IF NOT EXISTS digests (
    digest_date   TEXT PRIMARY KEY,
    generated_at  TEXT NOT NULL,
    location_name TEXT,
    article_count INTEGER DEFAULT 0,
    story_count   INTEGER DEFAULT 0,
    source_count  INTEGER DEFAULT 0,
    stats_json    TEXT
);

CREATE INDEX IF NOT EXISTS idx_articles_published ON articles (published_at);
CREATE INDEX IF NOT EXISTS idx_stories_date ON stories (digest_date);
"""


def utc_now() -> datetime:
    return datetime.now(UTC)


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat(timespec="seconds")


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


@contextmanager
def connect():
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(config.DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)


# --------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------

def get_setting(key: str, default: Any = None) -> Any:
    with connect() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(key: str, value: Any) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, str(value)),
        )


def get_settings() -> dict[str, str]:
    with connect() as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
    return {row["key"]: row["value"] for row in rows}


def set_settings(values: dict[str, Any]) -> None:
    with connect() as conn:
        conn.executemany(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            [(key, str(value)) for key, value in values.items()],
        )


def get_location() -> dict[str, str] | None:
    s = get_settings()
    if not s.get("location_display"):
        return None
    return {
        "display_name": s.get("location_display", ""),
        "name": s.get("location_name", s.get("location_display", "")),
        "city": s.get("location_city", ""),
        "state": s.get("location_state", ""),
        "country": s.get("location_country", ""),
        "lat": s.get("location_lat", ""),
        "lon": s.get("location_lon", ""),
    }


# --------------------------------------------------------------------------
# Articles
# --------------------------------------------------------------------------

def upsert_articles(articles: Iterable[dict[str, Any]], fetched_at: datetime | None = None) -> int:
    fetched = iso(fetched_at or utc_now())
    rows = [
        (
            a["url"],
            a["title"],
            a.get("source") or "",
            a.get("snippet") or "",
            a.get("category") or "",
            a.get("published_at") or fetched,
            fetched,
        )
        for a in articles
        if a.get("url") and a.get("title")
    ]
    if not rows:
        return 0
    with connect() as conn:
        conn.executemany(
            """
            INSERT INTO articles
                (url, title, source, snippet, category, published_at, fetched_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(url) DO UPDATE SET
                title        = excluded.title,
                source       = excluded.source,
                snippet      = excluded.snippet,
                category     = excluded.category,
                published_at = excluded.published_at,
                fetched_at   = excluded.fetched_at
            """,
            rows,
        )
    return len(rows)


def articles_published_since(since: datetime, limit: int = 800) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM articles WHERE published_at >= ? "
            "ORDER BY published_at DESC LIMIT ?",
            (iso(since), limit),
        ).fetchall()
    return [dict(row) for row in rows]


# --------------------------------------------------------------------------
# Source status
# --------------------------------------------------------------------------

def save_source_statuses(statuses: Iterable[dict[str, Any]]) -> None:
    rows = [
        (
            s["name"],
            s.get("status", "unknown"),
            int(s.get("item_count") or 0),
            s.get("checked_at") or iso(utc_now()),
            s.get("error") or "",
        )
        for s in statuses
    ]
    if not rows:
        return
    with connect() as conn:
        conn.executemany(
            """
            INSERT INTO source_status (name, status, item_count, checked_at, error)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(name) DO UPDATE SET
                status     = excluded.status,
                item_count = excluded.item_count,
                checked_at = excluded.checked_at,
                error      = excluded.error
            """,
            rows,
        )


def get_source_statuses() -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM source_status ORDER BY name COLLATE NOCASE"
        ).fetchall()
    return [dict(row) for row in rows]


# --------------------------------------------------------------------------
# Digests
# --------------------------------------------------------------------------

def save_digest(
    digest_date: str,
    location_name: str,
    generated_at: datetime,
    article_count: int,
    stories: Iterable[dict[str, Any]],
    stats: dict[str, Any] | None = None,
) -> None:
    stories = list(stories)
    source_count = len({name for s in stories for name in s.get("sources", [])})
    with connect() as conn:
        conn.execute("DELETE FROM stories WHERE digest_date = ?", (digest_date,))
        conn.executemany(
            """
            INSERT INTO stories
                (digest_date, category, headline, summary, importance,
                 published_at, url, sources_json, links_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    digest_date,
                    s.get("category") or "",
                    s["headline"],
                    s.get("summary") or "",
                    float(s.get("importance") or 0),
                    s.get("published_at") or "",
                    s.get("url") or "",
                    json.dumps(s.get("sources", [])),
                    json.dumps(s.get("links", [])),
                )
                for s in stories
            ],
        )
        conn.execute(
            """
            INSERT INTO digests
                (digest_date, generated_at, location_name, article_count,
                 story_count, source_count, stats_json)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(digest_date) DO UPDATE SET
                generated_at  = excluded.generated_at,
                location_name = excluded.location_name,
                article_count = excluded.article_count,
                story_count   = excluded.story_count,
                source_count  = excluded.source_count,
                stats_json    = excluded.stats_json
            """,
            (
                digest_date,
                iso(generated_at),
                location_name,
                article_count,
                len(stories),
                source_count,
                json.dumps(stats or {}),
            ),
        )


def get_digest(digest_date: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT * FROM digests WHERE digest_date = ?", (digest_date,)
        ).fetchone()
        if not row:
            return None
        digest = dict(row)
        stories = conn.execute(
            "SELECT * FROM stories WHERE digest_date = ? ORDER BY importance DESC",
            (digest_date,),
        ).fetchall()
    digest["stories"] = [_story_row(dict(s)) for s in stories]
    digest["stats"] = json.loads(digest.get("stats_json") or "{}")
    return digest


def latest_digest() -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT digest_date FROM digests ORDER BY digest_date DESC LIMIT 1"
        ).fetchone()
    return get_digest(row["digest_date"]) if row else None


def _story_row(row: dict[str, Any]) -> dict[str, Any]:
    row["sources"] = json.loads(row.get("sources_json") or "[]")
    row["links"] = json.loads(row.get("links_json") or "[]")
    return row


def digest_age(digest: dict[str, Any] | None) -> timedelta | None:
    if not digest:
        return None
    generated = parse_iso(digest.get("generated_at"))
    if not generated:
        return None
    return utc_now() - generated


# --------------------------------------------------------------------------
# Maintenance
# --------------------------------------------------------------------------

def clear_news_data() -> None:
    """Remove all fetched content and digests (keeps settings/location)."""
    with connect() as conn:
        conn.execute("DELETE FROM stories")
        conn.execute("DELETE FROM digests")
        conn.execute("DELETE FROM articles")
        conn.execute("DELETE FROM source_status")


def housekeeping() -> None:
    now = utc_now()
    article_cutoff = iso(now - timedelta(days=14))
    digest_cutoff = (now - timedelta(days=30)).date().isoformat()
    with connect() as conn:
        conn.execute("DELETE FROM articles WHERE fetched_at < ?", (article_cutoff,))
        conn.execute("DELETE FROM stories WHERE digest_date < ?", (digest_cutoff,))
        conn.execute("DELETE FROM digests WHERE digest_date < ?", (digest_cutoff,))
