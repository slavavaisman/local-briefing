"""Daily digest scheduler (APScheduler, in-process)."""

from __future__ import annotations

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from . import config, db, refresh, service

_scheduler: BackgroundScheduler | None = None


def _hour() -> int:
    try:
        return max(0, min(23, int(db.get_setting("refresh_hour") or config.REFRESH_HOUR)))
    except (TypeError, ValueError):
        return config.REFRESH_HOUR


def _job() -> None:
    refresh.start("schedule")


def start() -> None:
    global _scheduler
    if _scheduler is not None:
        return
    _scheduler = BackgroundScheduler(timezone=service.get_timezone())
    reschedule()
    _scheduler.start()


def reschedule() -> None:
    if _scheduler is None:
        return
    hour = _hour()
    _scheduler.add_job(
        _job,
        CronTrigger(hour=hour, minute=0, timezone=service.get_timezone()),
        id="daily-digest",
        replace_existing=True,
        coalesce=True,
        misfire_grace_time=3600,
    )


def shutdown() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
