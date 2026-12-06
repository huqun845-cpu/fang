"""Read a listing's own page: coordinates, photos, furnishing and size.

PropertyGuru, iProperty and EdgeProp put schema.org JSON-LD on each listing page with
`geo.latitude/longitude`, `image`, `floorSize` and a Furnishing property (checked Dec 2026).
Mudah has photos and furnishing but no coordinates; those listings borrow the coordinates of
another listing in the same building.
"""
import json
import re
from dataclasses import dataclass, field
from html import unescape

_LD = re.compile(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", re.DOTALL | re.IGNORECASE)
_LATLON = re.compile(r'"lat(?:itude)?"\s*:\s*"?(-?\d{1,2}\.\d{3,})"?\s*,\s*"(?:lng|lon|longitude)"\s*:\s*"?(-?\d{2,3}\.\d{3,})')
_OG_IMAGE = re.compile(r'<meta[^>]+property="og:image"[^>]+content="([^"]+)"', re.IGNORECASE)
_PHOTO = re.compile(r'https://(?:my\d?-cdn\.pgimgs\.com/listing/[^"\s)]+?\.jpg|img\.edgeprop\.my/[^"\s)]+|'
                    r'cdn\.rnudah\.com/images/[^"\s)]+?\.jpg)')
_FURNISH = re.compile(r"\b(fully furnished|partially furnished|partly furnished|semi furnished|unfurnished)\b", re.IGNORECASE)
MAX_PHOTOS = 12


@dataclass
class Detail:
    lat: float | None = None
    lon: float | None = None
    photos: list[str] = field(default_factory=list)
    furnishing: str | None = None
    size_sqft: float | None = None


def _walk(node):
    if isinstance(node, dict):
        yield node
        for v in node.values():
            yield from _walk(v)
    elif isinstance(node, list):
        for v in node:
            yield from _walk(v)


def _furnishing(text: str) -> str | None:
    t = text.lower()
    if "unfurnish" in t:
        return "unfurnished"
    if "partial" in t or "partly" in t or "semi" in t:
        return "partially furnished"
    if "furnish" in t:
        return "fully furnished"
    return None


def _in_malaysia(lat: float, lon: float) -> bool:
    return 0.5 < lat < 7.5 and 99 < lon < 120


def parse_detail(html: str) -> Detail:
    d = Detail()
    photos: list[str] = []
    for block in _LD.findall(html):
        try:
            data = json.loads(block.strip())
        except ValueError:
            continue
        for node in _walk(data):
            geo = node.get("geo")
            if isinstance(geo, dict) and d.lat is None:
                try:
                    lat, lon = float(geo.get("latitude")), float(geo.get("longitude"))
                    if _in_malaysia(lat, lon):
                        d.lat, d.lon = lat, lon
                except (TypeError, ValueError):
                    pass
            if node.get("@type") in ("RealEstateListing", "Product", "Accommodation", "Apartment",
                                     "House", "SingleFamilyResidence", "Residence") or "floorSize" in node:
                img = node.get("image")
                for u in ([img] if isinstance(img, str) else img if isinstance(img, list) else []):
                    if isinstance(u, str) and u.startswith("https://"):
                        photos.append(u)
            size = node.get("floorSize")
            if isinstance(size, dict) and d.size_sqft is None:
                try:
                    v = float(size.get("value"))
                    d.size_sqft = v * 10.764 if size.get("unitCode") == "MTK" else v
                except (TypeError, ValueError):
                    pass
            if str(node.get("name", "")).lower() == "furnishing" and node.get("value") and not d.furnishing:
                d.furnishing = _furnishing(str(node["value"]))
    if d.lat is None:
        for lat, lon in _LATLON.findall(html):
            if _in_malaysia(float(lat), float(lon)):
                d.lat, d.lon = float(lat), float(lon)
                break
    og = _OG_IMAGE.search(html)
    if og:
        photos.append(unescape(og.group(1)))
    photos += _PHOTO.findall(html)
    seen: set[str] = set()
    for u in photos:
        pg = re.search(r"UPHO\.\d+", u)  # the same photo in several sizes
        key = pg.group() if pg else re.sub(r"\.V\d+\w*", "", u)
        if key not in seen and not re.search(r"/agent/|logo|icon|static-assets", u):
            seen.add(key)
            d.photos.append(u)
    d.photos = d.photos[:MAX_PHOTOS]
    if not d.furnishing:
        m = _FURNISH.search(re.sub(r"<[^>]+>", " ", html[:400_000]))
        d.furnishing = _furnishing(m.group(1)) if m else None
    if d.size_sqft is not None and not 80 < d.size_sqft < 100_000:
        d.size_sqft = None
    return d
