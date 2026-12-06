"""Rail stations and walking distance for Klang Valley stays."""
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

STATIONS_FILE = Path(__file__).parent / "data" / "rail_stations.txt"
WALK_FACTOR = 1.3      # streets are longer than a straight line
WALK_M_PER_MIN = 80


@dataclass(frozen=True)
class Station:
    line: str
    name: str
    lat: float
    lon: float


@lru_cache
def stations() -> tuple[Station, ...]:
    """Rail stops: Rapid KL LRT, MRT, Monorail, the LRT3 Shah Alam Line (opened 29 June 2026) and
    BRT Sunway from the Rapid KL GTFS feed, and every KTM Komuter and ETS stop from the KTMB feed."""
    out = []
    for row in STATIONS_FILE.read_text(encoding="utf-8").splitlines():
        if not row.strip():
            continue
        label, lat, lon = row.split("|")
        line, name = label.split(" ", 1)
        out.append(Station(line, name, float(lat), float(lon)))
    return tuple(out)


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def nearest_station(lat: float, lon: float) -> tuple[Station, float]:
    best = min(stations(), key=lambda s: distance_m(lat, lon, s.lat, s.lon))
    return best, distance_m(lat, lon, best.lat, best.lon)


def walk_minutes(meters: float) -> int:
    return max(1, round(meters * WALK_FACTOR / WALK_M_PER_MIN))
