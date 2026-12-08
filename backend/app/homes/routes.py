"""HTTP API: rent/buy listings from the database, sweeps, watches, alerts and instant answers."""
import asyncio
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.collector.service import (
    CollectorNotConfigured,
    Extractor,
    Fetcher,
    firecrawl_extractor,
    firecrawl_fetcher,
)
from app.collector.sites import CITIES
from app.core.config import free_fetches, settings
from app.core.secrets import firecrawl_key
from app.db import SessionLocal, get_db
from app.homes import ask as ask_mod
from app.homes.models import HomeAlert, HomeFavorite, HomeListing, HomePrice, HomeSweep, HomeWatch
from app.homes.sweep import fill_details, run_sweep

log = logging.getLogger(__name__)
router = APIRouter(tags=["homes"])
DB = Annotated[Session, Depends(get_db)]
_running: set[asyncio.Task] = set()


def sweep_config() -> dict:
    split = lambda v: [x.strip() for x in v.split(",") if x.strip()]
    return {"cities": [c for c in split(settings.homes_cities) if c in CITIES],
            "deals": [d for d in split(settings.homes_deals) if d in ("rent", "buy")],
            "full_hours": settings.homes_full_hours, "fresh_minutes": settings.homes_fresh_minutes,
            "max_pages": settings.homes_max_pages, "max_fetches": settings.homes_max_fetches,
            "max_details": settings.homes_max_details_free if free_fetches() else settings.homes_max_details,
            "max_ai_pages": settings.homes_max_ai_pages,
            "concurrency": settings.homes_concurrency}


def make_fetcher() -> Fetcher | None:
    try:
        return firecrawl_fetcher(firecrawl_key(), timeout=90.0)
    except CollectorNotConfigured:
        return None


def make_html_fetcher() -> Fetcher | None:
    try:
        return firecrawl_fetcher(firecrawl_key(), timeout=90.0, fmt="rawHtml")
    except CollectorNotConfigured:
        return None


def make_extractor() -> Extractor | None:
    try:
        return firecrawl_extractor(firecrawl_key())
    except CollectorNotConfigured:
        return None


def make_sender():
    from app.stays.notify import configured_sender
    return configured_sender()


def latest_stays(check_in: str | None = None, check_out: str | None = None) -> list:
    """Stays from the latest finished collection; with dates, only one that priced those dates."""
    from app.stays.routes import get_jobs
    jobs = get_jobs()
    def fits(j) -> bool:
        if j.status != "done":
            return False
        if not check_in:
            return True
        return j.query.check_in.isoformat() == check_in and check_out in {c.isoformat() for c in j.query.check_outs}
    done = next((j for j in jobs.list(50) if fits(j)), None)
    return jobs.stays(done.id) if done else []


def stay_job_running(check_in: str, check_out: str) -> str | None:
    from app.stays.routes import get_jobs
    for j in get_jobs().list(20):
        if j.status == "running" and j.query.check_in.isoformat() == check_in and \
                check_out in {c.isoformat() for c in j.query.check_outs}:
            return j.id
    return None


@router.get("/ask")
def ask(db: DB, q: str = Query(..., min_length=1, max_length=300),
        limit: int = Query(20, ge=1, le=100), drop: Annotated[list[str] | None, Query()] = None):
    """One Chinese sentence in, an answer from our own database out. drop= removes understood conditions."""
    p = ask_mod.parse(q)
    stays = (latest_stays(p.check_in, p.check_out) if p.check_in else latest_stays()) if p.deal == "stay" else None
    out = ask_mod.answer(db, q, stays, limit, drop)
    if p.deal == "stay" and p.check_in:
        out["stay_dates"] = {"check_in": p.check_in, "check_out": p.check_out, "have": bool(stays),
                             "running_job": stay_job_running(p.check_in, p.check_out)}
    return out


@router.get("/homes/stations")
def stations():
    """Every rail stop with its line, for drawing on the map."""
    from app.stays.geo import stations as all_stations
    return [{"line": st.line, "name": st.name, "lat": st.lat, "lon": st.lon} for st in all_stations()]


@router.get("/homes/listings")
def listings(db: DB, q: str = "", city: str = "kl", deal: str = Query("rent", pattern="^(rent|buy)$"),
             bedrooms: int | None = None, min_price: int | None = None, max_price: int | None = None,
             sort: str = Query("price", pattern="^(price|deal|newest|cuts|distance)$"),
             max_station_m: int | None = Query(None, ge=50, le=5000), photos: bool = False, videos: bool = False,
             furnished: bool = False, limit: int = Query(50, ge=1, le=200)):
    p = ask_mod.parse(q) if q else ask_mod.Parsed()
    if not (q and p.city_given):
        p.city = city
    if not q:
        p.deal, p.sort = deal, sort
    p.bedrooms = bedrooms or p.bedrooms
    p.min_price, p.max_price = min_price or p.min_price, max_price or p.max_price
    p.max_station_m, p.with_photos, p.with_videos = max_station_m, photos, videos
    p.furnished = furnished or p.furnished
    items, total = ask_mod.search_homes(db, p, limit)
    return {"total": total, "items": items, "understood": p.describe()}


@router.get("/homes/history")
def history(db: DB, url: str):
    from app.homes.sweep import canonical
    rows = db.scalars(select(HomePrice).where(HomePrice.key == canonical(url))
                      .order_by(HomePrice.observed_at)).all()
    return [{"price": r.price, "at": r.observed_at} for r in rows]


@router.get("/homes/stats")
def stats(db: DB):
    rows = db.execute(select(HomeListing.city, HomeListing.deal, HomeListing.source, func.count())
                      .where(HomeListing.active.is_(True))
                      .group_by(HomeListing.city, HomeListing.deal, HomeListing.source)).all()
    last = db.scalars(select(HomeSweep).order_by(HomeSweep.id.desc()).limit(1)).first()
    return {"active": [{"city": c, "deal": d, "source": s, "count": n} for c, d, s, n in rows],
            "last_sweep": _sweep(last) if last else None, "config": sweep_config(),
            "configured": make_fetcher() is not None}


def _sweep(s: HomeSweep) -> dict:
    return {"id": s.id, "kind": s.kind, "started_at": s.started_at, "finished_at": s.finished_at,
            "fetches": s.fetches, "read": s.read, "new": s.new, "price_drops": s.changed,
            "sources": s.sources, "error": s.error}


@router.get("/homes/sweeps")
def sweeps(db: DB, limit: int = Query(20, ge=1, le=100)):
    return [_sweep(s) for s in db.scalars(select(HomeSweep).order_by(HomeSweep.id.desc()).limit(limit))]


class SweepRequest(BaseModel):
    kind: str = Field("full", pattern="^(full|fresh)$")
    cities: list[str] | None = None
    deals: list[str] | None = None
    max_fetches: int | None = Field(None, ge=1, le=5000)


@router.post("/homes/sweeps", status_code=status.HTTP_202_ACCEPTED)
async def start_sweep(body: SweepRequest):
    fetch = make_fetcher()
    if fetch is None:
        raise HTTPException(503, "长租买房采集还没配置：请先在设置页填写 Firecrawl key")
    c = sweep_config()
    cities = [x for x in (body.cities or c["cities"]) if x in CITIES]
    deals = [x for x in (body.deals or c["deals"]) if x in ("rent", "buy")]
    task = asyncio.create_task(run_sweep(SessionLocal, fetch, kind=body.kind, cities=cities,
                                         deals=deals, max_pages=c["max_pages"],
                                         max_fetches=body.max_fetches or c["max_fetches"],
                                         send=make_sender(), fetch_html=make_html_fetcher(),
                                         max_details=c["max_details"], extract=make_extractor(),
                                         max_ai_pages=c["max_ai_pages"], concurrency=c["concurrency"]))
    _track(task)
    return {"started": True, "kind": body.kind, "cities": cities, "deals": deals}


def _track(task: asyncio.Task) -> None:
    def done(t: asyncio.Task) -> None:
        _running.discard(t)
        if not t.cancelled() and t.exception():
            log.error("homes background task failed: %s", t.exception())
    _running.add(task)
    task.add_done_callback(done)


class DetailsRequest(BaseModel):
    limit: int = Field(100, ge=0, le=5000,
                       description="Listing pages to read, about 1 credit each; 0 only finds stations")


@router.post("/homes/details", status_code=status.HTTP_202_ACCEPTED)
async def start_details(body: DetailsRequest):
    """Read listing pages that have no details yet (coordinates, photos, phone), newest first."""
    fetch_html = make_html_fetcher()
    if fetch_html is None and body.limit > 0:
        raise HTTPException(503, "长租买房采集还没配置：请先在设置页填写 Firecrawl key")
    _track(asyncio.create_task(fill_details(SessionLocal, fetch_html, body.limit,
                                            sweep_config()["concurrency"])))
    return {"started": True, "limit": body.limit}


class WatchCreate(BaseModel):
    name: str = Field("", max_length=120)
    q: str = Field("", max_length=300, description="Optional Chinese sentence; fills the fields below")
    city: str = "kl"
    deal: str = Field("rent", pattern="^(rent|buy)$")
    bedrooms: int | None = Field(None, ge=0, le=10)
    min_price: int | None = Field(None, ge=0)
    max_price: int | None = Field(None, ge=0)
    keyword: str = Field("", max_length=120)
    notify_new: bool = True
    notify_drop: bool = True
    drop_pct: float = Field(3, ge=0, le=90)


def _watch(w: HomeWatch) -> dict:
    return {k: getattr(w, k) for k in ("id", "name", "city", "deal", "bedrooms", "min_price",
                                       "max_price", "keyword", "notify_new", "notify_drop",
                                       "drop_pct", "active", "created_at")}


@router.get("/homes/watches")
def list_watches(db: DB):
    return [_watch(w) for w in db.scalars(select(HomeWatch).order_by(HomeWatch.id.desc()))]


@router.post("/homes/watches", status_code=status.HTTP_201_CREATED)
def add_watch(body: WatchCreate, db: DB):
    data = body.model_dump(exclude={"q"})
    if body.q:
        p = ask_mod.parse(body.q)
        if p.deal == "stay":
            raise HTTPException(400, "日租提醒请在日租页设置")
        data.update(city=p.city, deal=p.deal, bedrooms=p.bedrooms, min_price=p.min_price,
                    max_price=p.max_price, keyword=",".join(p.keywords))
        data["name"] = data["name"] or body.q[:120]
    if data["city"] not in CITIES:
        raise HTTPException(400, "unknown city")
    w = HomeWatch(**data)
    db.add(w)
    db.commit()
    return _watch(w)


@router.delete("/homes/watches/{watch_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_watch(watch_id: int, db: DB):
    w = db.get(HomeWatch, watch_id)
    if not w:
        raise HTTPException(404, "watch not found")
    db.delete(w)
    db.commit()


@router.get("/homes/alerts")
def alerts(db: DB, limit: int = Query(50, ge=1, le=200)):
    rows = db.execute(select(HomeAlert, HomeListing).outerjoin(HomeListing, HomeListing.key == HomeAlert.key)
                      .order_by(HomeAlert.id.desc()).limit(limit)).all()
    return [{"id": a.id, "watch_id": a.watch_id, "kind": a.kind, "old_price": a.old_price,
             "new_price": a.new_price, "note": a.note, "sent": a.sent, "created_at": a.created_at,
             "name": r.name if r else None, "url": r.url if r else None,
             "source": r.source if r else None, "bedrooms": r.bedrooms if r else None}
            for a, r in rows]


# ---- saved listings for viewings

FAV_STATUS = "^(todo|liked|out)$"


class FavoriteAdd(BaseModel):
    url: str = Field(min_length=8, max_length=2000)


class FavoriteUpdate(BaseModel):
    status: str | None = Field(default=None, pattern=FAV_STATUS)
    note: str | None = Field(default=None, max_length=2000)
    score: int | None = Field(default=None, ge=0, le=5)  # 0 clears it


def _favorite(f: HomeFavorite, rec: HomeListing | None) -> dict:
    listing = ask_mod.listing_dict(rec, None, 0) if rec else None
    return {"id": f.id, "key": f.key, "status": f.status, "note": f.note, "score": f.score,
            "created_at": f.created_at, "updated_at": f.updated_at, "listing": listing,
            "gone": rec is None or not rec.active}


@router.get("/homes/favorites")
def list_favorites(db: DB):
    favs = db.scalars(select(HomeFavorite).order_by(HomeFavorite.created_at)).all()
    recs = {r.key: r for r in db.scalars(select(HomeListing).where(HomeListing.key.in_([f.key for f in favs])))}
    return [_favorite(f, recs.get(f.key)) for f in favs]


@router.post("/homes/favorites", status_code=status.HTTP_201_CREATED)
def add_favorite(body: FavoriteAdd, db: DB):
    from app.homes.sweep import canonical
    key = canonical(body.url)
    rec = db.get(HomeListing, key)
    if rec is None:
        raise HTTPException(status_code=404, detail="库里没有这套房源，无法收藏")
    fav = db.scalars(select(HomeFavorite).where(HomeFavorite.key == key)).first()
    if fav is None:
        fav = HomeFavorite(key=key)
        db.add(fav)
        db.commit()
        db.refresh(fav)
    return _favorite(fav, rec)


@router.patch("/homes/favorites/{fav_id}")
def update_favorite(fav_id: int, body: FavoriteUpdate, db: DB):
    from datetime import UTC, datetime
    fav = db.get(HomeFavorite, fav_id)
    if fav is None:
        raise HTTPException(status_code=404, detail="找不到这条收藏")
    if body.status is not None:
        fav.status = body.status
    if body.note is not None:
        fav.note = body.note
    if body.score is not None:
        fav.score = body.score or None
    fav.updated_at = datetime.now(UTC)
    db.commit()
    return _favorite(fav, db.get(HomeListing, fav.key))


@router.delete("/homes/favorites/{fav_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_favorite(fav_id: int, db: DB):
    fav = db.get(HomeFavorite, fav_id)
    if fav is None:
        raise HTTPException(status_code=404, detail="找不到这条收藏")
    db.delete(fav)
    db.commit()
