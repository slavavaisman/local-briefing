"""Background refresh state.

A refresh can be started by the daily scheduler, the Refresh button, or
automatically when the app is opened and the digest is stale. Only one runs
at a time; the UI polls /api/status to know when it has finished.
"""

from __future__ import annotations

import logging
import threading
from datetime import timedelta

from . import db, service

log = logging.getLogger("localbriefing.refresh")

AUTO_RETRY_COOLDOWN = timedelta(minutes=15)

_lock = threading.Lock()
_state: dict = {
    "running": False,
    "error": "",
    "started_at": None,
    "finished_at": None,
    "reason": "",
}


def _parse(value: str | None):
    return db.parse_iso(value)


def _recent_error() -> bool:
    last = _parse(db.get_setting("last_error_at"))
    return bool(last and db.utc_now() - last < AUTO_RETRY_COOLDOWN)


def start(reason: str = "manual") -> bool:
    """Start a refresh in a background thread. Returns False if not started."""
    global _state

    with _lock:
        if _state["running"]:
            return False
        if reason == "auto" and _recent_error():
            return False
        _state = {
            "running": True,
            "error": "",
            "started_at": db.iso(db.utc_now()),
            "finished_at": None,
            "reason": reason,
        }

    thread = threading.Thread(target=_run, name="news-refresh", daemon=True)
    thread.start()
    return True


def _run() -> None:
    global _state
    try:
        result = service.refresh_digest()
        db.set_setting("last_error", "")
        db.set_setting("last_error_at", "")
        with _lock:
            _state["error"] = ""
        log.info(
            "Digest refreshed: %s stories from %s articles (%s/%s feeds)",
            result["stories"],
            result["articles"],
            result["feeds_ok"],
            result["feeds_total"],
        )
    except Exception as exc:  # keep the app alive and surface the problem
        message = f"{type(exc).__name__}: {exc}"
        log.exception("Digest refresh failed")
        db.set_setting("last_error", message)
        db.set_setting("last_error_at", db.iso(db.utc_now()))
        with _lock:
            _state["error"] = message
    finally:
        with _lock:
            _state["running"] = False
            _state["finished_at"] = db.iso(db.utc_now())


def status() -> dict:
    with _lock:
        snapshot = dict(_state)
    snapshot["last_error"] = db.get_setting("last_error") or ""
    return snapshot
