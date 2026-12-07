"""Saved short stays, kept on the server so every device sees them, and checked after each run.

When a run covers a saved stay's dates, a lower price (3% or more) or the stay disappearing
raises an alert on the site, and on Telegram when it is set up.
"""
import json
import threading
from datetime import UTC, date, datetime
from pathlib import Path

from app.core.config import settings
from app.stays.models import Stay
from app.stays.tracking_models import StayAlert, StayWatch

DROP_PCT = 3.0
FAV_WATCH_ID = "favorites"
_lock = threading.Lock()


def _path() -> Path:
    return Path(settings.stays_data_dir) / "favs" / "favorites.json"


def load() -> list[dict]:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def save(favs: list[dict]) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(favs, ensure_ascii=False, default=str), encoding="utf-8")
    tmp.replace(path)


def fav_id(platform: str, listing_id: str) -> str:
    return f"{platform}:{listing_id}"


def _night(stay: dict, check_out: str) -> float | None:
    p = (stay.get("prices") or {}).get(check_out)
    return float(p["per_night"]) if p else None


def add(stay: Stay, check_in: str, check_out: str) -> dict:
    data = stay.model_dump(mode="json")
    fid = fav_id(stay.platform, stay.listing_id)
    with _lock:
        favs = [f for f in load() if f["id"] != fid]
        night = _night(data, check_out)
        fav = {"id": fid, "stay": data, "checkIn": check_in, "checkOut": check_out, "note": "",
               "added": datetime.now(UTC).isoformat(), "saved_per_night": night, "last_per_night": night,
               "gone": False, "status": "todo", "score": None}
        favs.append(fav)
        save(favs)
    return fav


def remove(fid: str) -> bool:
    with _lock:
        favs = load()
        rest = [f for f in favs if f["id"] != fid]
        save(rest)
    return len(rest) < len(favs)


def update(fid: str, **changes) -> dict | None:
    """note, status (todo | liked | out) and score (1-5, 0 clears)."""
    with _lock:
        favs = load()
        hit = None
        for f in favs:
            if f["id"] == fid:
                for k, v in changes.items():
                    if v is not None:
                        f[k] = (v or None) if k == "score" else v
                hit = f
        save(favs)
    return hit


def evaluate(job, stays: list[Stay]) -> list[StayAlert]:
    """Alerts for saved stays on this run's dates; updates their latest price."""
    check_in = job.query.check_in.isoformat()
    outs = {c.isoformat() for c in job.query.check_outs}
    platforms_ok = {p for p, n in job.progress.found.items() if n > 0}
    by_key = {s.key: s for s in stays}
    alerts: list[StayAlert] = []
    with _lock:
        favs = load()
        if not favs:
            return []
        for f in favs:
            if f["checkIn"] != check_in or f["checkOut"] not in outs:
                continue
            co = f["checkOut"]
            s = by_key.get(f["id"])
            price = s.prices.get(co) if s else None
            if price is None:
                if not f.get("gone") and f["stay"]["platform"] in platforms_ok:
                    f["gone"] = True
                    alerts.append(StayAlert(watch_id=FAV_WATCH_ID, job_id=job.id, kind="gone", key=f["id"],
                                            check_out=date.fromisoformat(co), old_per_night=f.get("last_per_night")))
                continue
            new, old = price.per_night, f.get("last_per_night")
            if old and new <= old * (1 - DROP_PCT / 100):
                alerts.append(StayAlert(watch_id=FAV_WATCH_ID, job_id=job.id, kind="drop", key=f["id"],
                                        check_out=date.fromisoformat(co), old_per_night=old, new_per_night=new))
            f["last_per_night"], f["gone"] = new, False
            f["stay"] = s.model_dump(mode="json")
        save(favs)
    return alerts


def watch_for_message() -> StayWatch:
    """A stand-in watch so saved-stay alerts use the same Telegram message format."""
    return StayWatch(id=FAV_WATCH_ID, name="收藏的房源", check_in=datetime.now(UTC).date(), check_outs=[])

