"""Collect whole-home short stays from Booking.com, Airbnb and Agoda.

Each collector covers the whole area, not one page: Booking is paged in both price
directions past its 1,000-result offset cap, Airbnb's map is split into tiles until every
tile fits in its 15 pages, and Agoda is paged up to a configurable limit.
"""
import asyncio
import math
import re
from collections.abc import Callable
from datetime import date
from urllib.parse import urlencode

from app.stays.alexandria import AlexandriaError, BudgetExceeded, Caller
from app.stays.models import Area, Price, Stay, StayQuery

Log = Callable[[str], None]
BOOKING_ROWS = 50
BOOKING_OFFSET_CAP = 1000
AIRBNB_PAGE = 18
AIRBNB_MAX_PAGES = 15
AIRBNB_MAX_DEPTH = 4
AGODA_PAGE = 45

WORD_NUM = {"studio": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
            "seven": 7, "eight": 8}
_BED_RE = re.compile(r"\b(\d|one|two|three|four|five|six|seven|eight)[\s-]*(?:bed[\s-]?rooms?|br)\b",
                     re.IGNORECASE)


def bedrooms_from_text(text: str) -> int | None:
    t = (text or "").lower()
    m = _BED_RE.search(t)
    if m:
        v = m.group(1)
        return int(v) if v.isdigit() else WORD_NUM[v]
    if "studio" in t:
        return 0
    return None


def _num(v) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def _amount(obj) -> float | None:
    return _num(obj.get("amount")) if isinstance(obj, dict) else None


def _price(check_in: date, check_out: date, total: float, url: str) -> Price:
    nights = (check_out - check_in).days
    return Price(check_out=check_out, nights=nights, total=round(total, 2),
                 per_night=round(total / nights, 2), url=url)


# ---------------------------------------------------------------- Booking.com

def booking_stay(r: dict, check_in: date, check_out: date, adults: int, wanted: int) -> Stay | None:
    lat, lon = _num(r.get("latitude")), _num(r.get("longitude"))
    total = _amount(r.get("price_including_excluded_charges")) or _amount(r.get("price"))
    if lat is None or lon is None or not total or r.get("is_sold_out"):
        return None
    units = r.get("recommended_units") or []
    unit_names = [f"{u.get('quantity', 1)} × {u.get('room_name')}" if (u.get("quantity") or 1) > 1
                  else str(u.get("room_name") or "") for u in units]
    single = len(units) == 1 and (units[0].get("quantity") or 1) == 1
    beds = bedrooms_from_text(unit_names[0]) if single else None
    source = "unit"
    if beds is None:
        beds, source = bedrooms_from_text(r.get("name", "")), "listing"
    if beds is None:
        beds, source = wanted, "filter"
    if beds < wanted and source != "filter":
        return None   # the price shown is for a smaller unit than asked for
    base = r.get("url") or f"https://www.booking.com/hotel/my/{r.get('page_name')}.html"
    url = base + "?" + urlencode({"checkin": check_in.isoformat(), "checkout": check_out.isoformat(),
                                  "group_adults": adults, "no_rooms": 1, "group_children": 0})
    score = _num(r.get("review_score"))
    tags = [d.get("name") for d in r.get("discounts") or [] if d.get("name")]
    if r.get("is_preferred"):
        tags.append("Preferred partner")
    return Stay(
        platform="booking", listing_id=f"{r.get('hotel_id')}:{beds}", name=r.get("name", ""),
        url=base, lat=lat, lon=lon, bedrooms=beds, bedrooms_source=source,
        unit=" + ".join(unit_names), address=r.get("address", ""),
        area=r.get("display_location", ""), rating=score or None,
        reviews=r.get("review_count") or None,
        photos=[r["photo_url"].replace("square600", "max1024x768")] if r.get("photo_url") else [],
        free_cancellation=r.get("free_cancellation"), no_prepayment=r.get("no_prepayment"),
        tags=tags, prices={check_out.isoformat(): _price(check_in, check_out, total, url)})


async def collect_booking(call: Caller, q: StayQuery, area: Area, check_out: date,
                          log: Log) -> list[Stay]:
    found: dict[str, Stay] = {}

    async def sweep(n: int, sort: str) -> bool:
        adults = min(30, 2 * n)
        offset = 0
        while offset < BOOKING_OFFSET_CAP:
            data = await call("booking-com", "hotels/search", {
                "dest_id": area.booking_dest_id, "dest_type": "city", "currency": "MYR",
                "checkin": q.check_in.isoformat(), "checkout": check_out.isoformat(),
                "adults": adults, "rows": BOOKING_ROWS, "offset": offset, "sort": sort,
                "filters": f"entire_place_bedroom_count={n};privacy_type=3"})
            rows = data.get("results") or []
            for r in rows:
                s = booking_stay(r, q.check_in, check_out, adults, n)
                if s:
                    found.setdefault(s.listing_id, s)
            if len(rows) < BOOKING_ROWS or data.get("next_offset") is None:
                return True
            offset += BOOKING_ROWS
        return False

    async def one(n: int) -> None:
        if not await sweep(n, "price"):
            await sweep(n, "price_from_high_to_low")
        log(f"Booking {n}BR to {check_out}: {sum(s.bedrooms == n for s in found.values())} found")

    await _gather_logged([one(n) for n in q.bedrooms], log, "Booking")
    return list(found.values())


# ---------------------------------------------------------------------- Airbnb

def _detail_number(details: list[str], words: str) -> float | None:
    for d in details:
        m = re.match(rf"\s*(\d+(?:\.\d+)?)\s*(?:{words})", d.lower())
        if m:
            return float(m.group(1))
    return None


def airbnb_stay(r: dict, check_in: date, check_out: date) -> Stay | None:
    gps = r.get("gps_coordinates") or {}
    lat, lon = _num(gps.get("latitude")), _num(gps.get("longitude"))
    total = _num(r.get("extracted_price"))
    if lat is None or lon is None or not total:
        return None
    # The provider's own bedrooms/beds fields are sometimes swapped, so read the details text.
    details = [str(d) for d in r.get("details") or []]
    beds_n = _detail_number(details, r"bilik tidur|bedrooms?")
    if beds_n is None and any("studio" in d.lower() for d in details):
        beds_n = 0
    bedrooms = int(beds_n) if beds_n is not None else bedrooms_from_text(r.get("title", ""))
    beds = _detail_number(details, r"katil|beds?\b")
    baths = _detail_number(details, r"bilik mandi|bilik air|(?:shared |private )?bath")
    rating = _num(r.get("rating"))
    link = r.get("link") or f"https://www.airbnb.com.my/rooms/{r.get('listing_id')}"
    tags = list(r.get("badges") or []) + list(r.get("highlights") or [])
    return Stay(
        platform="airbnb", listing_id=str(r.get("listing_id")), name=r.get("title") or r.get("name", ""),
        url=link.split("?")[0], lat=lat, lon=lon, bedrooms=bedrooms,
        bedrooms_source="listing" if bedrooms is not None else "unknown",
        beds=int(beds) if beds is not None else None, bathrooms=baths,
        rating=round(rating * 2, 2) if rating else None, reviews=r.get("reviews") or None,
        photos=list(r.get("images") or ([r["thumbnail"]] if r.get("thumbnail") else [])),
        tags=tags, prices={check_out.isoformat(): _price(check_in, check_out, total, link)})


def split_bounds(b: tuple[float, float, float, float]) -> list[tuple[float, float, float, float]]:
    n, e, s, w = b
    mlat, mlon = (n + s) / 2, (e + w) / 2
    return [(n, mlon, mlat, w), (n, e, mlat, mlon), (mlat, mlon, s, w), (mlat, e, s, mlon)]


async def collect_airbnb(call: Caller, q: StayQuery, area: Area, check_out: date,
                         log: Log) -> list[Stay]:
    found: dict[str, Stay] = {}
    min_beds = q.bedrooms[0]
    adults = min(16, 2 * min_beds)

    async def page(bounds, p: int) -> dict:
        return await call("airbnb", "stays/search", {
            "map_bounds": ",".join(f"{x:.5f}" for x in bounds), "site": "airbnb.com.my",
            "currency": "MYR", "check_in": q.check_in.isoformat(), "check_out": check_out.isoformat(),
            "adults": adults, "room_type": "entire_home", "bedrooms": min_beds, "page": p})

    def add(data: dict) -> None:
        for r in data.get("stays") or []:
            s = airbnb_stay(r, q.check_in, check_out)
            if s and (s.bedrooms is None or s.bedrooms >= min_beds):
                found.setdefault(s.listing_id, s)

    async def tile(bounds, depth: int) -> None:
        first = await page(bounds, 1)
        total = int(first.get("total_results") or 0)
        if total > AIRBNB_PAGE * AIRBNB_MAX_PAGES and depth < AIRBNB_MAX_DEPTH:
            await _gather_logged([tile(b, depth + 1) for b in split_bounds(bounds)], log, "Airbnb")
            return
        add(first)
        pages = min(AIRBNB_MAX_PAGES, math.ceil(total / AIRBNB_PAGE))
        for data in await _gather_logged([page(bounds, p) for p in range(2, pages + 1)], log, "Airbnb"):
            add(data)

    await _gather_logged([tile(area.airbnb_bounds, 0)], log, "Airbnb")
    log(f"Airbnb to {check_out}: {len(found)} found")
    return list(found.values())


# ----------------------------------------------------------------------- Agoda

def agoda_stay(r: dict, check_in: date, check_out: date, adults: int) -> Stay | None:
    lat, lon = _num(r.get("latitude")), _num(r.get("longitude"))
    price = r.get("price") or {}
    total = _num(price.get("total_inclusive")) or _num(price.get("total_exclusive"))
    if lat is None or lon is None or not total or r.get("is_available") is False:
        return None
    base = r.get("url") or ""
    url = base + "?" + urlencode({"checkIn": check_in.isoformat(), "los": (check_out - check_in).days,
                                  "adults": adults, "rooms": 1, "currency": "MYR"})
    cancel = r.get("cancellation_type")
    return Stay(
        platform="agoda", listing_id=str(r.get("property_id")), name=r.get("name", ""), url=base,
        lat=lat, lon=lon, bedrooms=r.get("bedrooms"),
        bedrooms_source="listing" if r.get("bedrooms") is not None else "unknown",
        beds=r.get("beds"), bathrooms=_num(r.get("bathrooms")), area=r.get("area", ""),
        rating=_num(r.get("review_score")) or None, reviews=r.get("review_count") or None,
        photos=[r["image_url"]] if r.get("image_url") else [],
        free_cancellation=cancel == "FreeCancellation" if cancel else None,
        no_prepayment=bool(r.get("pay_at_hotel") or r.get("pay_later")) or None,
        size_sqm=_num(r.get("room_size_sqm")),
        tags=[t for t in [r.get("property_type")] if t],
        prices={check_out.isoformat(): _price(check_in, check_out, total, url)})


async def collect_agoda(call: Caller, q: StayQuery, area: Area, check_out: date,
                        log: Log) -> list[Stay]:
    found: dict[str, Stay] = {}
    min_beds = q.bedrooms[0]
    adults = min(36, 2 * min_beds)
    nights = (check_out - q.check_in).days
    done = False
    p = 1
    while not done and p <= q.agoda_max_pages:
        batch = list(range(p, min(p + 5, q.agoda_max_pages + 1)))
        results = await _gather_logged([call("agoda-com", "hotels/search", {
            "city_id": area.agoda_city_id, "check_in": q.check_in.isoformat(), "nights": nights,
            "adults": adults, "rooms": 1, "currency": "MYR", "page_size": AGODA_PAGE,
            "sort": "recommended", "page": n}) for n in batch], log, "Agoda")
        for data in results:
            props = data.get("properties") or []
            if not props or data.get("next_page") is None:
                done = True
            for r in props:
                if (r.get("bedrooms") or 0) < min_beds:
                    continue
                s = agoda_stay(r, q.check_in, check_out, adults)
                if s:
                    found.setdefault(s.listing_id, s)
        if len(results) < len(batch):
            done = True
        p += len(batch)
    log(f"Agoda to {check_out}: {len(found)} found")
    return list(found.values())


COLLECTORS = {"booking": collect_booking, "airbnb": collect_airbnb, "agoda": collect_agoda}


async def _gather_logged(coros, log: Log, label: str) -> list:
    """Run coroutines together; keep the results that worked and log the rest."""
    out = []
    budget_hit = False
    for res in await asyncio.gather(*coros, return_exceptions=True):
        if isinstance(res, BudgetExceeded):
            budget_hit = True
        elif isinstance(res, AlexandriaError):
            log(f"{label}: one request failed ({res})")
        elif isinstance(res, BaseException):
            raise res
        else:
            out.append(res)
    if budget_hit:
        log(f"{label}: call budget reached, results are partial")
    return out
