"""News sources.

Primary source is Google News RSS scoped to the configured city. A few direct
feeds add article descriptions (Google News RSS only exposes headlines) and
extra coverage. Everything is fetched with plain HTTP; failures are isolated
per feed so one blocked outlet cannot break the digest.
"""

from __future__ import annotations

import calendar
import html
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import (
    parse_qs,
    parse_qsl,
    quote_plus,
    urlencode,
    urlsplit,
    urlunsplit,
)

import feedparser
import httpx

from . import config

TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")
_COUNTRY_LOCALE = {
    "Australia": ("en-AU", "AU", "AU:en"),
    "New Zealand": ("en-NZ", "NZ", "NZ:en"),
    "United States": ("en-US", "US", "US:en"),
    "United Kingdom": ("en-GB", "GB", "GB:en"),
    "Canada": ("en-CA", "CA", "CA:en"),
    "Ireland": ("en-IE", "IE", "IE:en"),
}

_AU_STATE_ABBR = {
    "Queensland": "qld",
    "New South Wales": "nsw",
    "Victoria": "vic",
    "South Australia": "sa",
    "Western Australia": "wa",
    "Tasmania": "tas",
    "Northern Territory": "nt",
    "Australian Capital Territory": "act",
}


@dataclass(frozen=True)
class Feed:
    name: str
    url: str
    filter_local: bool = False


# Extra local mastheads for cities we know about. Add more as needed - the
# app works for any city via Google News even without an entry here.
CITY_FEEDS: dict[str, list[Feed]] = {
    "brisbane": [
        Feed("Brisbane Times", "https://www.brisbanetimes.com.au/rss/feed.xml", True),
    ],
    "sydney": [
        Feed("Sydney Morning Herald", "https://www.smh.com.au/rss/feed.xml", True),
    ],
    "melbourne": [
        Feed("The Age", "https://www.theage.com.au/rss/feed.xml", True),
    ],
    "perth": [
        Feed("WAtoday", "https://www.watoday.com.au/rss/feed.xml", True),
    ],
}


def _google_feeds(location: dict) -> list[Feed]:
    city = location.get("city") or location.get("name") or ""
    state = location.get("state") or ""
    country = location.get("country") or ""
    hl, gl, ceid = _COUNTRY_LOCALE.get(country, ("en-US", "US", "US:en"))

    query = f'"{city}" {state} when:2d'.strip() if city else f"{state} when:2d"
    url = (
        "https://news.google.com/rss/search?q="
        + quote_plus(query)
        + f"&hl={hl}&gl={gl}&ceid={ceid}"
    )
    feeds = [Feed("Google News", url)]
    return feeds


def _bing_feeds(location: dict) -> list[Feed]:
    city = location.get("city") or location.get("name") or ""
    state = location.get("state") or ""
    country = location.get("country") or ""
    if not city:
        return []
    hl, gl, _ = _COUNTRY_LOCALE.get(country, ("en-US", "US", "US:en"))
    queries = [
        (f'"{city}" {state}'.strip(), "Bing News"),
        (f'"{city}" council', "Bing News (council)"),
    ]
    feeds: list[Feed] = []
    for query, name in queries:
        url = (
            "https://www.bing.com/news/search?q="
            + quote_plus(query)
            + f"&format=rss&setlang={hl}&cc={gl}"
        )
        feeds.append(Feed(name, url))
    return feeds


def feeds_for(location: dict) -> list[Feed]:
    city_key = (location.get("city") or "").strip().lower()
    feeds = _google_feeds(location)
    feeds.extend(_bing_feeds(location))
    feeds.append(
        Feed(
            "ABC News",
            "https://www.abc.net.au/news/feed/51120/rss.xml",
            filter_local=True,
        )
    )
    feeds.extend(CITY_FEEDS.get(city_key, []))
    # Deduplicate by URL while keeping order.
    seen: set[str] = set()
    unique: list[Feed] = []
    for feed in feeds:
        if feed.url not in seen:
            seen.add(feed.url)
            unique.append(feed)
    return unique


def local_keywords(location: dict) -> set[str]:
    words = set()
    for key in ("city", "state"):
        value = (location.get(key) or "").strip().lower()
        if value:
            words.add(value)
    state = location.get("state") or ""
    abbr = _AU_STATE_ABBR.get(state)
    if abbr:
        words.add(abbr)
    return words


def _text(raw: str | None) -> str:
    if not raw:
        return ""
    return WS_RE.sub(" ", html.unescape(TAG_RE.sub(" ", raw))).strip()


def _clean_title(title: str, source: str, is_google: bool) -> str:
    title = _text(title)
    # Some aggregators prefix the headline with a section label.
    title = re.sub(r"^(?:news|video|live|watch)\s*[|:]\s*", "", title, flags=re.IGNORECASE)
    if is_google and source:
        # Google News appends " - Outlet" to every headline.
        pattern = r"\s+[-–—]\s+" + re.escape(source) + r"$"
        title = re.sub(pattern, "", title, flags=re.IGNORECASE).strip()
    return title


def _parse_published(entry) -> datetime | None:
    for key in ("published_parsed", "updated_parsed"):
        parsed = entry.get(key)
        if parsed:
            try:
                return datetime.fromtimestamp(calendar.timegm(parsed), tz=UTC)
            except (ValueError, OverflowError):
                continue
    return None


def normalize_url(url: str) -> str:
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    if not parts.scheme:
        return url
    query = [
        (k, v)
        for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_")
        and k.lower() not in {"ref", "oc", "s", "smid", "partner"}
    ]
    return urlunsplit(
        (parts.scheme, parts.netloc, parts.path, urlencode(query), "")
    )


def _matches_keywords(text: str, keywords: set[str]) -> bool:
    lowered = text.lower()
    return any(word in lowered for word in keywords)


def _bing_target(url: str) -> str:
    """Bing RSS links wrap the publisher URL in an apiclick redirect."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    if "bing.com" in parts.netloc and parts.path.endswith("apiclick.aspx"):
        target = parse_qs(parts.query).get("url")
        if target:
            return target[0]
    return url


def _fetch_one(feed: Feed, keywords: set[str], cutoff: datetime) -> tuple[list[dict], dict]:
    is_google = feed.name.startswith("Google News")
    is_bing = feed.name.startswith("Bing")
    status = {
        "name": feed.name,
        "status": "ok",
        "item_count": 0,
        "checked_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "error": "",
    }
    try:
        with httpx.Client(
            headers={
                "User-Agent": config.BROWSER_USER_AGENT,
                "Accept": "application/rss+xml, application/xml, text/xml, */*",
            },
            follow_redirects=True,
            timeout=18,
        ) as client:
            response = client.get(feed.url)
            response.raise_for_status()
        parsed = feedparser.parse(response.content)
    except Exception as exc:  # feedparser rarely raises, but be safe
        status["status"] = "error"
        status["error"] = f"{type(exc).__name__}: {exc}"[:300]
        return [], status

    articles: list[dict] = []
    seen: set[str] = set()
    for entry in parsed.entries:
        source = ""
        entry_source = entry.get("source")
        if isinstance(entry_source, dict):
            source = entry_source.get("title") or ""
        if is_bing:
            source = str(entry.get("news_source") or "Bing News")
        source = source or feed.name

        title = _clean_title(entry.get("title", ""), source, is_google)
        link = entry.get("link", "")
        if is_bing:
            link = _bing_target(link)
        link = normalize_url(link)
        if not title or not link or link in seen:
            continue

        published = _parse_published(entry)
        if published and published < cutoff:
            continue
        published = published or datetime.now(UTC)

        # Google News descriptions are just lists of related-article links,
        # not summaries, so leave them empty.
        snippet = "" if is_google else _text(entry.get("summary") or entry.get("description"))

        if feed.filter_local and not _matches_keywords(
            f"{title} {snippet}", keywords
        ):
            continue

        seen.add(link)
        articles.append(
            {
                "title": title,
                "url": link,
                "source": source,
                "snippet": snippet,
                "published_at": published.isoformat(timespec="seconds"),
            }
        )

    status["item_count"] = len(articles)
    return articles, status


def fetch_all(location: dict) -> tuple[list[dict], list[dict]]:
    """Fetch every feed in parallel. Returns (articles, per-feed statuses)."""
    feeds = feeds_for(location)
    keywords = local_keywords(location)
    cutoff = datetime.now(UTC) - timedelta(days=config.ARTICLE_LOOKBACK_DAYS)

    articles: list[dict] = []
    statuses: list[dict] = []
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = [
            pool.submit(_fetch_one, feed, keywords, cutoff) for feed in feeds
        ]
        for feed, future in zip(feeds, futures):
            try:
                feed_articles, status = future.result(timeout=30)
            except Exception as exc:  # pragma: no cover - defensive
                feed_articles, status = [], {
                    "name": feed.name,
                    "status": "error",
                    "item_count": 0,
                    "error": f"{type(exc).__name__}: {exc}"[:300],
                    "checked_at": datetime.now(UTC).isoformat(timespec="seconds"),
                }
            articles.extend(feed_articles)
            statuses.append(status)

    # Global URL dedupe (a story can appear in both Google queries).
    seen: set[str] = set()
    unique: list[dict] = []
    for article in articles:
        if article["url"] in seen:
            continue
        seen.add(article["url"])
        unique.append(article)
    return unique, statuses
