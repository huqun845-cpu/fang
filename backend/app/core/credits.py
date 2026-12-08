"""Stop automatic collection before the Firecrawl credits run out.

Before each scheduled run the remaining credits are read (free, cached ten minutes). Below
MIN_CREDITS automatic runs pause, and Telegram is told once a day; manual runs still work.
"""
import logging
import time

import httpx
from app.core.config import settings

log = logging.getLogger(__name__)
CREDIT_URL = "https://api.firecrawl.dev/v2/team/credit-usage"
CACHE_S = 600
WARN_EVERY_S = 86_400
_state: dict = {"at": 0.0, "key": "", "value": None, "warned": None}


async def remaining_credits(key: str) -> int | None:
    """Remaining official credits, or None when unknown (no key, network error).

    This is asked whenever there is an official key, whatever FIRECRAWL_SCRAPE_URL says: short stays
    always run on the official API, so pointing scraping at a self-hosted Firecrawl must not switch
    the guard off. Callers that only scrape through the self-hosted copy skip the check themselves.
    """
    if not key:
        return None
    now = time.monotonic()
    if _state["key"] == key and now - _state["at"] < CACHE_S:
        return _state["value"]
    value = None
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            r = await client.get(CREDIT_URL, headers={"Authorization": f"Bearer {key}"})
        if r.status_code < 400:
            data = (r.json() or {}).get("data") or {}
            raw = data.get("remainingCredits", data.get("remaining_credits"))
            value = int(raw) if raw is not None else None
    except (httpx.HTTPError, ValueError, TypeError):
        value = None
    _state.update(at=now, key=key, value=value)
    return value


async def credits_ok(key: str | None = None, send=None) -> bool:
    """False when automatic collection should pause for lack of credits."""
    from app.core.secrets import firecrawl_key

    key = key if key is not None else firecrawl_key()
    left = await remaining_credits(key)
    if left is None or left >= settings.min_credits:
        return True
    log.warning("Firecrawl credits low (%s); automatic collection paused", left)
    if send is None:
        from app.stays.notify import configured_sender
        send = configured_sender()
    now = time.monotonic()
    if send and (_state["warned"] is None or now - _state["warned"] > WARN_EVERY_S):
        _state["warned"] = now
        await send(f"⚠️ Firecrawl 只剩 {left:,} credits，低于 {settings.min_credits:,}，已暂停自动采集。"
                   "充值后会自动恢复；手动采集不受影响。")
    return False
