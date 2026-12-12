"""Unit tests for the ranking and summarising logic (no network needed).

Run with:  .venv/bin/python -m unittest discover -s tests -v
"""

from __future__ import annotations

import unittest
from datetime import UTC, datetime

from app import ranking, summarize

LOCATION = {"city": "Brisbane", "state": "Queensland", "country": "Australia"}


def article(title: str, source: str = "Test", snippet: str = "", minutes_ago: int = 30):
    published = datetime.now(UTC).replace(microsecond=0)
    return {
        "title": title,
        "url": f"https://example.com/{abs(hash(title))}",
        "source": source,
        "snippet": snippet,
        "category": "",
        "published_at": published.isoformat(),
    }


class ClassifyTests(unittest.TestCase):
    def test_transport_from_title(self):
        self.assertEqual(
            ranking.classify("110 passengers stranded after train loses power"),
            "Transport",
        )

    def test_weak_snippet_match_stays_local(self):
        self.assertEqual(
            ranking.classify(
                "Brisbane, Ipswich tap water safe to drink",
                "Seqwater says recent rainfall and warm weather changed the taste.",
            ),
            "Local news",
        )

    def test_council_story_is_politics(self):
        self.assertEqual(
            ranking.classify("Council finalises 20-year vision for Kedron Brook"),
            "Politics & council",
        )

    def test_crime_story(self):
        self.assertEqual(
            ranking.classify("Ex-Broncos star pleads guilty to assault"),
            "Crime & safety",
        )


class ClusterTests(unittest.TestCase):
    def test_duplicate_water_stories_merge(self):
        articles = [
            article(
                "Tap Water Taste and Odour Changes Reported Across Brisbane, "
                "Ipswich, Logan and Redlands",
                "Brisbane Times",
            ),
            article(
                "Brisbane, Ipswich tap water safe to drink despite musty taste, "
                "Seqwater confirms",
                "The Courier Mail",
            ),
        ]
        clusters = ranking.build_clusters(articles, LOCATION)
        self.assertEqual(len(clusters), 1)
        self.assertEqual(len(clusters[0]["sources"]), 2)

    def test_unrelated_stories_stay_separate(self):
        articles = [
            article("Brisbane tap water safe to drink after rainfall"),
            article("Broncos win grand final in front of home crowd"),
        ]
        clusters = ranking.build_clusters(articles, LOCATION)
        self.assertEqual(len(clusters), 2)

    def test_low_value_items_are_dropped(self):
        articles = [
            article("Win a double pass to Michael McIntyre in Brisbane"),
            article("Funerals this week"),
        ]
        clusters = ranking.build_clusters(articles, LOCATION)
        self.assertEqual(clusters, [])

    def test_multi_source_story_ranks_higher(self):
        articles = [
            article("Brisbane council announces new bus network", "A"),
            article("Council announces new Brisbane bus network", "B"),
            article("Local cafe wins award", "C"),
        ]
        clusters = ranking.build_clusters(articles, LOCATION)
        self.assertGreaterEqual(len(clusters), 2)
        self.assertIn("bus", clusters[0]["headline"].lower())


class SummaryTests(unittest.TestCase):
    def test_clean_snippet_strips_html_and_trims(self):
        raw = "<p>Brisbane City Council has approved the plan.</p><p>Works start in March.</p>"
        self.assertEqual(
            summarize.clean_snippet(raw),
            "Brisbane City Council has approved the plan. Works start in March.",
        )

    def test_boilerplate_snippets_are_rejected(self):
        self.assertEqual(
            summarize.clean_snippet("Subscribe to read more about this story."),
            "",
        )

    def test_build_stories_keeps_summary_and_links(self):
        articles = [
            article(
                "Brisbane council announces new bus network",
                "ABC News",
                "The council says the new network will start in March and add 200 services.",
            ),
            article(
                "Council unveils Brisbane bus network changes",
                "Brisbane Times",
                "The plan adds 200 weekly services across the city from March.",
            ),
        ]
        clusters = ranking.build_clusters(articles, LOCATION)
        stories = summarize.build_stories(clusters)
        self.assertEqual(len(stories), 1)
        self.assertTrue(stories[0]["summary"])
        self.assertEqual(len(stories[0]["links"]), 2)


if __name__ == "__main__":
    unittest.main()
