"""FastAPI application: pages, JSON helpers and the refresh lifecycle."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI, Form, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import config, db, location, ranking, refresh, scheduler, service

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("localbriefing")

TEMPLATES_DIR = config.BASE_DIR / "app" / "templates"
STATIC_DIR = config.BASE_DIR / "app" / "static"

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


# --------------------------------------------------------------------------
# Template filters
# --------------------------------------------------------------------------

def _local(value: str | None) -> datetime | None:
    parsed = db.parse_iso(value)
    if not parsed:
        return None
    return parsed.astimezone(service.get_timezone())


def fmt_time(value: str | None) -> str:
    dt = _local(value)
    if not dt:
        return "—"
    return f"{dt.strftime('%I').lstrip('0')}:{dt.strftime('%M %p').lower()}"


def fmt_date(value: str | None) -> str:
    if not value:
        return ""
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return value
    return f"{parsed.strftime('%A')}, {parsed.day} {parsed.strftime('%B %Y')}"


def rel_time(value: str | None) -> str:
    dt = _local(value)
    if not dt:
        return ""
    seconds = max(0, int((db.utc_now() - dt).total_seconds()))
    if seconds < 60:
        return "just now"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes}m ago"
    hours = minutes // 60
    if hours < 24:
        return f"{hours}h ago"
    days = hours // 24
    return f"{days}d ago"


templates.env.filters["fmt_time"] = fmt_time
templates.env.filters["fmt_date"] = fmt_date
templates.env.filters["rel_time"] = rel_time


# --------------------------------------------------------------------------
# App lifecycle
# --------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    location_data = db.get_location()
    if location_data:
        today_digest = db.get_digest(service.local_date())
        if service.digest_is_stale(today_digest):
            refresh.start("auto")
    scheduler.start()
    try:
        yield
    finally:
        scheduler.shutdown()


app = FastAPI(title="Local Briefing", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

def page_context(request: Request, **extra) -> dict:
    return {
        "request": request,
        "location": db.get_location(),
        "timezone_name": str(service.get_timezone()),
        "hours": range(24),
        **extra,
    }


def split_stories(stories: list[dict]) -> tuple[list[dict], list[tuple[str, list[dict]]]]:
    """Top four stories, then the rest grouped into ordered sections."""
    top = stories[:4]
    grouped: dict[str, list[dict]] = {}
    for story in stories[4:]:
        grouped.setdefault(story.get("category") or "Local news", []).append(story)

    sections = [
        (category, grouped[category])
        for category in ranking.SECTION_ORDER
        if category in grouped
    ]
    for category, items in grouped.items():
        if category not in ranking.SECTION_ORDER:
            sections.append((category, items))
    return top, sections


# --------------------------------------------------------------------------
# Pages
# --------------------------------------------------------------------------

@app.get("/")
def home(request: Request):
    if not db.get_location():
        return RedirectResponse("/setup", status_code=303)

    today = service.local_date()
    digest = db.get_digest(today)
    if service.digest_is_stale(digest):
        refresh.start("auto")

    state = refresh.status()
    error = state["error"] or state["last_error"] or ""
    stories = digest["stories"] if digest else []
    top, sections = split_stories(stories)
    stats = (digest or {}).get("stats", {})

    return templates.TemplateResponse(
        request,
        "index.html",
        page_context(
            request,
            digest=digest,
            top=top,
            sections=sections,
            stats=stats,
            refreshing=state["running"],
            error=error,
            today=service.local_now(),
        ),
    )


@app.get("/setup")
def setup_page(request: Request):
    return templates.TemplateResponse(
        request,
        "setup.html",
        page_context(request, error=request.query_params.get("error", "")),
    )


@app.post("/setup")
def save_setup(
    request: Request,
    query: str = Form(""),
    display_name: str = Form(""),
    city: str = Form(""),
    state: str = Form(""),
    country: str = Form(""),
    lat: str = Form(""),
    lon: str = Form(""),
):
    chosen = None
    if display_name and city and lat and lon:
        chosen = {
            "display_name": display_name,
            "city": city,
            "state": state,
            "country": country,
            "lat": lat,
            "lon": lon,
        }
    else:
        results = location.search(query or display_name or city)
        if results:
            chosen = results[0]

    if not chosen:
        return templates.TemplateResponse(
            request,
            "setup.html",
            page_context(
                request,
                error=(
                    "We couldn't find that place. Try a more specific name, "
                    "such as \"Brisbane, Australia\"."
                ),
            ),
            status_code=400,
        )

    previous = db.get_location()
    changed = not previous or previous["display_name"] != chosen["display_name"]
    city = chosen.get("city") or chosen["display_name"].split(",")[0].strip()
    short = location.short_name(city, chosen.get("state", ""), chosen["display_name"])

    db.set_settings(
        {
            "location_display": chosen["display_name"],
            "location_name": short,
            "location_city": city,
            "location_state": chosen.get("state", ""),
            "location_country": chosen.get("country", ""),
            "location_lat": chosen.get("lat", ""),
            "location_lon": chosen.get("lon", ""),
        }
    )
    if changed:
        db.clear_news_data()
        db.set_setting("last_error", "")
        db.set_setting("last_error_at", "")

    refresh.start("manual")
    return RedirectResponse("/", status_code=303)


@app.get("/settings")
def settings_page(request: Request):
    saved = request.query_params.get("saved") == "1"
    try:
        preferred_hour = int(db.get_setting("refresh_hour") or config.REFRESH_HOUR)
    except (TypeError, ValueError):
        preferred_hour = config.REFRESH_HOUR
    return templates.TemplateResponse(
        request,
        "settings.html",
        page_context(
            request,
            sources=db.get_source_statuses(),
            refresh_hour=preferred_hour,
            digest=db.latest_digest(),
            saved=saved,
        ),
    )


@app.post("/settings")
def save_settings(refresh_hour: int = Form(config.REFRESH_HOUR)):
    hour = max(0, min(23, int(refresh_hour)))
    db.set_setting("refresh_hour", hour)
    scheduler.reschedule()
    return RedirectResponse("/settings?saved=1", status_code=303)


@app.post("/settings/reset")
def reset_history():
    db.clear_news_data()
    db.set_setting("last_error", "")
    db.set_setting("last_error_at", "")
    refresh.start("manual")
    return RedirectResponse("/", status_code=303)


# --------------------------------------------------------------------------
# Actions & JSON API
# --------------------------------------------------------------------------

@app.post("/refresh")
def refresh_now():
    refresh.start("manual")
    return RedirectResponse("/", status_code=303)


@app.get("/api/status")
def api_status():
    digest = db.get_digest(service.local_date())
    state = refresh.status()
    return JSONResponse(
        {
            "running": state["running"],
            "error": state["error"] or state["last_error"] or "",
            "ready": digest is not None,
            "generated_at": digest["generated_at"] if digest else None,
            "location": (db.get_location() or {}).get("name", ""),
        }
    )


@app.get("/api/locations")
def api_locations(q: str = ""):
    return JSONResponse(location.search(q))


@app.get("/health")
def health():
    return {"ok": True}
