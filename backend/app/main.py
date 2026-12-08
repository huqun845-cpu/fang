import asyncio
import contextlib
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.admin_settings import router as admin_router
from app.api import router
from app.core import auth
from app.core.config import settings
from app.db import SessionLocal
from app.homes import routes as homes_routes
from app.homes.sweep import homes_loop
from app.outreach import routes as outreach_routes
from app.stays import routes as stays_routes
from app.stays import tracking_routes
from app.stays.schedule import scheduler_loop


@asynccontextmanager
async def lifespan(_: FastAPI):
    tasks = []
    if settings.stays_scheduler:
        tasks.append(asyncio.create_task(scheduler_loop(
            stays_routes.get_schedules(), stays_routes.get_jobs(), stays_routes.make_caller)))
    if settings.homes_scheduler:
        tasks.append(asyncio.create_task(homes_loop(
            SessionLocal, homes_routes.make_fetcher, homes_routes.make_sender,
            homes_routes.sweep_config, homes_routes.make_html_fetcher,
            homes_routes.make_extractor)))
    yield
    for task in tasks:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan,
              description="Verified accommodation discovery foundation")
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list,
                   allow_credentials=False, allow_methods=["GET", "POST", "PUT", "DELETE"],
                   allow_headers=["Authorization", "Content-Type"])
app.middleware("http")(auth.require_login)
app.include_router(auth.router, prefix=settings.api_v1_prefix)
app.include_router(router, prefix=settings.api_v1_prefix)
app.include_router(stays_routes.router, prefix=settings.api_v1_prefix)
app.include_router(admin_router, prefix=settings.api_v1_prefix)
app.include_router(tracking_routes.router, prefix=settings.api_v1_prefix)
app.include_router(homes_routes.router, prefix=settings.api_v1_prefix)
app.include_router(outreach_routes.router, prefix=settings.api_v1_prefix)

@app.get("/")
def root():
    return {"name": settings.app_name, "docs": "/docs", "api": settings.api_v1_prefix}
