"""Tables for price history, watch rules and the alerts they raise."""
from datetime import UTC, date, datetime
from uuid import uuid4

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def _id() -> str:
    return uuid4().hex[:16]


def _now() -> datetime:
    return datetime.now(UTC)


class StayListingRecord(Base):
    """The latest known facts about one listing, kept so a vanished listing can still be described."""
    __tablename__ = "stay_listings"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)   # platform:listing_id
    platform: Mapped[str] = mapped_column(String(16), nullable=False)
    listing_id: Mapped[str] = mapped_column(String(60), nullable=False)
    name: Mapped[str] = mapped_column(Text, default="")
    url: Mapped[str] = mapped_column(Text, default="")
    photo: Mapped[str] = mapped_column(Text, default="")
    bedrooms: Mapped[int | None] = mapped_column(Integer)
    station: Mapped[str] = mapped_column(String(120), default="")
    station_m: Mapped[int | None] = mapped_column(Integer)
    rating: Mapped[float | None] = mapped_column(Float)
    first_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class StaySnapshot(Base):
    """One price seen for one listing and one pair of dates, in one collection run."""
    __tablename__ = "stay_snapshots"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=_id)
    job_id: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    key: Mapped[str] = mapped_column(String(80), nullable=False)
    check_in: Mapped[date] = mapped_column(Date, nullable=False)
    check_out: Mapped[date] = mapped_column(Date, nullable=False)
    total: Mapped[float] = mapped_column(Float, nullable=False)
    per_night: Mapped[float] = mapped_column(Float, nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, nullable=False)
    __table_args__ = (Index("ix_stay_snapshots_key_dates", "key", "check_in", "check_out", "observed_at"),
                      Index("ix_stay_snapshots_dates_job", "check_in", "check_out", "job_id"))


class StayWatch(Base):
    """A saved search to keep an eye on: who to tell, and about what."""
    __tablename__ = "stay_watches"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=_id)
    name: Mapped[str] = mapped_column(String(120), default="")
    check_in: Mapped[date] = mapped_column(Date, nullable=False)
    check_outs: Mapped[list] = mapped_column(JSON, default=list)
    bedrooms: Mapped[list] = mapped_column(JSON, default=list)
    platforms: Mapped[list] = mapped_column(JSON, default=list)
    max_station_m: Mapped[int | None] = mapped_column(Integer)
    max_per_night: Mapped[float | None] = mapped_column(Float)
    min_rating: Mapped[float | None] = mapped_column(Float)
    notify_new: Mapped[bool] = mapped_column(Boolean, default=True)
    notify_drop: Mapped[bool] = mapped_column(Boolean, default=True)
    notify_gone: Mapped[bool] = mapped_column(Boolean, default=False)
    drop_pct: Mapped[float] = mapped_column(Float, default=5.0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class StayAlert(Base):
    __tablename__ = "stay_alerts"
    id: Mapped[str] = mapped_column(String(16), primary_key=True, default=_id)
    watch_id: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    job_id: Mapped[str] = mapped_column(String(16), nullable=False)
    kind: Mapped[str] = mapped_column(String(8), nullable=False)    # new | drop | gone
    key: Mapped[str] = mapped_column(String(80), nullable=False)
    check_out: Mapped[date] = mapped_column(Date, nullable=False)
    old_per_night: Mapped[float | None] = mapped_column(Float)
    new_per_night: Mapped[float | None] = mapped_column(Float)
    sent: Mapped[bool] = mapped_column(Boolean, default=False)
    send_error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)
