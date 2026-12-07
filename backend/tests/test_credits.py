"""Automatic collection pauses when Firecrawl credits run low, and says so once."""
import asyncio

from app.core import credits


def test_pause_below_minimum_and_warn_once(monkeypatch):
    sent: list[str] = []

    async def send(text: str) -> str:
        sent.append(text)
        return ""

    async def low(key):
        return 1200

    async def plenty(key):
        return 50_000

    async def unknown(key):
        return None

    credits._state["warned"] = None
    monkeypatch.setattr(credits, "remaining_credits", low)
    assert asyncio.run(credits.credits_ok("k", send)) is False
    assert asyncio.run(credits.credits_ok("k", send)) is False
    assert len(sent) == 1 and "1,200" in sent[0]
    monkeypatch.setattr(credits, "remaining_credits", plenty)
    assert asyncio.run(credits.credits_ok("k", send)) is True
    monkeypatch.setattr(credits, "remaining_credits", unknown)
    assert asyncio.run(credits.credits_ok("k", send)) is True  # unknown never blocks


def test_self_hosted_scraping_does_not_switch_off_the_guard(monkeypatch):
    """Short stays always spend official credits, so the check must still run."""
    from app.core.config import settings

    asked: list[str] = []

    class Resp:
        status_code = 200

        @staticmethod
        def json():
            return {"data": {"remainingCredits": 1023}}

    class Client:
        def __init__(self, **kw):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url, headers):
            asked.append(url)
            return Resp()

    monkeypatch.setattr(settings, "firecrawl_scrape_url", "http://firecrawl:3002/v2/scrape")
    monkeypatch.setattr(credits.httpx, "AsyncClient", Client)
    credits._state.update(at=0.0, key="", value=None)
    assert asyncio.run(credits.remaining_credits("fc-key")) == 1023 and asked
    assert asyncio.run(credits.remaining_credits("")) is None


def test_auto_status_reports_pause(client, monkeypatch):
    async def low(key):
        return 1023
    monkeypatch.setattr(credits, "remaining_credits", low)
    r = client.get("/api/v1/stays/auto-status").json()
    assert r["paused"] is True and r["remaining_credits"] == 1023
