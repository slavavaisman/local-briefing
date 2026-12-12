"""The refresh pipeline: fetch -> cluster -> rank -> summarise -> store."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import config, db, ranking, sources, summarize


def get_timezone() -> ZoneInfo:
    try:
        return ZoneInfo(config.APP_TIMEZONE)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def local_now() -> datetime:
    return datetime.now(get_timezone())


def local_date() -> str:
    return local_now().date().isoformat()


def digest_is_stale(digest: dict | None) -> bool:
    if not digest:
        return True
    if digest.get("digest_date") != local_date():
        return True
    age = db.digest_age(digest)
    if age is None:
        return True
    return age > timedelta(hours=config.DIGEST_STALE_HOURS)


def refresh_digest() -> dict:
    """Run a full refresh. Raises on failure so the caller can report it."""
    location = db.get_location()
    if not location:
        raise RuntimeError("No location configured yet.")

    fetched, statuses = sources.fetch_all(location)
    now = db.utc_now()

    feeds_ok = sum(1 for status in statuses if status.get("status") == "ok")
    if statuses and feeds_ok == 0:
        errors = "; ".join(
            f"{s['name']}: {s.get('error') or 'failed'}" for s in statuses
        )
        raise RuntimeError(f"All news sources failed. {errors}")

    for article in fetched:
        article["category"] = ranking.classify(
            article.get("title", ""), article.get("snippet", "")
        )

    db.upsert_articles(fetched, now)
    db.save_source_statuses(statuses)

    window_start = now - timedelta(days=2)
    articles = db.articles_published_since(window_start)
    # Re-classify every article each run so ranking stays consistent even for
    # cached articles that were not re-fetched.
    for article in articles:
        article["category"] = ranking.classify(
            article.get("title", ""), article.get("snippet", "")
        )
    clusters = ranking.build_clusters(articles, location)
    stories = summarize.build_stories(clusters, limit=config.MAX_STORIES)

    stats = {
        "feeds_total": len(statuses),
        "feeds_ok": feeds_ok,
        "fetched_now": len(fetched),
        "considered": len(articles),
    }

    location_name = location.get("name") or location.get("display_name") or "Local"
    db.save_digest(
        digest_date=local_date(),
        location_name=location_name,
        generated_at=now,
        article_count=len(articles),
        stories=stories,
        stats=stats,
    )
    db.housekeeping()

    return {
        "stories": len(stories),
        "articles": len(articles),
        "fetched": len(fetched),
        "feeds_ok": feeds_ok,
        "feeds_total": len(statuses),
        "location": location_name,
    }
