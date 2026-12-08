"""Busy or failing providers: retries, out-of-credits stops, and detail pages saved one by one."""
import asyncio

import httpx
import pytest
from app.homes import sweep as sweep_mod
from app.homes.models import HomeAlert, HomeListing, HomeSweep
from app.homes.sweep import canonical, fetch_patiently, run_sweep
from sqlalchemy import select
from tests.test_collector import EDGEPROP, PROPERTYGURU
from tests.test_home_details import MUDAH_PAGE, PG_PAGE

REQ = httpx.Request("POST", "https://api.firecrawl.dev/v2/scrape")


def status_error(code: int, body: str = '{"error":"busy"}') -> httpx.HTTPStatusError:
    resp = httpx.Response(code, text=body, request=REQ)
    return httpx.HTTPStatusError(f"{code}", request=REQ, response=resp)


@pytest.fixture(autouse=True)
def no_wait(monkeypatch):
    monkeypatch.setattr(sweep_mod, "RETRY_WAIT", 0.0)


def listing_pages(url: str) -> str:
    if "page=" in url or "o=" in url:
        return ""
    return PROPERTYGURU if "propertyguru" in url else EDGEPROP if "edgeprop" in url else ""


def test_busy_provider_is_retried():
    tries: list[str] = []

    async def fetch(url: str) -> str:
        tries.append(url)
        if len(tries) == 1:
            raise status_error(429)
        if len(tries) == 2:
            raise httpx.ReadTimeout("slow", request=REQ)
        return "page"

    assert asyncio.run(fetch_patiently(fetch, "https://x")) == "page" and len(tries) == 3


def test_rent_and_buy_together_survive_rate_limits(session_factory):
    """The first run on the server lost every buy chain to Firecrawl pushing back."""
    seen: set[str] = set()

    async def fetch(url: str) -> str:
        if url not in seen:  # every page is refused once
            seen.add(url)
            raise status_error(429)
        return listing_pages(url)

    out = asyncio.run(run_sweep(session_factory, fetch, cities=["kl"], deals=["rent", "buy"]))
    for site in ("PropertyGuru", "EdgeProp"):  # the sites this test serves pages for
        assert out["sources"][site]["errors"] == 0 and out["sources"][site]["read"] > 0


def test_out_of_credits_stops_the_sweep(session_factory):
    calls: list[str] = []

    async def fetch(url: str) -> str:
        calls.append(url)
        raise status_error(402, '{"error":"Insufficient credits"}')

    out = asyncio.run(run_sweep(session_factory, fetch, cities=["kl"], deals=["rent", "buy"]))
    assert "额度用完" in out["error"] and "Insufficient credits" in out["error"]
    assert len(calls) <= 3  # the rest of the chains do not keep spending requests


def test_one_bad_detail_page_does_not_lose_the_rest(session_factory, monkeypatch):
    from app.homes import detail  # enrich imports parse_detail when it runs

    original = detail.parse_detail

    def flaky(html: str):
        if "Partially Furnished" in html:
            raise RuntimeError("unexpected page")
        return original(html)

    monkeypatch.setattr(detail, "parse_detail", flaky)

    async def fetch_html(url: str) -> str:
        if "other-tower" in url:
            raise status_error(500, "oops")
        return PG_PAGE if "sample-residence" in url else MUDAH_PAGE

    out = asyncio.run(run_sweep(session_factory, lambda u: _async(listing_pages(u)), cities=["kl"],
                                deals=["rent"], fetch_html=fetch_html, max_details=10))
    assert out["details"] == 1 and out["details_failed"] == 2
    with session_factory() as db:
        rec = db.get(HomeListing, canonical(
            "https://www.propertyguru.com.my/property-listing/sample-residence-for-rent-1"))
        assert rec.detail_at is not None and rec.lat == 3.089
        s = db.scalars(select(HomeSweep)).one()
        assert s.sources["详情页"] == {"read": 1, "kept": 1, "errors": 2, "ai": 0}


def test_all_detail_pages_failing_raises_health_alert(session_factory):
    async def fetch_html(url: str) -> str:
        raise httpx.ConnectError("refused", request=REQ)

    out = asyncio.run(run_sweep(session_factory, lambda u: _async(listing_pages(u)), cities=["kl"],
                                deals=["rent"], fetch_html=fetch_html, max_details=10))
    assert out["details"] == 0 and out["details_failed"] == 3
    with session_factory() as db:
        notes = [a.note for a in db.scalars(select(HomeAlert).where(HomeAlert.kind == "health"))]
        assert any("详情页" in n and "全部读取失败" in n for n in notes)


def test_details_endpoint_starts_a_backfill(client, monkeypatch):
    from app.homes import routes

    async def fetch_html(url: str) -> str:
        return PG_PAGE

    called: dict = {}

    async def fake_fill(factory, fetch, limit, concurrency):
        called.update(limit=limit)
        return {"tried": 0, "ok": 0, "failed": 0}

    monkeypatch.setattr(routes, "make_html_fetcher", lambda: fetch_html)
    monkeypatch.setattr(routes, "fill_details", fake_fill)
    r = client.post("/api/v1/homes/details", json={"limit": 5})
    assert r.status_code == 202 and r.json()["limit"] == 5
    monkeypatch.setattr(routes, "make_html_fetcher", lambda: None)
    assert client.post("/api/v1/homes/details", json={}).status_code == 503


def test_fill_details_reads_pages_without_details(session_factory):
    asyncio.run(run_sweep(session_factory, lambda u: _async(listing_pages(u)), cities=["kl"], deals=["rent"]))

    async def fetch_html(url: str) -> str:
        return PG_PAGE

    out = asyncio.run(sweep_mod.fill_details(session_factory, fetch_html, 2))
    assert out["ok"] == 2
    with session_factory() as db:
        assert len(db.scalars(select(HomeListing).where(HomeListing.detail_at.is_not(None))).all()) == 2


async def _async(value):
    return value


def test_stations_found_without_fetching(session_factory):
    """Coordinates saved some other way still get their station distance (limit 0, no credits)."""
    asyncio.run(run_sweep(session_factory, lambda u: _async(listing_pages(u)), cities=["kl"], deals=["rent"]))
    with session_factory() as db:
        rec = db.scalars(select(HomeListing)).first()
        rec.lat, rec.lon = 3.0890, 101.6915
        db.commit()
    out = asyncio.run(sweep_mod.fill_details(session_factory, None, 0))
    assert out["located"] >= 1
    with session_factory() as db:
        rec = db.scalars(select(HomeListing).where(HomeListing.lat.is_not(None))).first()
        assert rec.station == "Kuchai" and 0 < rec.station_m < 1000
