"""Call Firecrawl Alexandria data providers (Booking.com, Airbnb, Agoda) over HTTP."""
import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

import httpx

ALEXANDRIA_URL = "https://api.firecrawl.dev/v2/scrape"
Caller = Callable[[str, str, dict], Awaitable[dict]]


class AlexandriaError(RuntimeError):
    def __init__(self, message: str = "", retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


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


RETRY_WAIT = 3.0   # seconds before the first retry; doubles each time
_gates: dict[tuple[int, int], asyncio.Semaphore] = {}


def _shared_gate(concurrency: int) -> asyncio.Semaphore:
    """One limit for every collection running at once, so two jobs don't trip the provider's rate limit."""
    key = (id(asyncio.get_running_loop()), concurrency)
    if key not in _gates:
        _gates[key] = asyncio.Semaphore(concurrency)
    return _gates[key]


def alexandria_caller(api_key: str, timeout: float = 90.0, concurrency: int = 6) -> Caller:
    """Return an async function that runs one provider capability and returns its data."""
    if not api_key:
        raise StaysNotConfigured("FIRECRAWL_API_KEY is not set")
    headers = {"Authorization": f"Bearer {api_key}"}

    async def call(provider: str, capability: str, options: dict) -> dict:
        body = {"alexandria": {"provider": provider, "capability": capability, "options": options}}
        last: Exception | None = None
        async with _shared_gate(concurrency):
            for attempt in range(4):
                try:
                    async with httpx.AsyncClient(timeout=timeout) as client:
                        r = await client.post(ALEXANDRIA_URL, headers=headers, json=body)
                    if r.status_code == 429 or r.status_code >= 500:
                        wait = r.headers.get("retry-after", "")
                        raise AlexandriaError(f"{provider} HTTP {r.status_code}",
                                              float(wait) if wait.replace(".", "", 1).isdigit() else None)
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
                    hinted = getattr(exc, "retry_after", None)
                    await asyncio.sleep(min(hinted, 60) if hinted else RETRY_WAIT * 2 ** attempt)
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
