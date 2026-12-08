"""Fuller details for short stays, through the official Firecrawl providers only.

- Booking.com: hotels/hotel (description, facilities, house rules, check-in times), 5 credits.
- Agoda: hotels/property_rooms (room types, beds, amenities, tax-inclusive price, cancellation), 5 credits.
- Airbnb has no detail capability: only what the search returned.

Results are kept on disk and never fetched twice. A run spends at most the budget it is given,
saved stays first, then near-station, well-rated stays from the chosen run.
"""
import asyncio
import json
import logging
import threading
from datetime import UTC, date, datetime
from pathlib import Path

from app.core.config import settings
from app.stays.merge import best_score
from app.stays.models import Stay

log = logging.getLogger(__name__)
COST = 5            # credits per detail call
DEFAULT_BUDGET = 300
MAX_BUDGET = 1000
_lock = threading.Lock()


def _path() -> Path:
    return Path(settings.stays_data_dir) / "details" / "details.json"


def load() -> dict[str, dict]:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(data: dict) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, default=str), encoding="utf-8")
    tmp.replace(path)


def detail_key(s: Stay) -> str | None:
    """One detail record per property: Booking listing ids carry ":<bedrooms>" after the hotel id."""
    if s.platform == "booking":
        return f"booking:{s.listing_id.split(':')[0]}"
    if s.platform == "agoda":
        return f"agoda:{s.listing_id}"
    return None


def get_for(stays: list[Stay]) -> dict[str, dict]:
    data = load()
    out = {}
    for s in stays:
        k = detail_key(s)
        if k and k in data:
            out[s.key] = data[k]
    return out


# ---- reading provider answers

def _booking(d: dict) -> dict:
    facilities = [f.get("name") for f in d.get("facilities") or [] if f.get("name")]
    return {"platform": "booking", "description": (d.get("description") or "").strip()[:4000],
            "facilities": facilities[:80], "checkin": _times(d.get("policies"), d.get("house_rules"), "in"),
            "checkout": _times(d.get("policies"), d.get("house_rules"), "out"),
            "rules": _flatten(d.get("house_rules")) + _flatten(d.get("policies")),
            "languages": d.get("languages_spoken") or [], "address": d.get("address") or "",
            "license": d.get("license_numbers") or [], "rooms": []}


def _agoda(d: dict) -> dict:
    rooms = []
    for r in d.get("room_types") or []:
        offer = (r.get("offers") or [{}])[0]
        rooms.append({"name": r.get("name") or "", "beds": r.get("bed_summary") or r.get("number_of_beds") or "",
                      "max_occupancy": r.get("max_occupancy"), "amenities": (r.get("amenities") or [])[:20],
                      "image": r.get("image_url") or "",
                      "per_night": offer.get("per_night_inclusive"), "total": offer.get("total_inclusive"),
                      "currency": offer.get("currency") or "MYR",
                      "free_cancellation": offer.get("free_cancellation"),
                      "cancellation": offer.get("cancellation_title") or "",
                      "cancellation_text": (offer.get("cancellation_description") or "")[:600],
                      "taxes": offer.get("taxes_and_surcharges") or [],
                      "breakfast": offer.get("breakfast_included")})
    prop = d.get("property") or {}
    return {"platform": "agoda", "description": "", "facilities": [], "checkin": "", "checkout": "",
            "rules": [], "languages": [], "address": prop.get("address") or d.get("address") or "",
            "license": [], "rooms": rooms[:12]}


def _flatten(obj, prefix: str = "") -> list[str]:
    """House rules and policies come as nested objects; show them as short lines."""
    out: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            out += _flatten(v, f"{prefix}{k}: " if not isinstance(v, (dict, list)) else f"{prefix}{k} · ")
    elif isinstance(obj, list):
        for v in obj[:20]:
            out += _flatten(v, prefix)
    elif obj not in (None, "", False):
        out.append(f"{prefix}{obj}"[:200])
    return out[:40]


def _times(policies, rules, which: str) -> str:
    for line in _flatten(policies) + _flatten(rules):
        low = line.lower()
        if (f"check{which}" in low.replace("-", "").replace("_", "").replace(" ", "")) and any(c.isdigit() for c in line):
            return line.split(": ", 1)[-1]
    return ""


async def fetch_one(call, s: Stay, check_in: date, nights: int) -> dict | None:
    if s.platform == "booking":
        url = s.url.split("?")[0]
        data = await call("booking-com", "hotels/hotel", {"url": url, "currency": "MYR", "lang": "en-gb"})
        return _booking(data or {})
    if s.platform == "agoda" and s.listing_id.isdigit():
        data = await call("agoda-com", "hotels/property_rooms", {
            "property_id": int(s.listing_id), "check_in": max(check_in, datetime.now(UTC).date()).isoformat(),
            "nights": max(1, min(30, nights)), "currency": "MYR", "adults": max(2, (s.bedrooms or 1) * 2)})
        return _agoda(data or {})
    return None


# ---- choosing what to fetch, and running

def plan(stays: list[Stay], saved_keys: list[str], budget: int, max_station_m: int = 500,
         min_rating: float = 8.0) -> list[Stay]:
    """Saved stays first, then near-station, well-rated ones by the best-match order. Skips cached ones."""
    have = load()
    seen: set[str] = set()
    picked: list[Stay] = []
    by_key = {s.key: s for s in stays}
    first = [by_key[k] for k in saved_keys if k in by_key]
    rest = sorted([s for s in stays if s.station_m is not None and s.station_m <= max_station_m
                   and (s.rating or 0) >= min_rating], key=best_score)
    for s in first + rest:
        k = detail_key(s)
        if not k or k in have or k in seen:
            continue
        seen.add(k)
        picked.append(s)
        if len(picked) * COST >= budget:
            break
    return picked


class DetailRun:
    """One background run at a time; its progress is read by the page."""

    def __init__(self):
        self.state = {"status": "idle", "planned": 0, "done": 0, "failed": 0, "credits": 0, "error": "",
                      "started_at": None, "finished_at": None}
        self.task: asyncio.Task | None = None
        self.stop = False

    @property
    def running(self) -> bool:
        return self.state["status"] == "running"

    async def run(self, call, stays: list[Stay], check_in: date, nights: int) -> None:
        self.state.update(status="running", planned=len(stays), done=0, failed=0, credits=0, error="",
                          started_at=datetime.now(UTC).isoformat(), finished_at=None)
        sem = asyncio.Semaphore(3)
        self.stop = False

        async def one(s: Stay):
            async with sem:
                if self.stop:
                    return
                try:
                    detail = await fetch_one(call, s, check_in, nights)
                except Exception as exc:  # noqa: BLE001 - one failed listing does not stop the run
                    self.state["failed"] += 1
                    self.state["credits"] += COST
                    self.state["error"] = str(exc)[:200]
                    if "402" in str(exc) or "credit" in str(exc).lower():
                        self.stop = True
                    return
                self.state["credits"] += COST
                if detail is not None:
                    detail["fetched_at"] = datetime.now(UTC).isoformat()
                    with _lock:
                        data = load()
                        data[detail_key(s)] = detail
                        _save(data)
                    self.state["done"] += 1
        await asyncio.gather(*(one(s) for s in stays))
        if self.stop:
            self.state.update(status="failed", error=f"Firecrawl 额度不够，已停止：{self.state['error']}")
        else:
            self.state["status"] = "done"
        self.state["finished_at"] = datetime.now(UTC).isoformat()


RUN = DetailRun()
