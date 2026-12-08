"""Combine per-date results, add station distance, and match the same building across platforms."""
import re
from collections import defaultdict

from app.stays.geo import distance_m, nearest_station, walk_minutes
from app.stays.models import Stay

SAME_BUILDING_M = 120
STOP_WORDS = {
    "the", "by", "at", "and", "with", "near", "in", "to", "of", "for", "kl", "klcc", "kuala",
    "lumpur", "city", "centre", "center", "view", "apartment", "apartments", "suite", "suites",
    "residence", "residences", "residency", "home", "homes", "homestay", "stay", "condo",
    "bedroom", "bedrooms", "bilik", "tidur", "dengan", "pemandangan", "berjalan", "kaki", "minit",
    "luxury", "mewah", "cozy", "cosy", "modern", "family", "pool", "infinity", "walk", "mins",
    "bukit", "bintang", "pavilion", "trx", "mrt", "lrt", "monorail", "twin", "tower", "towers",
    "petronas", "studio", "unit", "premium", "deluxe", "new", "netflix", "wifi", "parking",
}


def merge_dates(batches: list[list[Stay]]) -> list[Stay]:
    """Join the same listing found for different check-out dates into one row."""
    out: dict[str, Stay] = {}
    for batch in batches:
        for s in batch:
            have = out.get(s.key)
            if have is None:
                out[s.key] = s.model_copy(deep=True)
            else:
                have.prices.update(s.prices)
                if len(s.photos) > len(have.photos):
                    have.photos = s.photos
    return list(out.values())


def add_stations(stays: list[Stay]) -> None:
    for s in stays:
        st, d = nearest_station(s.lat, s.lon)
        s.station, s.station_line = st.name, st.line
        s.station_m, s.walk_min = round(d), walk_minutes(d)


def name_tokens(name: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", (name or "").lower())
    return {w for w in words if len(w) >= 4 and w not in STOP_WORDS and not w.isdigit()}


def group_same_building(stays: list[Stay], check_out: str | None = None) -> None:
    """Link listings on different platforms that sit in the same building with the same bedroom count.

    A building often has many units, so a group means "same building, same size", the best
    comparison the platforms allow; it is not proof that two listings are the same flat.
    """
    parent = list(range(len(stays)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    tokens = [name_tokens(s.name) for s in stays]
    cells: dict[tuple[int, int], list[int]] = defaultdict(list)
    for i, s in enumerate(stays):
        cells[(round(s.lat * 1000), round(s.lon * 1000))].append(i)
    for i, s in enumerate(stays):
        if s.bedrooms is None:
            continue
        ci, cj = round(s.lat * 1000), round(s.lon * 1000)
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                for j in cells.get((ci + di, cj + dj), []):
                    o = stays[j]
                    if j <= i or o.platform == s.platform or o.bedrooms != s.bedrooms:
                        continue
                    if distance_m(s.lat, s.lon, o.lat, o.lon) > SAME_BUILDING_M:
                        continue
                    if tokens[i] & tokens[j]:
                        parent[find(i)] = find(j)

    groups: dict[int, list[int]] = defaultdict(list)
    for i in range(len(stays)):
        groups[find(i)].append(i)
    n = 0
    for members in groups.values():
        items = [stays[i] for i in members]
        platforms = sorted({s.platform for s in items})
        if len(platforms) < 2:
            for s in items:
                s.group, s.cheapest_in_group, s.group_platforms = "", True, [s.platform]
            continue
        n += 1
        best = min(items, key=lambda s: _night(s, check_out))
        for s in items:
            s.group, s.group_platforms = f"g{n}", platforms
            s.cheapest_in_group = s is best


def _night(s: Stay, check_out: str | None) -> float:
    if check_out and check_out in s.prices:
        return s.prices[check_out].per_night
    return min((p.per_night for p in s.prices.values()), default=1e12)


def filter_stays(stays: list[Stay], *, bedrooms: list[int] | None = None,
                 max_station_m: int | None = None, max_per_night: float | None = None,
                 min_rating: float | None = None, platforms: list[str] | None = None,
                 check_out: str | None = None, cheapest_only: bool = False,
                 free_cancellation: bool = False, no_prepayment: bool = False,
                 max_total: float | None = None, near: tuple[float, float, float] | None = None,
                 sort: str = "price") -> list[Stay]:
    out = []
    for s in stays:
        if bedrooms and (s.bedrooms is None or min(s.bedrooms, 4) not in bedrooms):  # 4 means 4+
            continue
        if max_station_m is not None and (s.station_m is None or s.station_m > max_station_m):
            continue
        if check_out and check_out not in s.prices:
            continue
        if max_per_night is not None and _night(s, check_out) > max_per_night:
            continue
        if min_rating is not None and (s.rating or 0) < min_rating:
            continue
        if platforms and s.platform not in platforms:
            continue
        if cheapest_only and not s.cheapest_in_group:
            continue
        if free_cancellation and not s.free_cancellation:
            continue
        if no_prepayment and not s.no_prepayment:
            continue
        if max_total is not None:
            p = s.prices.get(check_out) if check_out else min(s.prices.values(), key=lambda x: x.total, default=None)
            if p is None or p.total > max_total:
                continue
        if near is not None and distance_m(near[0], near[1], s.lat, s.lon) > near[2]:
            continue
        out.append(s)
    keys = {
        "price": lambda s: _night(s, check_out),
        "price_desc": lambda s: -_night(s, check_out),
        "distance": lambda s: (s.station_m or 1e9, _night(s, check_out)),
        "rating": lambda s: (-(s.rating or 0), _night(s, check_out)),
        "best": lambda s: best_score(s, check_out),
        "value": lambda s: _night(s, check_out) / max(0.5, (s.rating or 7) / 10) ** 2
        * (1 + (s.station_m or 800) / 2000),
    }
    return sorted(out, key=keys.get(sort, keys["price"]))


def best_score(s: Stay, check_out: str | None = None) -> float:
    """Lower is better: price per night, weighed by walk to the station and by guests' ratings.

    Few or poor reviews (under 5 reviews, or under 7/10) push a stay down, so a cheap unknown
    does not beat a well-rated one nearby.
    """
    night = _night(s, check_out)
    walk = 1 + min(s.station_m if s.station_m is not None else 3000, 3000) / 1500
    rating = s.rating if s.rating is not None else 7.5
    quality = (10 / max(rating, 5)) ** 1.5
    weak = (s.rating is not None and s.rating < 7) or (s.reviews is not None and s.reviews < 5) \
        or (s.rating is None and not s.reviews)
    return night * walk * quality * (1.35 if weak else 1.0)
