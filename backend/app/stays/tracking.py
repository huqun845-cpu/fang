"""After each run: keep the prices, compare them with the run before, and raise alerts."""
import html
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.stays.jobs import Job
from app.stays.merge import filter_stays
from app.stays.models import Stay
from app.stays.tracking_models import StayAlert, StayListingRecord, StaySnapshot, StayWatch

log = logging.getLogger(__name__)
Sender = Callable[[str], Awaitable[str]]   # returns "" on success, else the error
MAX_ITEMS_PER_MESSAGE = 10
PLATFORM = {"booking": "Booking", "airbnb": "Airbnb", "agoda": "Agoda"}


def record_run(db: Session, job: Job, stays: list[Stay]) -> None:
    now = job.finished_at or datetime.now(UTC)
    known = {r.key: r for r in db.scalars(select(StayListingRecord).where(
        StayListingRecord.key.in_([s.key for s in stays])))} if stays else {}
    for s in stays:
        rec = known.get(s.key)
        if rec is None:
            rec = StayListingRecord(key=s.key, platform=s.platform, listing_id=s.listing_id, first_seen=now)
            db.add(rec)
        rec.name, rec.url, rec.photo = s.name, s.url, (s.photos[0] if s.photos else "")
        rec.bedrooms, rec.station, rec.station_m, rec.rating = s.bedrooms, s.station, s.station_m, s.rating
        rec.last_seen = now
        for p in s.prices.values():
            db.add(StaySnapshot(job_id=job.id, key=s.key, check_in=job.query.check_in,
                                check_out=p.check_out, total=p.total, per_night=p.per_night, observed_at=now))
    db.flush()


def previous_job(db: Session, check_in: date, check_out: date, job_id: str) -> str | None:
    """The latest earlier run that priced these same dates."""
    q = (select(StaySnapshot.job_id, func.max(StaySnapshot.observed_at).label("at"))
         .where(StaySnapshot.check_in == check_in, StaySnapshot.check_out == check_out,
                StaySnapshot.job_id != job_id)
         .group_by(StaySnapshot.job_id).order_by(func.max(StaySnapshot.observed_at).desc()).limit(1))
    row = db.execute(q).first()
    return row[0] if row else None


def _matches(rec: StayListingRecord, w: StayWatch, per_night: float) -> bool:
    if w.platforms and rec.platform not in w.platforms:
        return False
    if w.bedrooms and (rec.bedrooms is None or min(rec.bedrooms, 4) not in w.bedrooms):
        return False
    if w.max_station_m is not None and (rec.station_m is None or rec.station_m > w.max_station_m):
        return False
    if w.max_per_night is not None and per_night > w.max_per_night:
        return False
    return not (w.min_rating is not None and (rec.rating or 0) < w.min_rating)


def evaluate(db: Session, w: StayWatch, job: Job, stays: list[Stay]) -> list[StayAlert]:
    alerts: list[StayAlert] = []
    by_key = {s.key: s for s in stays}
    platforms_ok = {p for p, n in job.progress.found.items() if n > 0}
    job_outs = {c.isoformat() for c in job.query.check_outs}
    for co in [c for c in w.check_outs if c in job_outs]:
        co_date = date.fromisoformat(co)
        prev = previous_job(db, job.query.check_in, co_date, job.id)
        if prev is None:
            continue   # the first run for these dates is the baseline
        before = {s.key: s for s in db.scalars(select(StaySnapshot).where(
            StaySnapshot.job_id == prev, StaySnapshot.check_in == job.query.check_in,
            StaySnapshot.check_out == co_date))}
        current = filter_stays(stays, bedrooms=w.bedrooms or None, max_station_m=w.max_station_m,
                               max_per_night=w.max_per_night, min_rating=w.min_rating,
                               platforms=w.platforms or None, check_out=co)
        for s in current:
            now_price = s.prices[co].per_night
            old = before.get(s.key)
            if old is None:
                if w.notify_new:
                    alerts.append(StayAlert(watch_id=w.id, job_id=job.id, kind="new", key=s.key,
                                            check_out=co_date, new_per_night=now_price))
            elif w.notify_drop and now_price <= old.per_night * (1 - w.drop_pct / 100):
                alerts.append(StayAlert(watch_id=w.id, job_id=job.id, kind="drop", key=s.key, check_out=co_date,
                                        old_per_night=old.per_night, new_per_night=now_price))
        if w.notify_gone:
            gone_keys = [k for k in before if k not in by_key or co not in by_key[k].prices]
            recs = {r.key: r for r in db.scalars(select(StayListingRecord).where(
                StayListingRecord.key.in_(gone_keys)))} if gone_keys else {}
            for k in gone_keys:
                rec = recs.get(k)
                # a platform that returned nothing this time failed; its listings did not vanish
                if rec and rec.platform in platforms_ok and _matches(rec, w, before[k].per_night):
                    alerts.append(StayAlert(watch_id=w.id, job_id=job.id, kind="gone", key=k, check_out=co_date,
                                            old_per_night=before[k].per_night))
    return alerts


def format_message(w: StayWatch, alerts: list[StayAlert], recs: dict[str, StayListingRecord],
                   check_in: date) -> str:
    counts = {k: sum(a.kind == k for a in alerts) for k in ("drop", "new", "gone")}
    parts = [f"{n} 套{label}" for k, label in (("drop", "降价"), ("new", "新房源"), ("gone", "下架或订满"))
             if (n := counts[k])]
    title = html.escape(w.name or "日租监控")
    lines = [f"<b>{title}</b>：{'，'.join(parts)}（{check_in:%m-%d} 入住）"]
    order = {"drop": 0, "new": 1, "gone": 2}
    for a in sorted(alerts, key=lambda a: (order[a.kind], a.new_per_night or a.old_per_night or 0))[:MAX_ITEMS_PER_MESSAGE]:
        r = recs.get(a.key)
        name = html.escape((r.name if r else a.key)[:60])
        where = f"{r.bedrooms}房 · {html.escape(r.station)} {r.station_m}米" if r and r.station else ""
        if a.kind == "drop":
            price = f"RM {a.old_per_night:.0f} → <b>RM {a.new_per_night:.0f}</b>/晚"
        elif a.kind == "new":
            price = f"<b>RM {a.new_per_night:.0f}</b>/晚"
        else:
            price = f"原价 RM {a.old_per_night:.0f}/晚，已查不到"
        label = {"drop": "降价", "new": "新", "gone": "没了"}[a.kind]
        plat = PLATFORM.get(r.platform, "") if r else ""
        link = f' <a href="{html.escape(r.url)}">打开</a>' if r and r.url.startswith("https://") else ""
        lines.append(f"• [{label}] {price} · {a.check_out:%m-%d}退房 · {where} · {plat} {name}{link}")
    if len(alerts) > MAX_ITEMS_PER_MESSAGE:
        lines.append(f"还有 {len(alerts) - MAX_ITEMS_PER_MESSAGE} 条，打开系统查看。")
    return "\n".join(lines)


async def process_run(session_factory: Callable[[], Session], job: Job, stays: list[Stay],
                      send: Sender | None) -> list[StayAlert]:
    """Save the run's prices, check every watch on these dates, and send one message per watch."""
    if job.status != "done":
        return []
    raised: list[StayAlert] = []
    with session_factory() as db:
        watches = list(db.scalars(select(StayWatch).where(StayWatch.active.is_(True),
                                                           StayWatch.check_in == job.query.check_in)))
        # evaluate before recording, so this run's own snapshots are not its "previous" run
        per_watch = [(w, evaluate(db, w, job, stays)) for w in watches]
        from app.stays import favorites
        fav_alerts = favorites.evaluate(job, stays)
        if fav_alerts:
            per_watch.append((favorites.watch_for_message(), fav_alerts))
        record_run(db, job, stays)
        for w, alerts in per_watch:
            if not alerts:
                continue
            db.add_all(alerts)
            raised += alerts
            if send is not None:
                recs = {r.key: r for r in db.scalars(select(StayListingRecord).where(
                    StayListingRecord.key.in_([a.key for a in alerts])))}
                error = await send(format_message(w, alerts, recs, job.query.check_in))
                for a in alerts:
                    a.sent, a.send_error = not error, error
        db.commit()
    return raised
