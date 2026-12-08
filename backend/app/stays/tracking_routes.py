"""Watches (saved searches that alert), their alerts, and per-listing price history."""
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.stays.models import PLATFORMS, Platform
from app.stays.routes import get_schedules
from app.stays.schedule import ScheduleCreate, ScheduleStore
from app.stays.tracking_models import StayAlert, StayListingRecord, StaySnapshot, StayWatch

router = APIRouter(prefix="/stays", tags=["stays"])
Db = Annotated[Session, Depends(get_db)]


class WatchCreate(BaseModel):
    name: str = Field(default="", max_length=120)
    check_in: date
    check_outs: list[date] = Field(min_length=1, max_length=4)
    bedrooms: list[int] = Field(default_factory=list)
    platforms: list[Platform] = Field(default_factory=lambda: list(PLATFORMS))
    max_station_m: int | None = Field(default=800, ge=0)
    max_per_night: float | None = Field(default=None, ge=0)
    min_rating: float | None = Field(default=None, ge=0, le=10)
    notify_new: bool = True
    notify_drop: bool = True
    notify_gone: bool = False
    drop_pct: float = Field(default=5.0, ge=0, le=90)
    every_hours: int | None = Field(default=24, ge=1, le=168,
                                    description="also re-collect these dates on this interval")

    @model_validator(mode="after")
    def _dates(self):
        if any(c <= self.check_in for c in self.check_outs):
            raise ValueError("退房日期都要晚于入住日期")
        return self


def _watch_out(w: StayWatch) -> dict:
    return {c.name: getattr(w, c.name) for c in StayWatch.__table__.columns}


@router.get("/watches")
def list_watches(db: Db):
    return [_watch_out(w) for w in db.scalars(select(StayWatch).order_by(StayWatch.created_at.desc()))]


@router.post("/watches", status_code=status.HTTP_201_CREATED)
def add_watch(body: WatchCreate, db: Db, schedules: Annotated[ScheduleStore, Depends(get_schedules)]):
    """Alert on new listings, price drops or listings that vanish for these dates and filters."""
    w = StayWatch(name=body.name, check_in=body.check_in, check_outs=[c.isoformat() for c in body.check_outs],
                  bedrooms=body.bedrooms, platforms=list(body.platforms), max_station_m=body.max_station_m,
                  max_per_night=body.max_per_night, min_rating=body.min_rating, notify_new=body.notify_new,
                  notify_drop=body.notify_drop, notify_gone=body.notify_gone, drop_pct=body.drop_pct)
    db.add(w)
    db.commit()
    out = _watch_out(w)
    if body.every_hours:
        have = any(s.check_in == body.check_in and set(s.check_outs) >= set(body.check_outs)
                   for s in schedules.items.values())
        if not have:
            schedules.add(ScheduleCreate(name=body.name, every_hours=body.every_hours, check_in=body.check_in,
                                         check_outs=body.check_outs,
                                         bedrooms=body.bedrooms or [2, 3, 4], platforms=list(body.platforms)))
        out["scheduled"] = True
    return out


@router.delete("/watches/{watch_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_watch(watch_id: str, db: Db):
    w = db.get(StayWatch, watch_id)
    if w is None:
        raise HTTPException(status_code=404, detail="找不到这个监控")
    db.delete(w)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/alerts")
def list_alerts(db: Db, limit: int = Query(50, ge=1, le=500), watch_id: str | None = None):
    q = select(StayAlert, StayListingRecord).join(
        StayListingRecord, StayListingRecord.key == StayAlert.key, isouter=True)
    if watch_id:
        q = q.where(StayAlert.watch_id == watch_id)
    rows = db.execute(q.order_by(StayAlert.created_at.desc()).limit(limit)).all()
    return [{**{c.name: getattr(a, c.name) for c in StayAlert.__table__.columns},
             "name": r.name if r else "", "url": r.url if r else "", "photo": r.photo if r else "",
             "platform": r.platform if r else a.key.split(":")[0],
             "bedrooms": r.bedrooms if r else None, "station": r.station if r else "",
             "station_m": r.station_m if r else None} for a, r in rows]


@router.get("/history")
def price_history(db: Db, platform: str, listing_id: str, check_in: date, check_out: date):
    """Every price seen for one listing and one pair of dates, oldest first."""
    key = f"{platform}:{listing_id}"
    snaps = db.scalars(select(StaySnapshot).where(
        StaySnapshot.key == key, StaySnapshot.check_in == check_in, StaySnapshot.check_out == check_out)
        .order_by(StaySnapshot.observed_at)).all()
    return [{"observed_at": s.observed_at, "per_night": s.per_night, "total": s.total, "job_id": s.job_id}
            for s in snaps]


@router.get("/calendar")
def price_calendar(db: Db, platform: str | None = None, listing_id: str | None = None,
                   since: date | None = None, limit: int = Query(90, ge=1, le=365)):
    """Prices by stay dates, from runs already collected (no credits spent).

    Without a listing: the cheapest and average nightly price of each pair of dates, from the
    latest run that covered it. With one: that listing's latest nightly price for each pair.
    """
    from sqlalchemy import func

    q = select(StaySnapshot.check_in, StaySnapshot.check_out, StaySnapshot.job_id,
               func.min(StaySnapshot.per_night), func.avg(StaySnapshot.per_night),
               func.count(StaySnapshot.id), func.max(StaySnapshot.observed_at))
    if platform and listing_id:
        q = q.where(StaySnapshot.key == f"{platform}:{listing_id}")
    if since:
        q = q.where(StaySnapshot.check_in >= since)
    rows = db.execute(q.group_by(StaySnapshot.check_in, StaySnapshot.check_out, StaySnapshot.job_id)).all()
    latest: dict[tuple[date, date], tuple] = {}
    for r in rows:
        k = (r[0], r[1])
        if k not in latest or r[6] > latest[k][6]:
            latest[k] = r
    out = [{"check_in": r[0], "check_out": r[1], "nights": (r[1] - r[0]).days, "job_id": r[2],
            "min_per_night": round(r[3], 2), "avg_per_night": round(r[4], 2), "count": r[5], "observed_at": r[6]}
           for r in latest.values()]
    out.sort(key=lambda x: (x["check_in"], x["check_out"]))
    return out[:limit]
