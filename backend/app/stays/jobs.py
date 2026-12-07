"""Run a whole-area collection in the background and keep every result on disk."""
import asyncio
import json
import logging
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from app.stays.alexandria import Caller, CallStats, budgeted
from app.stays.merge import add_stations, group_same_building, merge_dates
from app.stays.models import AREAS, Stay, StayQuery
from app.stays.platforms import COLLECTORS

log = logging.getLogger(__name__)
OnFinish = Callable[["Job", list[Stay]], Awaitable[object]]


class JobProgress(BaseModel):
    calls: int = 0
    failed_calls: int = 0
    max_calls: int = 0
    by_provider: dict[str, int] = Field(default_factory=dict)
    found: dict[str, int] = Field(default_factory=dict)
    log: list[str] = Field(default_factory=list)


class Job(BaseModel):
    id: str
    status: Literal["running", "done", "failed"] = "running"
    query: StayQuery
    progress: JobProgress = Field(default_factory=JobProgress)
    started_at: datetime
    finished_at: datetime | None = None
    error: str = ""
    total: int = 0


async def collect(query: StayQuery, call: Caller, progress: JobProgress) -> list[Stay]:
    """Query every platform for every check-out date at once, then merge and enrich."""
    stats = CallStats(max_calls=query.max_calls)
    progress.max_calls = query.max_calls
    budget = budgeted(call, stats)

    def sync() -> None:
        progress.calls, progress.failed_calls = stats.calls, stats.failed
        progress.by_provider = dict(stats.by_provider)

    async def capped(provider: str, capability: str, options: dict) -> dict:
        # keep the page's “calls n/400” moving even before the first log line
        try:
            return await budget(provider, capability, options)
        finally:
            sync()
    area = AREAS[query.area]

    def log(msg: str) -> None:
        progress.log.append(f"{datetime.now(UTC):%H:%M:%S} {msg}")
        progress.log[:] = progress.log[-200:]
        sync()

    async def run(platform: str, check_out) -> list[Stay]:
        try:
            got = await COLLECTORS[platform](capped, query, area, check_out, log)
        except Exception as exc:  # noqa: BLE001 - one platform failing must not lose the others
            log(f"{platform} to {check_out} stopped: {exc}")
            return []
        progress.found[platform] = progress.found.get(platform, 0) + len(got)
        return got

    batches = await asyncio.gather(*[run(p, c) for c in query.check_outs for p in query.platforms])
    stays = merge_dates(list(batches))
    add_stations(stays)
    group_same_building(stays, query.check_outs[0].isoformat())
    log(f"done: {len(stays)} listings after merging, {stats.calls} calls")
    return stays


JOB_TIMEOUT_S = 40 * 60   # a run that has not finished by then is stuck, not slow


class JobStore:
    def __init__(self, root: Path, on_finish: OnFinish | None = None):
        self.root = root
        self.on_finish = on_finish
        self.jobs: dict[str, Job] = {}
        self.results: dict[str, list[Stay]] = {}
        self.tasks: set[asyncio.Task] = set()

    def _path(self, job_id: str) -> Path:
        return self.root / f"{job_id}.json"

    def start(self, query: StayQuery, call: Caller) -> Job:
        job = Job(id=uuid.uuid4().hex[:12], query=query, started_at=datetime.now(UTC))
        self.jobs[job.id] = job
        task = asyncio.create_task(self._run(job, call))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return job

    async def _run(self, job: Job, call: Caller) -> None:
        try:
            stays = await asyncio.wait_for(collect(job.query, call, job.progress), JOB_TIMEOUT_S)
            job.status, job.total = "done", len(stays)
            self.results[job.id] = stays
        except TimeoutError:
            job.status, job.error = "failed", f"采集超过 {JOB_TIMEOUT_S // 60} 分钟没完成，已停止"
            stays = []
        except Exception as exc:  # noqa: BLE001 - record any failure on the job
            job.status, job.error = "failed", str(exc)
            stays = []
        job.finished_at = datetime.now(UTC)
        if self.on_finish is not None and job.status == "done":
            try:
                alerts = await self.on_finish(job, stays)
                if alerts:
                    job.progress.log.append(f"{len(alerts)} alerts raised")
            except Exception as exc:  # tracking must not lose the run itself
                log.exception("stay tracking failed for %s", job.id)
                job.progress.log.append(f"price tracking failed: {exc}")
        self.save(job, stays)

    def save(self, job: Job, stays: list[Stay]) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        payload = {"job": job.model_dump(mode="json"), "stays": [s.model_dump(mode="json") for s in stays]}
        tmp = self._path(job.id).with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self._path(job.id))

    def _load(self, job_id: str) -> Job | None:
        if not job_id.isalnum():
            return None
        path = self._path(job_id)
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        job = Job.model_validate(data["job"])
        self.jobs[job.id] = job
        self.results[job.id] = [Stay.model_validate(s) for s in data["stays"]]
        return job

    def get(self, job_id: str) -> Job | None:
        return self.jobs.get(job_id) or self._load(job_id)

    def stays(self, job_id: str) -> list[Stay]:
        if job_id not in self.results:
            self._load(job_id)
        return self.results.get(job_id, [])

    def list(self, limit: int = 20) -> list[Job]:
        if self.root.exists():
            for path in self.root.glob("*.json"):
                # schedules.json and other stores share this folder: only job ids are job files.
                if path.stem in self.jobs or not path.stem.isalnum():
                    continue
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                    self.jobs[path.stem] = Job.model_validate(data["job"])
                except (ValueError, KeyError, TypeError, OSError):
                    continue
        return sorted(self.jobs.values(), key=lambda j: j.started_at, reverse=True)[:limit]
