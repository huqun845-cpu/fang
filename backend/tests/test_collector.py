"""Collector tests. Fixtures are synthetic markdown shaped like each portal's search page."""
import asyncio
import time

import httpx
import pytest
from app.api import get_fetcher
from app.collector import service
from app.collector.parser import parse_listings
from app.collector.service import run_search
from app.collector.sites import SearchCriteria, build_queries
from app.main import app


@pytest.fixture(autouse=True)
def _empty_search_cache():
    service._cache.clear()
    yield
    service._cache.clear()


BR = "\\\\\n\\\\\n"  # how Firecrawl renders line breaks inside a link

PROPERTYGURU = (
    "[3 Photos](https://www.propertyguru.com.my/property-listing/sample-residence-for-rent-1#media)\n"
    f"[Fully Furnished Corner Unit Near MRT{BR}* * *{BR}RM 2,000 /mo{BR}RM 3.08 psf{BR}"
    f"**Sample Residence**{BR}Jalan Contoh, Setapak, Kuala Lumpur{BR}2{BR}2{BR}650 sqft{BR}"
    f"Condominium{BR}Listed on Dec 06, 2026 (9h ago)"
    "](https://www.propertyguru.com.my/property-listing/sample-residence-for-rent-1)\n"
    f"[Big Family Unit{BR}* * *{BR}RM 4,500 /mo{BR}**Other Tower**{BR}Jalan Dua, Cheras, Kuala Lumpur"
    f"{BR}3{BR}2{BR}1,200 sqft](https://www.propertyguru.com.my/property-listing/other-tower-2)\n"
)
MUDAH_SALE = (
    f"[RM 420,0008%RM 458 000{BR}Upgraded Unit Near Mall{BR}The Example, Gelugor, Penang{BR}"
    f"3{BR}2{BR}850 sq.ft{BR}Condominium](https://www.mudah.my/upgraded-unit-near-mall-111.htm)\n"
)
EDGEPROP = (
    "[**Selangor Place**](https://www.edgeprop.my/listing/rental/1/selangor-place)\n"
    f"[Petaling Jaya, Selangor{BR}RM 2,500(RM 3.24 Psf){BR}3 Bed(s){BR}2 Bath(s){BR}1,000 sqft]"
    "(https://www.edgeprop.my/listing/rental/1/selangor-place)\n"
    "[**KL Place**](https://www.edgeprop.my/listing/rental/2/kl-place)\n"
    f"[Cheras, Kuala Lumpur{BR}RM 2,800(RM 2.75 Psf){BR}3 Bed(s){BR}2 Bath(s){BR}1,020 sqft]"
    "(https://www.edgeprop.my/listing/rental/2/kl-place)\n"
)
IBILIK = (
    f"[Popular{BR}**Quiet Room Near LRT**{BR}Kuchai Lama, Kuala Lumpur{BR}Rm800 per month promo"
    f"{BR}Private bathroom{BR}MYR750/ month](https://www.ibilik.com/room-rentals/abc/quiet-room)\n"
)


def test_parse_propertyguru_card():
    items = parse_listings(PROPERTYGURU, "PropertyGuru")
    assert len(items) == 2
    first = items[0]
    assert (first.name, first.price, first.bedrooms, first.bathrooms) == ("Sample Residence", 2000, "2", "2")
    assert first.area == "Jalan Contoh, Setapak, Kuala Lumpur"
    assert first.size_sqft == 650
    assert "near rail" in first.features and "fully furnished" in first.features


def test_mudah_discount_price_not_glued():
    items = parse_listings(MUDAH_SALE, "Mudah")
    assert items[0].price == 420000


def test_ibilik_prefers_structured_monthly_price():
    item = parse_listings(IBILIK, "iBilik")[0]
    assert item.price == 800  # first monthly price in the card
    assert item.name == "Quiet Room Near LRT"


def test_build_queries_uses_server_filters():
    c = SearchCriteria(city="kl", deal="rent", min_price=1500, max_price=3000, bedrooms=2)
    urls = {q.site: q.url for q in build_queries(c)}
    assert urls["PropertyGuru"].endswith("/property-for-rent/in-kuala-lumpur-58jok?minPrice=1500&maxPrice=3000&bedrooms=2")
    assert urls["Mudah"].endswith("/kuala-lumpur/properties-for-rent?monthly_rent=1500-3000")
    assert "Speedhome" in urls and "iBilik" not in urls
    page2 = {q.site: q.url for q in build_queries(c, 2)}
    assert page2["PropertyGuru"].endswith("&page=2") and page2["Mudah"].endswith("&o=2")


def test_run_search_filters_merges_and_reports_sources():
    pages = {"propertyguru": PROPERTYGURU, "edgeprop": EDGEPROP}

    async def fake_fetch(url: str) -> str:
        return next((md for k, md in pages.items() if k in url), "")

    c = SearchCriteria(city="kl", max_price=3000, bedrooms=2)
    out = asyncio.run(run_search(c, fake_fetch))
    names = [i["name"] for i in out["items"]]
    assert names == ["Sample Residence", "KL Place"]  # over-budget and out-of-state removed, sorted by price
    by_site = {s["site"]: s for s in out["sources"]}
    assert by_site["PropertyGuru"]["matched"] == 1 and by_site["PropertyGuru"]["read"] == 2
    assert by_site["Mudah"]["error"] and by_site["Facebook"]["scraped"] is False


def test_search_endpoint(client):
    async def fake_fetch(url: str) -> str:
        return PROPERTYGURU if "propertyguru" in url else ""
    app.dependency_overrides[get_fetcher] = lambda: fake_fetch
    r = client.get("/api/v1/search?city=kl&deal=rent&max_price=3000")
    assert r.status_code == 200
    assert r.json()["items"][0]["price"] == 2000


def test_search_endpoint_without_key_returns_503(client):
    r = client.get("/api/v1/search?city=kl")
    assert r.status_code == 503


def test_search_rejects_unknown_city(client):
    app.dependency_overrides[get_fetcher] = lambda: None
    assert client.get("/api/v1/search?city=xx").status_code == 422


def test_repeat_search_is_served_from_cache():
    calls = []

    async def fake_fetch(url: str) -> str:
        calls.append(url)
        return PROPERTYGURU if "propertyguru" in url else ""

    c = SearchCriteria(city="kl", max_price=3000)
    first = asyncio.run(run_search(c, fake_fetch))
    n = len(calls)
    assert asyncio.run(run_search(c, fake_fetch)) == first and len(calls) == n


def test_timeout_is_not_retried():
    calls = []

    async def slow_fetch(url: str) -> str:
        calls.append(url)
        raise httpx.ReadTimeout("slow")

    out = asyncio.run(run_search(SearchCriteria(city="kl"), slow_fetch))
    scraped = [s for s in out["sources"] if s["scraped"]]
    assert len(calls) == len(scraped) and all(s["error"] == "ReadTimeout" for s in scraped)


def test_deep_search_reads_pages_at_the_same_time():
    async def fake_fetch(url: str) -> str:
        await asyncio.sleep(0.2)
        return PROPERTYGURU if "propertyguru" in url else ""

    start = time.monotonic()
    out = asyncio.run(run_search(SearchCriteria(city="kl", deep=True), fake_fetch))
    assert time.monotonic() - start < 0.35  # page 1 and page 2 together, not one after the other
    assert next(s for s in out["sources"] if s["site"] == "PropertyGuru")["read"] == 4
