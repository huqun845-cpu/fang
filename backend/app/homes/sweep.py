"""Background sweeps of the rent and buy portals into the database.

A full sweep cuts each city and deal into price bands so every slice stays under the sites'
result caps, then reads every page until a page comes back empty. A fresh sweep reads only
the first page of each site, often, so new listings land within the hour. Every listing's
price changes are kept, so the database knows how long a unit has been listed and how often
its price was cut.
"""
import asyncio
import logging
import re
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit, urlunsplit

import httpx
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.collector.parser import (
    ParsedListing,
    clean_title,
    is_commercial_listing,
    is_room_listing,
    parse_listings,
)
from app.collector.service import (
    FETCH_ERRORS,
    Extractor,
    Fetcher,
    from_extracted,
    keep,
)
from app.collector.sites import CITIES, SearchCriteria, SiteQuery, build_queries
from app.homes.models import HomeAlert, HomeListing, HomePrice, HomeSweep

log = logging.getLogger(__name__)
Sender = Callable[[str], Awaitable[str]]
SessionFactory = Callable[[], Session]

PRICE_BANDS = {
    "rent": [(0, 1500), (1500, 2500), (2500, 4000), (4000, 0)],
    "buy": [(0, 400_000), (400_000, 700_000), (700_000, 1_200_000), (1_200_000, 0)],
}
GONE_AFTER = timedelta(days=3)
MAX_KEY = 600
MAX_STATION_M = 3000  # beyond this (a 45-minute walk) a listing has no rail station worth naming  # HomeListing.key length
_sweep_lock = asyncio.Lock()  # a manual sweep and a scheduled one must not write the same rows at once


def utc(dt: datetime | None) -> datetime | None:
    """SQLite gives back naive datetimes; they were written in UTC."""
    return dt.replace(tzinfo=UTC) if dt and dt.tzinfo is None else dt


def canonical(url: str) -> str:
    p = urlsplit(url.strip())
    return urlunsplit((p.scheme or "https", p.netloc.lower(), p.path.rstrip("/"), "", ""))


def first_int(value: str) -> int | None:
    m = re.match(r"\d+", value or "")
    return int(m.group()) if m else None


def group_key(city: str, deal: str, name: str, beds: int | None, size: float | None) -> str:
    """Same building, same bedrooms, similar size: most likely the same unit on another site."""
    base = re.sub(r"[^a-z0-9]+", "", name.lower().split(",")[0])[:60]
    if not base:
        return ""
    return f"{city}|{deal}|{base}|{beds or 0}|{round(size / 50) if size else 0}"


def chains(city: str, deal: str, kind: str, max_pages: int) -> list[tuple[str, list[str]]]:
    """Each chain is one site query and its page urls, read in order until a page is empty."""
    out: dict[str, tuple[str, list[str]]] = {}
    bands = [(0, 0)] if kind == "fresh" else PRICE_BANDS[deal]
    for lo, hi in bands:
        c = SearchCriteria(city=city, deal=deal, min_price=lo, max_price=hi)
        first: list[SiteQuery] = [q for q in build_queries(c, 1) if q.scraped]
        for q in first:
            pages = [q.url]
            if q.paginated and kind == "full":
                for n in range(2, max_pages + 1):
                    nxt = next((x.url for x in build_queries(c, n) if x.site == q.site), None)
                    if nxt:
                        pages.append(nxt)
            out.setdefault(q.url, (q.site, pages))  # unfiltered sites give the same url per band
    return list(out.values())


MIN_PAGE_CHARS = 3000  # a page this long with no listings found means the parser broke, not an empty page


DETAILS = "详情页"  # the sources entry that counts listing pages read for details
RETRY_STATUS = {408, 425, 429, 500, 502, 503, 504}
RETRY_WAIT = 3.0  # seconds before the first retry; doubles each time
NOT_FOUND = re.compile(r"Page not found|Error code 404", re.IGNORECASE)


class OutOfCredits(RuntimeError):
    """Firecrawl answered 402: no credits left, so every further fetch would fail too."""


def describe(exc: BaseException) -> str:
    """One line on what went wrong, with the provider's own message when there is one."""
    if isinstance(exc, httpx.HTTPStatusError):
        body = exc.response.text.strip().replace("\n", " ")[:200]
        return f"HTTP {exc.response.status_code} {body}"
    return f"{type(exc).__name__}: {exc}"[:300]


def _retry_after(r: httpx.Response) -> float | None:
    try:
        return min(float(r.headers.get("retry-after", "")), 60.0)
    except ValueError:
        return None


async def fetch_patiently(fetch: Fetcher, url: str, tries: int = 3) -> str:
    """Fetch a page, waiting and retrying when the provider is busy or slow.

    Run with many requests at once, Firecrawl answers 429 or queues requests past the client's
    timeout; retrying a little later is what makes those pages come through.
    """
    for attempt in range(tries):
        wait = RETRY_WAIT * 2 ** attempt
        try:
            page = await fetch(url)
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            if code == 402:
                raise OutOfCredits(describe(exc)) from exc
            if code not in RETRY_STATUS or attempt == tries - 1:
                raise
            wait, why = _retry_after(exc.response) or wait, describe(exc)
        except (httpx.TransportError, TimeoutError) as exc:  # includes httpx timeouts
            if attempt == tries - 1:
                raise
            why = describe(exc)
        else:
            if not page or NOT_FOUND.search(page[:600]):
                raise LookupError("empty page")
            return page
        log.warning("homes: %s on %s, retry %d in %.0fs", why, url, attempt + 1, wait)
        await asyncio.sleep(wait)
    raise LookupError("fetch failed")


class Budget:
    def __init__(self, max_fetches: int):
        self.left = max_fetches
        self.used = 0
        self.stopped = ""  # why fetching stopped early, e.g. no credits left

    def take(self) -> bool:
        if self.left <= 0 or self.stopped:
            return False
        self.left -= 1
        self.used += 1
        return True


async def read_chain(site: str, pages: list[str], fetch: Fetcher, budget: Budget,
                     sem: asyncio.Semaphore, extract: Extractor | None = None,
                     ai_budget: Budget | None = None) -> tuple[str, list[ParsedListing], int, int]:
    found: list[ParsedListing] = []
    errors = ai = 0
    for url in pages:
        if not budget.take():
            break
        try:
            async with sem:
                md = await fetch_patiently(fetch, url)
        except OutOfCredits as exc:
            budget.stopped = f"Firecrawl 额度用完，已停止采集（{exc}）"
            log.warning("homes: %s", budget.stopped)
            errors += 1
            break
        except LookupError:
            if url != pages[0]:
                break  # an empty later page is just the end of the results
            log.warning("homes: %s gave an empty first page %s", site, url)
            errors += 1
            break
        except FETCH_ERRORS as exc:
            log.warning("homes: %s failed on %s: %s", site, url, describe(exc))
            errors += 1
            break
        parsed = parse_listings(md, site)
        if not parsed and extract and ai_budget and len(md) >= MIN_PAGE_CHARS and ai_budget.take():
            try:
                async with sem:
                    parsed = from_extracted(await extract(url), site, md)
                ai += 1
            except (*FETCH_ERRORS, LookupError) as exc:
                log.warning("homes: AI extraction failed on %s: %s", url, describe(exc))
        if not parsed:
            break
        found += parsed
    return site, found, errors, ai


def upsert(db: Session, items: list[tuple[ParsedListing, str, str]], now: datetime
           ) -> tuple[list[str], list[tuple[str, int, int]]]:
    """Save listings; return the keys that are new and the (key, old, new) price drops."""
    new: list[str] = []
    drops: list[tuple[str, int, int]] = []
    seen: set[str] = set()
    for item, city, deal in items:
        key = canonical(item.url)
        if key in seen or len(key) > MAX_KEY:
            continue
        seen.add(key)
        if is_commercial_listing(item.title or item.name, item.url):
            continue  # offices and shops are not homes
        item.name, item.title = clean_title(item.name), clean_title(item.title)
        beds, baths = first_int(item.bedrooms), first_int(item.bathrooms)
        room = is_room_listing(item.title or item.name, item.url, item.source)
        if room:  # “2 rooms” on a room listing is the flat's size, not what is being rented
            beds = None
            item.features = sorted({*(item.features or []), "room"})
        psf = round(item.price / item.size_sqft, 2) if item.size_sqft else None
        rec = db.get(HomeListing, key)
        if rec is None:
            rec = HomeListing(key=key, source=item.source, city=city, deal=deal, url=item.url,
                              price=item.price, first_price=item.price, lowest_price=item.price,
                              price_cuts=0, first_seen=now)
            db.add(rec)
            db.add(HomePrice(key=key, price=item.price, observed_at=now))
            new.append(key)
        elif rec.price != item.price:
            if item.price < rec.price:
                drops.append((key, rec.price, item.price))
                rec.price_cuts = (rec.price_cuts or 0) + 1
            rec.lowest_price = min(rec.lowest_price, item.price)
            rec.price = item.price
            db.add(HomePrice(key=key, price=item.price, observed_at=now))
        rec.name, rec.title, rec.area = item.name[:300], item.title[:300], item.area[:300]
        rec.bedrooms, rec.bathrooms = beds, baths
        rec.size_sqft, rec.psf, rec.features = item.size_sqft, psf, item.features
        rec.group_key = group_key(city, deal, item.name, beds, item.size_sqft)
        rec.last_seen, rec.active = now, True
    db.flush()
    return new, drops


def health_alerts(db: Session, sweep: HomeSweep) -> list[HomeAlert]:
    """A site that gave listings last time and none now has most likely changed its pages."""
    prev = db.scalars(select(HomeSweep).where(HomeSweep.kind == sweep.kind, HomeSweep.id != sweep.id,
                                              HomeSweep.finished_at.is_not(None))
                      .order_by(HomeSweep.id.desc()).limit(1)).first()
    out = []
    details = (sweep.sources or {}).get(DETAILS)
    if details and details.get("read", 0) == 0 and details.get("errors", 0) > 0:
        out.append(HomeAlert(sweep_id=sweep.id, kind="health", key=DETAILS,
                             note=f"详情页 {details['errors']} 页全部读取失败，坐标、照片和电话没有补上，请看服务器日志"))
    if not prev:
        return out
    for site, before in (prev.sources or {}).items():
        if site == DETAILS:
            continue
        now = (sweep.sources or {}).get(site, {})
        if before.get("read", 0) > 0 and now.get("read", 0) == 0:
            out.append(HomeAlert(sweep_id=sweep.id, kind="health", key=site,
                                 note=f"{site} 上次采到 {before['read']} 条，这次 0 条"))
        elif now.get("ai", 0) > 0 and not before.get("ai", 0):
            out.append(HomeAlert(sweep_id=sweep.id, kind="health", key=site,
                                 note=f"{site} 页面改版，解析规则读不出房源，已自动改用 AI 提取（每页约 5 credits）"))
    return out


async def run_sweep(session_factory: SessionFactory, fetch: Fetcher, *, kind: str = "full",
                    cities: list[str], deals: list[str], max_pages: int = 3,
                    max_fetches: int = 300, concurrency: int = 5,
                    send: Sender | None = None, fetch_html: Fetcher | None = None,
                    max_details: int = 0, extract: Extractor | None = None,
                    max_ai_pages: int = 0) -> dict:
    async with _sweep_lock:
        row: dict = {}
        return await _guarded(session_factory, row, _run_sweep(session_factory, fetch, row=row, kind=kind, cities=cities, deals=deals,
                                max_pages=max_pages, max_fetches=max_fetches, concurrency=concurrency,
                                send=send, fetch_html=fetch_html, max_details=max_details,
                                extract=extract, max_ai_pages=max_ai_pages))


async def _guarded(session_factory: SessionFactory, row: dict, run: Awaitable[dict]) -> dict:
    """Run a sweep; if it crashes, log why and mark its row finished with the error."""
    try:
        return await run
    except Exception as exc:
        log.exception("homes sweep failed")
        with session_factory() as db:
            sweep = db.get(HomeSweep, row["id"]) if "id" in row else None
            if sweep and sweep.finished_at is None:
                sweep.finished_at, sweep.error = datetime.now(UTC), f"采集出错：{describe(exc)}"
                db.commit()
        raise


async def _run_sweep(session_factory: SessionFactory, fetch: Fetcher, *, row: dict, kind: str,
                     cities: list[str], deals: list[str], max_pages: int, max_fetches: int,
                     concurrency: int, send: Sender | None, fetch_html: Fetcher | None,
                     max_details: int, extract: Extractor | None, max_ai_pages: int) -> dict:
    from app.homes.alerts import evaluate_watches, send_alerts

    with session_factory() as db:
        sweep = HomeSweep(kind=kind, started_at=datetime.now(UTC), sources={})
        db.add(sweep)
        db.commit()
        sweep_id = row["id"] = sweep.id

    budget, sem = Budget(max_fetches), asyncio.Semaphore(concurrency)
    ai_budget = Budget(max_ai_pages)
    tasks, labels = [], []
    for city in cities:
        for deal in deals:
            base = SearchCriteria(city=city, deal=deal)
            for site, pages in chains(city, deal, kind, max_pages):
                tasks.append(read_chain(site, pages, fetch, budget, sem, extract, ai_budget))
                labels.append((city, deal, base))
    results = await asyncio.gather(*tasks)

    sources: dict[str, dict[str, int]] = {}
    items: list[tuple[ParsedListing, str, str]] = []
    for (city, deal, base), (site, found, errors, ai) in zip(labels, results, strict=True):
        s = sources.setdefault(site, {"read": 0, "kept": 0, "errors": 0, "ai": 0})
        s["read"] += len(found)
        s["errors"] += errors
        s["ai"] += ai
        kept = [x for x in found if keep(x, base)]
        s["kept"] += len(kept)
        items += [(x, city, deal) for x in kept]

    now = datetime.now(UTC)
    with session_factory() as db:
        new, drops = upsert(db, items, now)
        if kind == "full":
            for city in cities:
                for deal in deals:
                    db.execute(update(HomeListing).where(
                        HomeListing.city == city, HomeListing.deal == deal,
                        HomeListing.last_seen < now - GONE_AFTER).values(active=False))
        db.commit()

    details = {"tried": 0, "ok": 0, "failed": 0}
    if fetch_html and max_details > 0 and not budget.stopped:
        try:
            details = await enrich(session_factory, fetch_html, new, max_details, concurrency)
        except Exception:  # details are extra: the listings above are already saved
            log.exception("homes: detail pages failed")
    if details["tried"]:
        sources[DETAILS] = {"read": details["ok"], "kept": details["ok"],
                            "errors": details["failed"], "ai": 0}

    with session_factory() as db:
        sweep = db.get(HomeSweep, sweep_id)
        sweep.finished_at, sweep.fetches = datetime.now(UTC), budget.used + details["tried"]
        sweep.sources, sweep.read, sweep.new, sweep.changed = sources, len(items), len(new), len(drops)
        if budget.stopped or details.get("stopped"):
            sweep.error = budget.stopped or details["stopped"]
        elif budget.left <= 0:
            sweep.error = f"本次抓取上限 {max_fetches} 页已用完"
        alerts = health_alerts(db, sweep) + evaluate_watches(db, sweep_id, new, drops)
        db.add_all(alerts)
        db.commit()
        if send and alerts:
            await send_alerts(db, alerts, send)
            db.commit()
        summary = {"id": sweep_id, "kind": kind, "fetches": budget.used, "details": details["ok"],
                   "details_failed": details["failed"], "ai_pages": ai_budget.used,
                   "read": len(items), "new": len(new), "price_drops": len(drops),
                   "alerts": len(alerts), "sources": sources, "error": sweep.error}
    log.warning("homes sweep %s", summary)
    return summary


async def enrich(session_factory: SessionFactory, fetch_html: Fetcher, prefer: list[str],
                 limit: int, concurrency: int = 5, recheck: bool | None = None) -> dict:
    """Read listing pages for coordinates, photos, furnishing and phone: new listings first.

    Each page is saved as soon as it is read, so one bad page or a stop halfway keeps the rest.
    Returns how many pages were tried, saved and failed.
    """
    from app.core.config import free_fetches
    from app.homes.detail import parse_detail

    recheck = free_fetches() if recheck is None else recheck
    with session_factory() as db:
        keys = list(dict.fromkeys(prefer))[:limit]
        if len(keys) < limit:
            keys += [k for k in db.scalars(
                select(HomeListing.key).where(HomeListing.active.is_(True),
                                              HomeListing.detail_at.is_(None))
                .order_by(HomeListing.first_seen.desc()).limit(limit * 2)) if k not in keys]
        if len(keys) < limit and recheck:  # pages read before videos were collected, when reading is free
            keys += [k for k in db.scalars(
                select(HomeListing.key).where(HomeListing.active.is_(True), HomeListing.videos.is_(None))
                .order_by(HomeListing.first_seen.desc()).limit(limit * 2)) if k not in keys]
        keys = keys[:limit]
        urls = {k: u for k, u in db.execute(select(HomeListing.key, HomeListing.url)
                                            .where(HomeListing.key.in_(keys)))}
    sem = asyncio.Semaphore(concurrency)
    out: dict = {"tried": 0, "ok": 0, "failed": 0}

    def save(key: str, html: str) -> None:
        d = parse_detail(html)
        with session_factory() as db:
            rec = db.get(HomeListing, key)
            if rec is None:
                return
            if d.lat is not None:
                rec.lat, rec.lon = d.lat, d.lon
            rec.photos = d.photos or rec.photos
            rec.furnishing = d.furnishing or rec.furnishing
            rec.phone = d.phone or rec.phone
            rec.videos = d.videos or (rec.videos or [])
            if d.features:
                rec.features = list(dict.fromkeys([*(rec.features or []), *d.features]))
            if d.size_sqft and not rec.size_sqft:
                rec.size_sqft = d.size_sqft
                rec.psf = round(rec.price / d.size_sqft, 2)
            rec.detail_at = datetime.now(UTC)
            db.commit()

    async def one(key: str, url: str) -> None:
        if out.get("stopped"):
            return
        out["tried"] += 1
        try:
            async with sem:
                if out.get("stopped"):
                    out["tried"] -= 1
                    return
                html = await fetch_patiently(fetch_html, url)
            save(key, html)
            out["ok"] += 1
        except OutOfCredits as exc:
            out["stopped"] = f"Firecrawl 额度用完，详情页没读完（{exc}）"
            out["failed"] += 1
            log.warning("homes: %s", out["stopped"])
        except (*FETCH_ERRORS, LookupError) as exc:
            out["failed"] += 1
            log.warning("homes: detail page failed %s: %s", url, describe(exc))
        except Exception:
            out["failed"] += 1
            log.exception("homes: could not save detail page %s", url)

    await asyncio.gather(*(one(k, u) for k, u in urls.items()))
    out["located"] = locate_all(session_factory)
    log.warning("homes: detail pages read %d, saved %d, failed %d", out["tried"], out["ok"], out["failed"])
    return out


async def fill_details(session_factory: SessionFactory, fetch_html: Fetcher | None, limit: int,
                       concurrency: int = 3) -> dict:
    """Read listing pages that have no details yet, outside a sweep (one at a time with sweeps).

    With limit 0 nothing is fetched: listings that already have coordinates get their station.
    """
    async with _sweep_lock:
        if limit <= 0 or fetch_html is None:
            return {"tried": 0, "ok": 0, "failed": 0, "located": locate_all(session_factory)}
        return await enrich(session_factory, fetch_html, [], limit, concurrency)


def locate_all(session_factory: SessionFactory) -> int:
    """Run locate in its own session; returns how many listings now have a station distance."""
    try:
        with session_factory() as db:
            locate(db)
            db.commit()
            n = db.scalar(select(func.count()).select_from(HomeListing)
                          .where(HomeListing.station_m.is_not(None))) or 0
        log.warning("homes: %d listings have a station distance", n)
        return n
    except Exception:
        log.exception("homes: finding nearest stations failed")
        return 0


def _building(group_key: str) -> str:
    parts = group_key.split("|")
    return parts[2] if len(parts) > 2 else group_key


def locate(db: Session) -> None:
    """Borrow coordinates from another listing in the same building, then find the nearest station."""
    from app.stays.geo import nearest_station

    missing = db.scalars(select(HomeListing).where(HomeListing.lat.is_(None),
                                                   HomeListing.group_key != "")).all()
    if missing:
        known: dict[tuple[str, str], tuple[float, float]] = {}
        for city, gk, lat, lon in db.execute(select(HomeListing.city, HomeListing.group_key,
                                                    HomeListing.lat, HomeListing.lon)
                                             .where(HomeListing.lat.is_not(None),
                                                    HomeListing.group_key != "")):
            known.setdefault((city, _building(gk)), (lat, lon))
        for rec in missing:
            hit = known.get((rec.city, _building(rec.group_key)))
            if hit:
                rec.lat, rec.lon = hit
        db.flush()
    for rec in db.scalars(select(HomeListing).where(HomeListing.lat.is_not(None),
                                                    HomeListing.station_m.is_(None))):
        st, dist = nearest_station(rec.lat, rec.lon)
        rec.station_m = round(dist)  # kept even when far, so the listing is not looked up again
        if dist <= MAX_STATION_M:
            rec.station, rec.station_line = st.name, st.line
        else:  # e.g. a Penang flat is not "near" a KL station tens of km away
            rec.station = rec.station_line = None
    db.flush()


def last_start(db: Session, kind: str) -> datetime | None:
    return utc(db.scalars(select(HomeSweep.started_at).where(HomeSweep.kind == kind)
                          .order_by(HomeSweep.id.desc()).limit(1)).first())


def due_kinds(db: Session, full_hours: float, fresh_minutes: float, now: datetime | None = None
              ) -> list[str]:
    now = now or datetime.now(UTC)
    out = []
    full = last_start(db, "full")
    if full_hours > 0 and (full is None or now - full >= timedelta(hours=full_hours)):
        out.append("full")
    fresh = last_start(db, "fresh")
    if not out and fresh_minutes > 0 and full is not None and (
            fresh is None or now - fresh >= timedelta(minutes=fresh_minutes)):
        out.append("fresh")  # the first sweep is always a full one
    return out


async def homes_loop(session_factory: SessionFactory, fetcher_factory: Callable[[], Fetcher | None],
                     sender_factory: Callable[[], Sender | None], cfg: Callable[[], dict],
                     html_factory: Callable[[], Fetcher | None] | None = None,
                     extractor_factory: Callable[[], Extractor | None] | None = None,
                     tick: float = 60) -> None:
    while True:
        try:
            fetch = fetcher_factory()
            c = cfg()
            if fetch:
                from app.core.config import free_fetches
                from app.core.credits import credits_ok

                with session_factory() as db:
                    kinds = due_kinds(db, c["full_hours"], c["fresh_minutes"])
                # A self-hosted Firecrawl spends no credits, so only official scraping is held back.
                if kinds and not free_fetches() and not await credits_ok():
                    kinds = []
                for kind in kinds:
                    await run_sweep(session_factory, fetch, kind=kind, cities=c["cities"],
                                    deals=c["deals"], max_pages=c["max_pages"],
                                    max_fetches=c["max_fetches"], send=sender_factory(),
                                    fetch_html=html_factory() if html_factory else None,
                                    max_details=c.get("max_details", 0),
                                    extract=extractor_factory() if extractor_factory else None,
                                    max_ai_pages=c.get("max_ai_pages", 0),
                                    concurrency=c.get("concurrency", 3))
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("homes sweep failed")
        await asyncio.sleep(tick)


def known_cities() -> list[str]:
    return list(CITIES)
