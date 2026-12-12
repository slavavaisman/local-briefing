"""Free, extractive summaries.

The current summarizer stitches together the most useful sentence or two that
a newsroom already published for a story. It is deliberately pluggable: an
LLM-backed summarizer can be dropped in later without touching the pipeline.
"""

from __future__ import annotations

import html
import re

TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")

# Boilerplate that tends to appear in RSS descriptions rather than real copy.
JUNK_MARKERS = (
    "subscribe",
    "sign up",
    "sign-up",
    "read more",
    "advertisement",
    "download the app",
    "listen to the",
    "follow us",
    "get the latest",
    "click here",
    "watch the full",
    "available on",
    "please be advised",
    "previous media release",
    "terms and conditions",
)

MAX_SUMMARY_CHARS = 300
MAX_HEADLINE_CHARS = 180


def _clean_text(raw: str | None) -> str:
    if not raw:
        return ""
    text = html.unescape(TAG_RE.sub(" ", raw))
    return WS_RE.sub(" ", text).strip()


def clean_snippet(raw: str | None) -> str:
    text = _clean_text(raw)
    if len(text) < 60:
        return ""
    lowered = text.lower()
    if any(marker in lowered for marker in JUNK_MARKERS):
        return ""

    sentences = SENTENCE_RE.split(text)
    summary = " ".join(sentences[:2]).strip()
    if len(summary) > MAX_SUMMARY_CHARS:
        summary = summary[: MAX_SUMMARY_CHARS - 1].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return summary


def _clean_headline(headline: str) -> str:
    text = _clean_text(headline)
    if len(text) > MAX_HEADLINE_CHARS:
        text = text[: MAX_HEADLINE_CHARS - 1].rsplit(" ", 1)[0] + "…"
    return text


def _pick_summary(cluster: dict) -> str:
    candidates: list[str] = []
    for article in cluster.get("articles", []):
        snippet = clean_snippet(article.get("snippet"))
        if not snippet:
            continue
        if snippet.lower()[:40] == (article.get("title") or "").lower()[:40]:
            continue
        candidates.append(snippet)
    if not candidates:
        return ""
    # Favour the most substantial description, but don't pick an outlier
    # paragraph; the cap in clean_snippet keeps these to two sentences.
    return max(candidates, key=len)


def build_stories(clusters: list[dict], limit: int | None = None) -> list[dict]:
    stories: list[dict] = []
    for cluster in clusters:
        links = []
        seen_urls: set[str] = set()
        for article in cluster.get("articles", []):
            url = article.get("url") or ""
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)
            links.append(
                {
                    "title": _clean_headline(article.get("title") or ""),
                    "url": url,
                    "source": article.get("source") or "",
                }
            )
            if len(links) >= 6:
                break

        stories.append(
            {
                "headline": _clean_headline(cluster["headline"]),
                "summary": _pick_summary(cluster),
                "category": cluster.get("category", "Local news"),
                "importance": cluster.get("importance", 0),
                "published_at": cluster.get("published_at", ""),
                "sources": cluster.get("sources", []),
                "links": links,
                "url": cluster.get("url") or (links[0]["url"] if links else ""),
            }
        )
        if limit and len(stories) >= limit:
            break
    return stories
