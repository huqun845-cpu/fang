"""Saved collections that re-run on their own, so prices stay current without anyone asking."""
import asyncio
import json
import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from pydantic import BaseModel, Field, computed_field, model_validator

from app.stays.alexandria import Caller
from app.stays.jobs import JobStore
from app.stays.models import PLATFORMS, Platform, StayQuery

log = logging.getLogger(__name__)
KL_OFFSET = timedelta(hours=8)


class ScheduleCreate(BaseModel):
    """Either fixed dates (check_in + check_outs) or rolling ones (days_ahead + nights)."""
    name: str = Field(default="", max_length=80)
    every_hours: int = Field(default=24, ge=1, le=24 * 7)
    adaptive: bool = True   # run more often as check-in gets closer (every_hours is then ignored)
    area: str = "kuala-lumpur"
    check_in: date | None = None
    check_outs: list[date] = Field(default_factory=list, max_length=4)
    days_ahead: int | None = Field(default=None, ge=0, le=180)
    nights: list[int] = Field(default_factory=list, max_length=4)
    bedrooms: list[int] = Field(default_factory=lambda: [2, 3, 4])
    platforms: list[Platform] = Field(default_factory=lambda: list(PLATFORMS))
    max_calls: int = Field(default=400, ge=1, le=3000)
    agoda_max_pages: int = Field(default=20, ge=1, le=100)

    @model_validator(mode="after")
    def _mode(self):
        fixed = self.check_in is not None and bool(self.check_outs)
        rolling = self.days_ahead is not None and bool(self.nights)
        if fixed == rolling:
            raise ValueError("请给固定日期（入住和退房），或滚动日期（几天后入住、住几晚），二选一")
        self.query_for(today_kl())  # validates the dates
        return self

    def query_for(self, today: date) -> StayQuery:
        if self.check_in is not None:
            check_in, outs = self.check_in, self.check_outs
        else:
            check_in = today + timedelta(days=self.days_ahead or 0)
            outs = [check_in + timedelta(days=n) for n in self.nights]
        return StayQuery(area=self.area, check_in=check_in, check_outs=outs, bedrooms=self.bedrooms,
                         platforms=self.platforms, max_calls=self.max_calls,
                         agoda_max_pages=self.agoda_max_pages)


class Schedule(ScheduleCreate):
    id: str
    active: bool = True
    created_at: datetime
    last_run_at: datetime | None = None
    last_job_id: str = ""
    job_ids: list[str] = Field(default_factory=list)

    @computed_field
    @property
    def interval_minutes(self) -> int:
        """How often it runs right now (it changes as check-in approaches when adaptive)."""
        return int(self.interval(datetime.now(UTC)).total_seconds() // 60)

    def interval(self, now: datetime) -> timedelta:
        if not self.adaptive:
            return timedelta(hours=self.every_hours)
        if self.check_in is not None:
            days = (self.check_in - today_kl(now)).days
        else:
            days = self.days_ahead or 0
        return adaptive_interval(days)

    def due(self, now: datetime) -> bool:
        if not self.active:
            return False
        if self.check_in is not None and self.check_in < today_kl(now):
            return False   # the stay has started; nothing left to price
        return self.last_run_at is None or now - self.last_run_at >= self.interval(now)


# Days before check-in -> how often to re-price. Prices barely move months out and change by the
# hour in the last two days, so spending credits close to the date buys the most information.
ADAPTIVE_TIERS = ((30, timedelta(hours=12)), (7, timedelta(hours=4)), (1, timedelta(hours=1)))
LAST_MINUTE = timedelta(minutes=30)


def adaptive_interval(days_to_check_in: int) -> timedelta:
    for more_than, every in ADAPTIVE_TIERS:
        if days_to_check_in > more_than:
            return every
    return LAST_MINUTE


def today_kl(now: datetime | None = None) -> date:
    return ((now or datetime.now(UTC)) + KL_OFFSET).date()


class ScheduleStore:
    def __init__(self, root: Path):
        self.path = root / "schedules.json"
        self.items: dict[str, Schedule] = {}
        if self.path.exists():
            for raw in json.loads(self.path.read_text(encoding="utf-8")):
                s = Schedule.model_validate(raw)
                self.items[s.id] = s
        if self._merge_duplicates():
            self.save()

    @staticmethod
    def _same(s: ScheduleCreate) -> str:
        return json.dumps(ScheduleCreate.model_validate(s.model_dump()).model_dump(mode="json"), sort_keys=True)

    def _merge_duplicates(self) -> bool:
        """Tapping “save” twice used to save the same collection twice, doubling the credits it spends."""
        seen: dict[str, str] = {}
        dupes = []
        for s in sorted(self.items.values(), key=lambda x: x.created_at):
            key = self._same(s)
            if key in seen:
                dupes.append(s.id)
            else:
                seen[key] = s.id
        for i in dupes:
            self.items.pop(i)
        return bool(dupes)

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = [s.model_dump(mode="json") for s in self.items.values()]
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)

    def add(self, body: ScheduleCreate) -> Schedule:
        key = self._same(body)
        for existing in self.items.values():
            if self._same(existing) == key:
                return existing
        s = Schedule(**body.model_dump(), id=uuid.uuid4().hex[:10], created_at=datetime.now(UTC))
        self.items[s.id] = s
        self.save()
        return s

    def remove(self, schedule_id: str) -> bool:
        if self.items.pop(schedule_id, None) is None:
            return False
        self.save()
        return True

    def run_due(self, jobs: JobStore, call: Caller, now: datetime | None = None) -> list[str]:
        now = now or datetime.now(UTC)
        started = []
        for s in self.items.values():
            if not s.due(now):
                continue
            job = jobs.start(s.query_for(today_kl(now)), call)
            s.last_run_at, s.last_job_id = now, job.id
            s.job_ids = (s.job_ids + [job.id])[-30:]
            started.append(job.id)
        if started:
            self.save()
        return started


async def scheduler_loop(store: ScheduleStore, jobs: JobStore, call_factory, every_s: int = 60):
    """Check once a minute for schedules that are due. call_factory returns a Caller or None."""
    while True:
        try:
            from app.core.credits import credits_ok

            call = call_factory()
            if call is not None and any(x.due(datetime.now(UTC)) for x in store.items.values()) \
                    and await credits_ok():
                for job_id in store.run_due(jobs, call):
                    log.info("scheduled stay collection started: %s", job_id)
        except Exception:  # keep the loop alive whatever one run does
            log.exception("stay scheduler tick failed")
        await asyncio.sleep(every_s)
