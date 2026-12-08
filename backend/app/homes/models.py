"""Tables for rent and buy listings collected in the background."""
from datetime import UTC, datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def now_utc() -> datetime:
    return datetime.now(UTC)


class HomeListing(Base):
    """One listing as seen on one site. `group_key` joins the same unit across sites."""
    __tablename__ = "home_listings"
    key: Mapped[str] = mapped_column(String(600), primary_key=True)  # canonical url
    source: Mapped[str] = mapped_column(String(40), index=True)
    city: Mapped[str] = mapped_column(String(8), index=True)
    deal: Mapped[str] = mapped_column(String(8), index=True)
    name: Mapped[str] = mapped_column(String(300), default="")
    title: Mapped[str] = mapped_column(String(300), default="")
    area: Mapped[str] = mapped_column(String(300), default="")
    url: Mapped[str] = mapped_column(Text)
    price: Mapped[int] = mapped_column(Integer, index=True)
    first_price: Mapped[int] = mapped_column(Integer)
    lowest_price: Mapped[int] = mapped_column(Integer)
    price_cuts: Mapped[int] = mapped_column(Integer, default=0)
    bedrooms: Mapped[int | None] = mapped_column(Integer, index=True)
    bathrooms: Mapped[int | None] = mapped_column(Integer)
    size_sqft: Mapped[float | None] = mapped_column(Float)
    psf: Mapped[float | None] = mapped_column(Float)
    features: Mapped[list] = mapped_column(JSON, default=list)
    group_key: Mapped[str] = mapped_column(String(300), index=True, default="")
    # filled from the listing's own page (or from another listing in the same building)
    lat: Mapped[float | None] = mapped_column(Float)
    lon: Mapped[float | None] = mapped_column(Float)
    photos: Mapped[list | None] = mapped_column(JSON)
    furnishing: Mapped[str | None] = mapped_column(String(40))
    station: Mapped[str | None] = mapped_column(String(120))
    station_line: Mapped[str | None] = mapped_column(String(40))
    station_m: Mapped[int | None] = mapped_column(Integer)
    phone: Mapped[str | None] = mapped_column(String(20))
    videos: Mapped[list | None] = mapped_column(JSON)  # None = page not read since videos were added  # advertiser's number, when the page shows one
    detail_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, index=True)
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, index=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)


class HomePrice(Base):
    """A price change: written when a listing first appears and whenever its price moves."""
    __tablename__ = "home_prices"
    __table_args__ = (Index("ix_home_prices_key_time", "key", "observed_at"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(600))
    price: Mapped[int] = mapped_column(Integer)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class HomeSweep(Base):
    """One background sweep, with per-source counts so a broken site shows up."""
    __tablename__ = "home_sweeps"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(8), index=True)  # full | fresh
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fetches: Mapped[int] = mapped_column(Integer, default=0)
    read: Mapped[int] = mapped_column(Integer, default=0)
    new: Mapped[int] = mapped_column(Integer, default=0)
    changed: Mapped[int] = mapped_column(Integer, default=0)
    sources: Mapped[dict] = mapped_column(JSON, default=dict)  # {"PropertyGuru": {"read": n, "errors": n}}
    error: Mapped[str] = mapped_column(Text, default="")


class HomeWatch(Base):
    __tablename__ = "home_watches"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), default="")
    city: Mapped[str] = mapped_column(String(8))
    deal: Mapped[str] = mapped_column(String(8))
    bedrooms: Mapped[int | None] = mapped_column(Integer)
    min_price: Mapped[int | None] = mapped_column(Integer)
    max_price: Mapped[int | None] = mapped_column(Integer)
    keyword: Mapped[str] = mapped_column(String(120), default="")
    notify_new: Mapped[bool] = mapped_column(Boolean, default=True)
    notify_drop: Mapped[bool] = mapped_column(Boolean, default=True)
    drop_pct: Mapped[float] = mapped_column(Float, default=3)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


class HomeAlert(Base):
    __tablename__ = "home_alerts"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    watch_id: Mapped[int | None] = mapped_column(Integer, index=True)  # None: a source health alert
    sweep_id: Mapped[int] = mapped_column(Integer, index=True)
    kind: Mapped[str] = mapped_column(String(10))  # new | drop | health
    key: Mapped[str] = mapped_column(String(600), default="")
    old_price: Mapped[int | None] = mapped_column(Integer)
    new_price: Mapped[int | None] = mapped_column(Integer)
    note: Mapped[str] = mapped_column(Text, default="")
    sent: Mapped[bool] = mapped_column(Boolean, default=False)
    send_error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, index=True)


class HomeFavorite(Base):
    """A listing saved for viewing, with how the visit went."""
    __tablename__ = "home_favorites"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    key: Mapped[str] = mapped_column(String(600), unique=True)
    status: Mapped[str] = mapped_column(String(10), default="todo")  # todo | liked | out
    note: Mapped[str] = mapped_column(Text, default="")
    score: Mapped[int | None] = mapped_column(Integer)  # 1-5 stars from the visit
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc)


DETAIL_COLUMNS = ["lat", "lon", "photos", "furnishing", "station", "station_line", "station_m",
                  "detail_at"]
TABLES = [HomeListing.__table__, HomePrice.__table__, HomeSweep.__table__, HomeWatch.__table__,
          HomeAlert.__table__]
