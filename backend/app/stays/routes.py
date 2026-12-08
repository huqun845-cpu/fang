"""HTTP API for whole-area short-stay collection."""
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.secrets import firecrawl_key
from app.db import SessionLocal
from app.stays.alexandria import Caller, StaysNotConfigured, alexandria_caller
from app.stays.export import to_html, to_xlsx
from app.stays.jobs import Job, JobStore
from app.stays.merge import filter_stays
from app.stays.models import AREAS, Stay, StayQuery
from app.stays.schedule import Schedule, ScheduleCreate, ScheduleStore

router = APIRouter(prefix="/stays", tags=["stays"])


async def _track(job: Job, stays: list[Stay]):
    from app.stays.notify import configured_sender
    from app.stays.tracking import process_run
    return await process_run(SessionLocal, job, stays, configured_sender())


@lru_cache
def get_jobs() -> JobStore:
    return JobStore(Path(settings.stays_data_dir), on_finish=_track)


@lru_cache
def get_schedules() -> ScheduleStore:
    return ScheduleStore(Path(settings.stays_data_dir))


def make_caller() -> Caller | None:
    try:
        return alexandria_caller(firecrawl_key())
    except StaysNotConfigured:
        return None


def get_caller() -> Caller:
    call = make_caller()
    if call is None:
        raise HTTPException(status_code=503, detail="日租采集还没配置：请在设置页填 Firecrawl 密钥")
    return call


Jobs = Annotated[JobStore, Depends(get_jobs)]
Schedules = Annotated[ScheduleStore, Depends(get_schedules)]


@router.get("/areas")
def list_areas():
    return [{"key": a.key, "label": a.label} for a in AREAS.values()]


@router.post("/jobs", response_model=Job, status_code=status.HTTP_202_ACCEPTED)
async def start_job(query: StayQuery, jobs: Jobs, call: Annotated[Caller, Depends(get_caller)]):
    """Start collecting every whole-home stay on the chosen platforms. Poll the job for progress."""
    return jobs.start(query, call)


@router.get("/jobs", response_model=list[Job])
def list_jobs(jobs: Jobs, limit: int = Query(20, ge=1, le=100)):
    return jobs.list(limit)


def _job(jobs: JobStore, job_id: str) -> Job:
    job = jobs.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="找不到这次采集")
    return job


@router.get("/jobs/{job_id}", response_model=Job)
def get_job(job_id: str, jobs: Jobs):
    return _job(jobs, job_id)


class StayFilters:
    def __init__(self,
                 bedrooms: Annotated[list[int] | None, Query()] = None,
                 max_station_m: int | None = Query(800, ge=0),
                 max_per_night: float | None = Query(None, ge=0),
                 min_rating: float | None = Query(None, ge=0, le=10),
                 platform: Annotated[list[str] | None, Query()] = None,
                 check_out: str | None = None,
                 cheapest_only: bool = False,
                 free_cancellation: bool = False,
                 no_prepayment: bool = False,
                 max_total: float | None = Query(None, ge=0),
                 near_lat: float | None = Query(None, ge=-90, le=90),
                 near_lon: float | None = Query(None, ge=-180, le=180),
                 near_m: int | None = Query(None, ge=100, le=20000),
                 sort: Literal["best", "price", "price_desc", "distance", "rating", "value"] = "price"):
        self.kw = {"bedrooms": bedrooms, "max_station_m": max_station_m, "max_per_night": max_per_night,
                       "min_rating": min_rating, "platforms": platform, "check_out": check_out,
                       "cheapest_only": cheapest_only, "free_cancellation": free_cancellation,
                       "no_prepayment": no_prepayment, "max_total": max_total,
                       "near": (near_lat, near_lon, near_m) if near_lat is not None and near_lon is not None
                       and near_m else None, "sort": sort}

    def apply(self, stays: list[Stay]) -> list[Stay]:
        return filter_stays(stays, **self.kw)


Filters = Annotated[StayFilters, Depends()]


@router.get("/jobs/{job_id}/stays")
def job_stays(job_id: str, jobs: Jobs, filters: Filters,
              limit: int = Query(60, ge=1, le=500), offset: int = Query(0, ge=0)):
    job = _job(jobs, job_id)
    items = filters.apply(jobs.stays(job_id))
    return {"job": job, "total": len(items), "items": items[offset:offset + limit]}


@router.get("/jobs/{job_id}/stay/{platform}/{listing_id}")
def job_stay(job_id: str, platform: str, listing_id: str, jobs: Jobs):
    """One listing from a run, for a shared link."""
    _job(jobs, job_id)
    for s in jobs.stays(job_id):
        if s.platform == platform and s.listing_id == listing_id:
            return s
    raise HTTPException(status.HTTP_404_NOT_FOUND, "这套房源不在这次采集里")


@router.get("/jobs/{job_id}/group/{group}")
def job_group(job_id: str, group: str, jobs: Jobs, check_out: str | None = None):
    """The same building and size on every platform in this run, cheapest first."""
    _job(jobs, job_id)
    same = [s for s in jobs.stays(job_id) if s.group == group]
    if not same:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "这组房源不在这次采集里")

    def night(s: Stay) -> float:
        p = s.prices.get(check_out) if check_out else None
        p = p or next(iter(s.prices.values()), None)
        return p.per_night if p else 1e12
    return sorted(same, key=night)


def _dates(job: Job) -> tuple[list[str], str]:
    return [c.isoformat() for c in job.query.check_outs], job.query.check_in.isoformat()


@router.get("/jobs/{job_id}/export.xlsx")
def export_xlsx(job_id: str, jobs: Jobs, filters: Filters):
    job = _job(jobs, job_id)
    outs, check_in = _dates(job)
    body = to_xlsx(filters.apply(jobs.stays(job_id)), outs, check_in)
    return Response(body, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="stays-{check_in}-{job_id}.xlsx"'})


@router.get("/jobs/{job_id}/export.html")
def export_html(job_id: str, jobs: Jobs, filters: Filters):
    job = _job(jobs, job_id)
    outs, check_in = _dates(job)
    body = to_html(filters.apply(jobs.stays(job_id)), outs, check_in)
    return Response(body, media_type="text/html; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="stays-{check_in}-{job_id}.html"'})


@router.get("/schedules", response_model=list[Schedule])
def list_schedules(schedules: Schedules):
    return list(schedules.items.values())


@router.post("/schedules", response_model=Schedule, status_code=status.HTTP_201_CREATED)
def add_schedule(body: ScheduleCreate, schedules: Schedules):
    """Save a collection that re-runs every N hours. The first run starts within a minute."""
    return schedules.add(body)


@router.delete("/schedules/{schedule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_schedule(schedule_id: str, schedules: Schedules):
    if not schedules.remove(schedule_id):
        raise HTTPException(status_code=404, detail="找不到这个定时采集")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/auto-status")
async def auto_status():
    """Whether scheduled collection is paused for lack of official Firecrawl credits (checking is free)."""
    from app.core.config import settings
    from app.core.credits import remaining_credits
    from app.core.secrets import firecrawl_key

    left = await remaining_credits(firecrawl_key())
    return {"remaining_credits": left, "min_credits": settings.min_credits,
            "paused": left is not None and left < settings.min_credits}


class TranslateBody(BaseModel):
    texts: list[str] = Field(min_length=1, max_length=100)
    kind: Literal["title", "text"] = "title"


def get_title_asker() -> object | None:
    """Replaced in tests; None means the real model with the saved key."""


@router.post("/translate")
async def translate_titles(body: TranslateBody, asker: Annotated[object, Depends(get_title_asker)]):
    """Chinese titles. Each title goes to the model once; later calls read the cache."""
    from app.stays.translate import translate
    out, ai = await translate(body.texts, asker, body.kind)
    return {"ai": ai, "zh": out}


# ---- saved stays (server side, so every device sees them; checked after each run)

class FavoriteAdd(BaseModel):
    job_id: str = Field(min_length=1, max_length=40)
    platform: str = Field(max_length=16)
    listing_id: str = Field(max_length=80)
    check_out: str = Field(max_length=10)


class FavoriteNote(BaseModel):
    note: str | None = Field(default=None, max_length=1000)
    status: Literal["todo", "liked", "out"] | None = None
    score: int | None = Field(default=None, ge=0, le=5)


@router.get("/favorites")
def list_favorites():
    from app.stays import favorites
    return favorites.load()


@router.post("/favorites", status_code=status.HTTP_201_CREATED)
def add_favorite(body: FavoriteAdd, jobs: Jobs):
    """Saves the stay as this run found it; later runs on the same dates update its price."""
    from app.stays import favorites
    job = _job(jobs, body.job_id)
    stay = next((s for s in jobs.stays(body.job_id)
                 if s.platform == body.platform and s.listing_id == body.listing_id), None)
    if stay is None:
        raise HTTPException(status_code=404, detail="这次采集里没有这套房源")
    return favorites.add(stay, job.query.check_in.isoformat(), body.check_out)


@router.patch("/favorites/{fav_id}")
def note_favorite(fav_id: str, body: FavoriteNote):
    from app.stays import favorites
    fav = favorites.update(fav_id, note=body.note, status=body.status, score=body.score)
    if fav is None:
        raise HTTPException(status_code=404, detail="没有这条收藏")
    return fav


@router.delete("/favorites/{fav_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_favorite(fav_id: str):
    from app.stays import favorites
    favorites.remove(fav_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---- fuller details through the official providers (Booking, Agoda), cached, within a budget

class DetailRunBody(BaseModel):
    job_id: str = Field(min_length=1, max_length=40)
    budget: int = Field(default=300, ge=5, le=1000)
    confirm: bool = False


def _detail_plan(jobs: JobStore, body: DetailRunBody):
    from app.stays import details, favorites
    job = _job(jobs, body.job_id)
    stays = jobs.stays(body.job_id)
    saved = [f["id"] for f in favorites.load()]
    return job, details.plan(stays, saved, body.budget)


@router.get("/details/status")
def detail_status():
    from app.stays import details
    return {**details.RUN.state, "cached": len(details.load()), "cost_per_listing": details.COST}


@router.post("/details/plan")
def detail_plan(body: DetailRunBody, jobs: Jobs):
    from app.stays import details
    _, picked = _detail_plan(jobs, body)
    return {"count": len(picked), "credits": len(picked) * details.COST,
            "booking": sum(s.platform == "booking" for s in picked),
            "agoda": sum(s.platform == "agoda" for s in picked)}


@router.post("/details/run", status_code=status.HTTP_202_ACCEPTED)
async def detail_run(body: DetailRunBody, jobs: Jobs, call: Annotated[Caller, Depends(get_caller)]):
    """Starts a background run. Needs confirm=true: it spends official Firecrawl credits."""
    import asyncio

    from app.core.credits import remaining_credits
    from app.stays import details
    if not body.confirm:
        raise HTTPException(status_code=400, detail="会花 Firecrawl 额度，请在页面上确认后再开始")
    if details.RUN.running:
        raise HTTPException(status_code=409, detail="已经在补详情了，请等这一轮结束")
    job, picked = _detail_plan(jobs, body)
    if not picked:
        return {"started": False, "count": 0, "detail": "需要补的房源都已经有详情了"}
    left = await remaining_credits(firecrawl_key())
    cost = len(picked) * details.COST
    if left is not None and left < cost:
        raise HTTPException(status_code=402, detail=f"Firecrawl 额度只剩 {left}，这次需要约 {cost}，请调低上限或先充值")
    nights = (job.query.check_outs[0] - job.query.check_in).days if job.query.check_outs else 1
    details.RUN.task = asyncio.create_task(details.RUN.run(call, picked, job.query.check_in, nights))
    return {"started": True, "count": len(picked), "credits": cost}


@router.get("/jobs/{job_id}/details")
def job_details(job_id: str, jobs: Jobs):
    """Cached details for this run's stays, keyed by platform:listing_id."""
    from app.stays import details, favorites
    from app.stays.models import Stay as StayModel
    _job(jobs, job_id)
    saved = [StayModel.model_validate(f["stay"]) for f in favorites.load()]
    return details.get_for(jobs.stays(job_id) + saved)


# ---- one sentence → conditions, and "帮我挑"

class UnderstandBody(BaseModel):
    q: str = Field(min_length=1, max_length=300)


@router.post("/understand")
async def understand_sentence(body: UnderstandBody):
    """Search conditions from one Chinese sentence: AI with an Anthropic key, otherwise rules."""
    from app.stays.understand import understand
    return await understand(body.q)


@router.get("/jobs/{job_id}/pick")
async def pick_for_me(job_id: str, jobs: Jobs, filters: Filters):
    """The three stays most worth booking among the filtered results, with reasons."""
    from app.stays.understand import picks
    _job(jobs, job_id)
    items = filters.apply(jobs.stays(job_id))
    out = await picks(items, filters.kw.get("check_out"))
    by_key = {s.key: s for s in items}
    out["picks"] = [{**p, "stay": by_key[p["key"]]} for p in out["picks"] if p["key"] in by_key]
    return out
