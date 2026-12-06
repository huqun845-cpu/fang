"""Call Firecrawl Alexandria data providers (Booking.com, Airbnb, Agoda) over HTTP."""
import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

import httpx

ALEXANDRIA_URL = "https://api.firecrawl.dev/v2/scrape"
Caller = Callable[[str, str, dict], Awaitable[dict]]


class AlexandriaError(RuntimeError):
    pass


class BudgetExceeded(AlexandriaError):
    pass


class StaysNotConfigured(RuntimeError):
    pass


@dataclass
class CallStats:
    """Counts provider calls so a collection run stays inside its budget."""
    max_calls: int
    calls: int = 0
    failed: int = 0
    by_provider: dict[str, int] = field(default_factory=dict)

    def take(self, provider: str) -> None:
        if self.calls >= self.max_calls:
            raise BudgetExceeded(f"call budget of {self.max_calls} reached")
        self.calls += 1
        self.by_provider[provider] = self.by_provider.get(provider, 0) + 1


def alexandria_caller(api_key: str, timeout: float = 90.0, concurrency: int = 6) -> Caller:
    """Return an async function that runs one provider capability and returns its data."""
    if not api_key:
        raise StaysNotConfigured("FIRECRAWL_API_KEY is not set")
    sem = asyncio.Semaphore(concurrency)
    headers = {"Authorization": f"Bearer {api_key}"}

    async def call(provider: str, capability: str, options: dict) -> dict:
        body = {"alexandria": {"provider": provider, "capability": capability, "options": options}}
        last: Exception | None = None
        async with sem:
            for attempt in range(3):
                try:
                    async with httpx.AsyncClient(timeout=timeout) as client:
                        r = await client.post(ALEXANDRIA_URL, headers=headers, json=body)
                    if r.status_code == 429 or r.status_code >= 500:
                        raise AlexandriaError(f"{provider} HTTP {r.status_code}")
                    r.raise_for_status()
                    results = (r.json().get("data") or {}).get("alexandria") or []
                    if not results:
                        raise AlexandriaError(f"{provider} returned no result")
                    res = results[0]
                    if res.get("error"):
                        raise AlexandriaError(f"{provider}: {res['error']}")
                    return res.get("data") or {}
                except (httpx.HTTPError, AlexandriaError, ValueError) as exc:
                    last = exc
                    if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code < 500:
                        break
                    await asyncio.sleep(1.5 * (attempt + 1))
        raise AlexandriaError(str(last))
    return call


def budgeted(call: Caller, stats: CallStats) -> Caller:
    async def wrapped(provider: str, capability: str, options: dict) -> dict:
        stats.take(provider)
        try:
            return await call(provider, capability, options)
        except AlexandriaError:
            stats.failed += 1
            raise
    return wrapped
