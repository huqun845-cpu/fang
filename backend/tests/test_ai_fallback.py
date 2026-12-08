"""When a site changes its pages and the rules find nothing, AI extraction takes over and we are told."""
import asyncio

from app.collector.service import from_extracted
from app.homes.models import HomeAlert, HomeListing
from app.homes.sweep import run_sweep
from sqlalchemy import select
from tests.test_collector import EDGEPROP, PROPERTYGURU

REDESIGNED = ("<div class='new-card'>Sample Residence · RM 2,000/mo · 2 bed · 650 sqft "
              "https://www.propertyguru.com.my/listing/sample-residence-99</div>\n") * 40  # long, no markdown links
AI_ROWS = [
    {"name": "Sample Residence", "address": "Setapak, Kuala Lumpur", "price_rm": 2000, "bedrooms": 2,
     "size_sqft": 650, "url": "https://www.propertyguru.com.my/listing/sample-residence-99"},
    {"name": "Made Up Tower", "price_rm": 1500, "bedrooms": 2, "url": "https://www.propertyguru.com.my/listing/not-on-page"},
]


def test_extracted_rows_must_link_to_the_page():
    items = from_extracted(AI_ROWS, "PropertyGuru", REDESIGNED)
    assert [i.name for i in items] == ["Sample Residence"]  # the invented link is dropped
    assert items[0].features == ["ai extracted"] and items[0].size_sqft == 650


def test_sweep_falls_back_to_ai_and_raises_health_alert(session_factory):
    def fetcher(pg: str):
        async def fetch(url: str) -> str:
            if "page=" in url or "o=" in url:
                return ""
            return pg if "propertyguru" in url else EDGEPROP if "edgeprop" in url else ""
        return fetch

    calls: list[str] = []

    async def extract(url: str) -> list[dict]:
        calls.append(url)
        return AI_ROWS

    first = asyncio.run(run_sweep(session_factory, fetcher(PROPERTYGURU), cities=["kl"], deals=["rent"],
                                  extract=extract, max_ai_pages=3))
    assert first["ai_pages"] == 0 and not calls  # the rules worked

    second = asyncio.run(run_sweep(session_factory, fetcher(REDESIGNED), cities=["kl"], deals=["rent"],
                                   extract=extract, max_ai_pages=3))
    assert second["ai_pages"] == 3 and len(calls) == 3  # capped
    assert second["sources"]["PropertyGuru"]["ai"] == 3 and second["sources"]["PropertyGuru"]["read"] > 0
    with session_factory() as db:
        notes = [a.note for a in db.scalars(select(HomeAlert).where(HomeAlert.kind == "health"))]
        assert any("PropertyGuru" in n and "AI" in n for n in notes)
        assert db.get(HomeListing, "https://www.propertyguru.com.my/listing/sample-residence-99") is not None
