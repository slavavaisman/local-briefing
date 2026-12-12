"""Application configuration.

Everything has a sensible default; anything can be overridden with a .env
file or real environment variables. See .env.example.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DATA_DIR = Path(os.getenv("DATA_DIR", BASE_DIR / "data"))
DB_PATH = Path(os.getenv("DB_PATH", DATA_DIR / "news.db"))

APP_HOST = os.getenv("APP_HOST", "127.0.0.1")
APP_PORT = int(os.getenv("APP_PORT", "8000"))

# Used for "today", display times and the daily refresh schedule.
APP_TIMEZONE = os.getenv("APP_TIMEZONE", "Australia/Brisbane")
REFRESH_HOUR = int(os.getenv("REFRESH_HOUR", "7"))

# A digest older than this (or from a previous day) is refreshed on page load.
DIGEST_STALE_HOURS = float(os.getenv("DIGEST_STALE_HOURS", "6"))
MAX_STORIES = int(os.getenv("MAX_STORIES", "12"))

# Only fetch stories published within this window.
ARTICLE_LOOKBACK_DAYS = int(os.getenv("ARTICLE_LOOKBACK_DAYS", "3"))

# Identify ourselves politely to feed providers and the geocoder.
USER_AGENT = os.getenv(
    "USER_AGENT",
    "LocalBriefing/1.0 (personal daily news digest; local use)",
)
BROWSER_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)
