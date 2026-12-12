"""Deduplicate articles into stories and score how important they are."""

from __future__ import annotations

import html
import re
from collections import Counter
from datetime import UTC, datetime
from difflib import SequenceMatcher

from . import db

CATEGORY_RULES: list[tuple[str, list[str]]] = [
    (
        "Weather & alerts",
        [
            "weather", "storm", "flood", "bushfire", "fire ban", "cyclone",
            "heatwave", "heat wave", "rain", "hail", "wildfire", "temperature",
            "bureau of meteorology", "bom ", "evacuat",
        ],
    ),
    (
        "Politics & council",
        [
            "council", "mayor", "politic", "election", "minister", "premier",
            "parliament", "labor", "liberal", "greens", "budget", "rate rise",
            "councillor", "mp ", "government", "planning", "development approval",
        ],
    ),
    (
        "Transport",
        [
            "traffic", "train", "bus ", "ferry", "road", "highway", "commute",
            "airport", "translink", "crash", "closure", "lane", "rail",
            "tram", "cyclist", "parking", "passengers", "stranded",
        ],
    ),
    (
        "Crime & safety",
        [
            "police", "crime", "charged", "court", "arrest", "shooting",
            "stabbing", "robbery", "investigation", "stolen", "assault",
            "guilty", "pleads", "plea", "emergency services", "rescued",
        ],
    ),
    (
        "Health",
        [
            "health", "hospital", "disease", "covid", "flu", "vaccine",
            "doctor", "ambulance", "mental health", "medicare", "surgery",
        ],
    ),
    (
        "Economy & housing",
        [
            "rent", "housing", "property", "house price", "economy", "job",
            "unemployment", "cost of living", "interest rate", "market",
            "wage", "business", "inflation", "auction", "mortgage",
        ],
    ),
    (
        "Community",
        [
            "community", "school", "festival", "event", "charity", "volunteer",
            "library", "park", "museum", "art", "award", "celebrat", "fundrais",
        ],
    ),
    (
        "Sport",
        [
            "broncos", "lions", "maroons", "nrl", "afl", "cricket", "football",
            "sport", "match", "final", "grand final", "olympic", "athlete",
            "netball", "soccer", "rugby",
        ],
    ),
    (
        "Entertainment",
        [
            "celebrity", "movie", "music", "concert", "tv", "film", "star ",
            "album", "tour", "actor", "singer", "netflix",
        ],
    ),
]

CATEGORY_WEIGHTS = {
    "Weather & alerts": 1.9,
    "Politics & council": 1.7,
    "Transport": 1.5,
    "Health": 1.5,
    "Crime & safety": 1.3,
    "Economy & housing": 1.4,
    "Community": 1.2,
    "Local news": 1.0,
    "Sport": 0.55,
    "Entertainment": 0.35,
    "World": 0.2,
}

SECTION_ORDER = [
    "Weather & alerts",
    "Politics & council",
    "Transport",
    "Crime & safety",
    "Health",
    "Economy & housing",
    "Community",
    "Local news",
    "Sport",
    "Entertainment",
    "World",
]

# Recurring items that are technically local news but never worth a briefing.
LOW_VALUE_PATTERNS = (
    "funerals this week",
    "funeral notices",
    "death notices",
    "obituaries",
    "win a ",
    "win 1 of",
    "win tickets",
    "double pass",
    "giveaway",
    "enter now",
    "competition terms",
    "crossword",
    "horoscope",
    "sudoku",
    "classifieds",
    "photos of the week",
    "how to watch",
    "where to watch",
    "live stream",
    "tickets on sale",
    "weather warnings & advisories",
    "traffic |",
    "registered office",
)

# Corporate announcements get a nudge down; they are rarely the day's news.
PRESS_RELEASE_PATTERNS = (
    "media release",
    "announces",
    "announced",
    "appoints",
    "appointed",
    "partnership",
    "joint venture",
    "acquisition",
    "acquires",
    "expands",
    "expansion",
    "chooses",
    "unveils",
    "launches",
    "now available",
)


def is_low_value(title: str) -> bool:
    lowered = (title or "").lower()
    return any(pattern in lowered for pattern in LOW_VALUE_PATTERNS)


def _press_release_penalty(title: str) -> float:
    lowered = (title or "").lower()
    if any(pattern in lowered for pattern in PRESS_RELEASE_PATTERNS):
        return 0.7
    return 0.0


# Light-hearted listicles and advertorials: allowed, but never the lead story.
FLUFF_PATTERNS = (
    "pet-friendly",
    "crowned",
    "best suburbs",
    "most liveable",
    "photos of",
    "recipe",
    "over-50s community",
    "downsizers",
)


def _fluff_penalty(title: str) -> float:
    lowered = (title or "").lower()
    return 2.0 if any(pattern in lowered for pattern in FLUFF_PATTERNS) else 0.0

STOPWORDS = {
    "the", "a", "an", "and", "or", "for", "to", "of", "in", "on", "at", "by",
    "with", "from", "as", "is", "are", "was", "were", "be", "been", "has",
    "have", "had", "will", "would", "could", "should", "may", "might", "says",
    "say", "said", "after", "before", "over", "under", "into", "about", "new",
    "how", "why", "what", "when", "where", "who", "this", "that", "its",
    "his", "her", "their", "our", "your", "amid", "ahead", "set", "gets",
    "get", "just", "more", "than", "up", "out", "off", "not", "no", "but",
    "than", "then", "there", "here", "also", "one", "two", "three",
}

WS_RE = re.compile(r"\s+")
PUNCT_RE = re.compile(r"[^a-z0-9\s]")

_postcode_re = re.compile(r"\b\d{4}\b")


def _category_score(keywords: list[str], text: str) -> int:
    score = 0
    for keyword in keywords:
        word = keyword.strip()
        if not word:
            continue
        pattern = r"\b" + re.escape(word) + r"(?:s|es)?\b"
        if re.search(pattern, text):
            score += 1
    return score


def classify(title: str, snippet: str = "") -> str:
    title_l = (title or "").lower()
    body_l = (snippet or "").lower()

    # Title matches are strong signal; avoid a sport snippet dragging a crime
    # story into the sport bucket, for example.
    best_title_category = "Local news"
    best_title_score = 0
    for category, keywords in CATEGORY_RULES:
        score = _category_score(keywords, title_l)
        if score > best_title_score:
            best_title_score = score
            best_title_category = category
    if best_title_score >= 2:
        return best_title_category

    best_category = "Local news"
    best_score = 0
    for category, keywords in CATEGORY_RULES:
        score = _category_score(keywords, title_l) * 2 + _category_score(
            keywords, body_l
        )
        if score > best_score:
            best_score = score
            best_category = category
    # A weak match from the snippet alone (e.g. a water notice that mentions
    # rainfall) is not enough to move a story out of the local-news bucket.
    if best_score < 2:
        return "Local news"
    return best_category


def _location_words(location: dict | None) -> set[str]:
    words: set[str] = set()
    if not location:
        return words
    for key in ("city", "state"):
        value = (location.get(key) or "").strip().lower()
        if value:
            words.update(value.split())
    if (location.get("state") or "").lower() == "queensland":
        words.add("qld")
    return words


def normalize_title(title: str, location: dict | None = None) -> str:
    text = html.unescape(title or "").lower()
    text = _postcode_re.sub(" ", text)
    text = PUNCT_RE.sub(" ", text)
    location_words = _location_words(location)
    tokens = [
        _stem(word)
        for word in text.split()
        if word not in STOPWORDS and len(word) > 2 and word not in location_words
    ]
    return " ".join(tokens)


def _stem(word: str) -> str:
    """Very small plural trimmer so 'changes' matches 'change'."""
    if len(word) > 4 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _title_tokens(normalized: str) -> set[str]:
    return set(normalized.split())


def build_clusters(
    articles: list[dict], location: dict | None = None, limit: int | None = None
) -> list[dict]:
    """Group near-identical headlines into stories, then rank them."""
    prepared: list[dict] = []
    for article in articles:
        title = (article.get("title") or "").strip()
        if not title or is_low_value(title):
            continue
        item = dict(article)
        item["category"] = item.get("category") or classify(
            title, item.get("snippet") or ""
        )
        item["_norm"] = normalize_title(title, location)
        item["_tokens"] = _title_tokens(item["_norm"])
        prepared.append(item)

    prepared.sort(key=lambda a: a.get("published_at") or "", reverse=True)

    clusters: list[dict] = []
    for article in prepared:
        norm = article["_norm"]
        tokens = article["_tokens"]
        if not tokens:
            continue

        placed = False
        for cluster in clusters:
            other_norm = cluster["norm"]
            ratio = SequenceMatcher(None, norm, other_norm).ratio()
            shared = tokens & cluster["tokens"]
            overlap = len(shared) / max(1, min(len(tokens), len(cluster["tokens"])))
            if ratio >= 0.58 or (
                len(shared) >= 4 and overlap >= 0.50
            ) or (
                len(shared) >= 4 and overlap >= 0.40 and ratio >= 0.28
            ) or (
                len(shared) >= 3 and overlap >= 0.50 and ratio >= 0.30
            ):
                cluster["articles"].append(article)
                cluster["tokens"] |= tokens
                placed = True
                break
        if not placed:
            clusters.append(
                {
                    "norm": norm,
                    "tokens": set(tokens),
                    "articles": [article],
                }
            )

    city = (location or {}).get("city", "").lower()
    stories: list[dict] = []
    for cluster in clusters:
        cluster_articles = cluster["articles"]
        parsed = [
            db.parse_iso(a.get("published_at"))
            for a in cluster_articles
            if a.get("published_at")
        ]
        parsed = [p for p in parsed if p]
        latest = max(parsed) if parsed else datetime.now(UTC)

        sources = sorted(
            {a.get("source") or "Unknown" for a in cluster_articles},
            key=str.lower,
        )

        representative = max(
            cluster_articles,
            key=lambda a: (
                1 if a.get("snippet") else 0,
                -abs(len(a.get("title", "")) - 90),
            ),
        )

        categories = Counter(a.get("category") or "Local news" for a in cluster_articles)
        category = representative.get("category") or max(
            categories,
            key=lambda name: (CATEGORY_WEIGHTS.get(name, 1.0), categories[name]),
        )

        age_hours = max(
            0.0, (datetime.now(UTC) - latest).total_seconds() / 3600
        )
        recency = max(0.0, 1.5 * (1 - age_hours / 48))
        source_bonus = 1.6 * max(0, len(sources) - 1)
        city_bonus = (
            0.4
            if city and city in (representative.get("title") or "").lower()
            else 0.0
        )
        importance = (
            0.5
            + CATEGORY_WEIGHTS.get(category, 1.0)
            + recency
            + source_bonus
            + city_bonus
            - _press_release_penalty(representative.get("title", ""))
            - _fluff_penalty(representative.get("title", ""))
        )

        stories.append(
            {
                "headline": representative.get("title", ""),
                "category": category,
                "importance": round(importance, 3),
                "published_at": latest.isoformat(timespec="seconds"),
                "sources": sources,
                "articles": cluster_articles,
                "url": representative.get("url", ""),
            }
        )

    stories.sort(key=lambda s: (s["importance"], s["published_at"]), reverse=True)
    return stories[:limit] if limit else stories
