"""Run a live search across the portals and merge the results."""
import asyncio
import re
import time
from collections.abc import Awaitable, Callable

import httpx

from app.collector.parser import ParsedListing, parse_listings
from app.collector.sites import CITIES, STATE_WORDS, SearchCriteria, SiteQuery, build_queries

Fetcher = Callable[[str], Awaitable[str]]
FIRECRAWL_URL = "https://api.firecrawl.dev/v2/scrape"
FETCH_ERRORS = (httpx.HTTPError, TimeoutError, ValueError, KeyError)


class CollectorNotConfigured(RuntimeError):
    pass


def firecrawl_fetcher(api_key: str, timeout: float = 45.0, fmt: str = "markdown") -> Fetcher:
    """Fetch a page's markdown (or, with fmt="rawHtml", its HTML) through the Firecrawl scrape API."""
    from app.core.config import settings

    endpoint = settings.firecrawl_scrape_url or FIRECRAWL_URL
    if not api_key and endpoint == FIRECRAWL_URL:  # a self-hosted Firecrawl may run without a key
        raise CollectorNotConfigured("FIRECRAWL_API_KEY is not set")
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}

    async def fetch(url: str) -> str:
        async with httpx.AsyncClient(timeout=timeout) as client:
            r = await client.post(endpoint, headers=headers,
                                  json={"url": url, "formats": [fmt], "onlyMainContent": fmt == "markdown"})
            r.raise_for_status()
            body = r.json()
            data = body.get("data") or {}
            if not data.get(fmt) and body.get("error"):
                raise ValueError(f"Firecrawl: {str(body['error'])[:200]}")
            return data.get(fmt) or ""
    return fetch


Extractor = Callable[[str], Awaitable[list[dict]]]
LISTING_SCHEMA = {
    "type": "object",
    "properties": {"listings": {"type": "array", "items": {"type": "object", "properties": {
        "name": {"type": "string", "description": "building or project name"},
        "title": {"type": "string"},
        "address": {"type": "string"},
        "price_rm": {"type": "number", "description": "monthly rent or sale price in RM"},
        "bedrooms": {"type": "integer"},
        "bathrooms": {"type": "integer"},
        "size_sqft": {"type": "number"},
        "url": {"type": "string", "description": "the listing's own link, exactly as on the page"},
    }, "required": ["price_rm", "url"]}}},
    "required": ["listings"],
}
EXTRACT_PROMPT = ("Every property listing card on this search results page: building name, title, address, "
                  "price in RM, bedrooms, bathrooms, built-up size in sq ft and the listing's link. "
                  "Copy links exactly; skip ads and anything that is not a listing.")


def firecrawl_extractor(api_key: str, timeout: float = 90.0) -> Extractor:
    """AI extraction of the listings on a page (Firecrawl JSON format, about 5 credits a page)."""
    from app.core.config import settings

    endpoint = settings.firecrawl_scrape_url or FIRECRAWL_URL
    if not api_key and endpoint == FIRECRAWL_URL:
        raise CollectorNotConfigured("FIRECRAWL_API_KEY is not set")
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}

    async def extract(url: str) -> list[dict]:
        async with httpx.AsyncClient(timeout=timeout) as client:
            r = await client.post(endpoint, headers=headers, json={
                "url": url, "formats": [{"type": "json", "schema": LISTING_SCHEMA, "prompt": EXTRACT_PROMPT}]})
            r.raise_for_status()
            data = (r.json().get("data") or {}).get("json") or {}
            rows = data.get("listings") if isinstance(data, dict) else None
            return [x for x in rows or [] if isinstance(x, dict)]
    return extract


def from_extracted(rows: list[dict], source: str, page_md: str) -> list[ParsedListing]:
    """Turn AI-extracted rows into listings, keeping only links that really are on the page."""
    out = []
    for x in rows:
        url = str(x.get("url") or "").strip()
        try:
            price = round(float(x.get("price_rm") or 0))
        except (TypeError, ValueError):
            continue
        if not url.startswith("https://") or url.split("?")[0] not in page_md or not 50 <= price < 100_000_000:
            continue
        size = x.get("size_sqft")
        out.append(ParsedListing(
            source=source, name=str(x.get("name") or x.get("title") or "")[:140],
            title=str(x.get("title") or x.get("name") or "")[:140], area=str(x.get("address") or "")[:300],
            price=price, bedrooms=str(x.get("bedrooms") or ""), bathrooms=str(x.get("bathrooms") or ""),
            size_sqft=float(size) if isinstance(size, (int, float)) and 80 < size < 100_000 else None,
            listed="", url=url, features=["ai extracted"]))
    return out


def _first_int(value: str) -> int:
    m = re.match(r"\d+", value or "")
    return int(m.group()) if m else 0


def keep(item: ParsedListing, c: SearchCriteria) -> bool:
    if not item.price or not item.name:
        return False
    if not (item.bedrooms or item.size_sqft or item.area):
        return False
    if c.min_price and item.price < c.min_price:
        return False
    if c.max_price and item.price > c.max_price:
        return False
    beds = _first_int(item.bedrooms)
    if c.bedrooms and beds and beds < c.bedrooms:
        return False
    area = item.area.lower()
    own = CITIES[c.city].states
    if any(s not in own and s in area for s in STATE_WORDS) and not any(s in area for s in own):
        return False
    if c.keyword:
        words = [w.strip().lower() for w in re.split(r"[,，、]+", c.keyword) if w.strip()]
        hay = f"{item.name} {item.area} {item.title}".lower()
        if words and not any(w in hay for w in words):
            return False
    return True


def dedupe(items: list[ParsedListing]) -> list[ParsedListing]:
    seen: set[str] = set()
    out = []
    for x in items:
        key = f"{x.name.split(',')[0].strip()}|{x.price}|{_first_int(x.bedrooms)}".lower()
        if key in seen or x.url in seen:
            continue
        seen.update({key, x.url})
        out.append(x)
    return out


async def _fetch_with_retry(fetch: Fetcher, url: str) -> str:
    last: Exception | None = None
    for _ in range(2):
        try:
            md = await fetch(url)
            if not md or re.search(r"Page not found|Error code 404", md[:600], re.IGNORECASE):
                raise LookupError("empty page")
            return md
        except (LookupError, httpx.TimeoutException, TimeoutError):
            raise  # a slow site will not get faster on a second try
        except FETCH_ERRORS as exc:  # quick network or provider error: retry once
            last = exc
    raise last or LookupError("fetch failed")


CACHE_SECONDS = 600
_cache: dict[str, tuple[float, dict]] = {}


async def run_search(c: SearchCriteria, fetch: Fetcher) -> dict:
    """Search all sources at once; repeat searches within 10 minutes come from memory."""
    key = c.model_dump_json()
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return hit[1]
    result = await _run_search(c, fetch)
    if any(s["read"] for s in result["sources"]):
        _cache[key] = (time.monotonic(), result)
        if len(_cache) > 200:
            _cache.pop(next(iter(_cache)))
    return result


async def _run_search(c: SearchCriteria, fetch: Fetcher) -> dict:
    pages = 2 if c.deep else 1
    first = build_queries(c, 1)

    async def one(q: SiteQuery) -> tuple[SiteQuery, list[ParsedListing], int, str | None]:
        if not q.scraped:
            return q, [], 0, None
        found: list[ParsedListing] = []
        read = 0
        error = None
        urls = [q.url] + ([next(x.url for x in build_queries(c, 2) if x.site == q.site)]
                          if pages > 1 and q.paginated else [])
        pages_md = await asyncio.gather(*(_fetch_with_retry(fetch, u) for u in urls),
                                        return_exceptions=True)
        for md in pages_md:
            if isinstance(md, BaseException):
                if not isinstance(md, (*FETCH_ERRORS, LookupError)):
                    raise md
                error = type(md).__name__
                continue
            parsed = parse_listings(md, q.site)
            read += len(parsed)
            found += [p for p in parsed if keep(p, c)]
        return q, found, read, (error if not read else None)

    results = await asyncio.gather(*(one(q) for q in first))
    items = dedupe([x for _, found, _, _ in results for x in found])
    items.sort(key=lambda x: x.price)
    sources = [{"site": q.site, "url": q.url, "scraped": q.scraped, "server_filters": q.server_filters,
                "read": read, "matched": len(found), "error": err}
               for q, found, read, err in results]
    return {"criteria": c.model_dump(), "items": [x.to_dict() for x in items], "sources": sources}
