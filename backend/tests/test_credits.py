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
