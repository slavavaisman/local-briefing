"""Location search / geocoding via Nominatim (OpenStreetMap, no API key)."""

from __future__ import annotations

import time

import httpx

from . import config

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"

_cache: dict[str, tuple[float, list[dict]]] = {}
_CACHE_TTL = 600  # seconds


def _pick(address: dict, *keys: str) -> str:
    for key in keys:
        value = address.get(key)
        if value:
            return value
    return ""


def search(query: str, limit: int = 6) -> list[dict]:
    """Return a list of matching places for an autocomplete box."""
    q = (query or "").strip()
    if len(q) < 2:
        return []

    cached = _cache.get(q.lower())
    if cached and time.time() - cached[0] < _CACHE_TTL:
        return cached[1]

    params = {
        "q": q,
        "format": "jsonv2",
        "addressdetails": "1",
        "limit": limit,
        "accept-language": "en",
    }
    headers = {"User-Agent": config.USER_AGENT}
    try:
        response = httpx.get(
            NOMINATIM_URL,
            params=params,
            headers=headers,
            timeout=12,
            follow_redirects=True,
        )
        response.raise_for_status()
        raw = response.json()
    except (httpx.HTTPError, ValueError):
        return cached[1] if cached else []

    results: list[dict] = []
    for item in raw:
        address = item.get("address") or {}
        city = _pick(
            address, "city", "town", "village", "municipality", "suburb", "county"
        ) or item.get("name", "")
        state = _pick(address, "state", "province", "region")
        country = _pick(address, "country")
        display = item.get("display_name", ", ".join(filter(None, [city, state, country])))
        results.append(
            {
                "display_name": display,
                "city": city,
                "state": state,
                "country": country,
                "lat": item.get("lat", ""),
                "lon": item.get("lon", ""),
            }
        )

    _cache[q.lower()] = (time.time(), results)
    return results


def short_name(city: str, state: str, fallback: str = "") -> str:
    label = ", ".join(part for part in [city, state] if part)
    return label or fallback
