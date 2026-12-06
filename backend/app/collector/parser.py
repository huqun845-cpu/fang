"""Turn the markdown of a property search results page into listing records.

Works on the markdown Firecrawl returns for PropertyGuru, iProperty, Mudah, EdgeProp, Speedhome
and iBilik: each listing card is a markdown link whose text holds a price in RM or MYR.
"""
import re
from dataclasses import asdict, dataclass, field

_IMG = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_CARD = re.compile(r"\[([^\[\]]{20,6000}?)\]\((https://[^)\s]+)")
_LISTING_URL = re.compile(r"listing|property/|\.htm|/rent-|/sale-|/details/|room-rentals/", re.IGNORECASE)
_PRICE_MONTHLY = re.compile(
    r"(?:RM|MYR)\s?(\d{1,3}(?:,\d{3})+|\d+)\s*(?:/\s*mo|/\s*month|per\s*month|sebulan)", re.IGNORECASE)
_PRICE_ANY = re.compile(r"(?:RM|MYR)\s?(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(k|m|mil)?(?![a-z])", re.IGNORECASE)
_BEDS = re.compile(r"(\d+(?:\+\d+)?)\s*\n?\s*Bed", re.IGNORECASE)
_BATHS = re.compile(r"(\d+)\s*\n?\s*Bath", re.IGNORECASE)
_SIZE = re.compile(r"([\d,.]+K?)\s*sq\.?\s?ft", re.IGNORECASE)
_TITLE_NOISE = re.compile(
    r"RM|MYR|^\*\*|^\d|psf|sq\.?ft|Bed|Bath|listed|ago|Contact|WhatsApp|video|parking included|"
    r"walk to|near transit|easy commute|wfh|food hub|move-in|verified|chat with|popular", re.IGNORECASE)
_PLACE = re.compile(r",\s*(Kuala Lumpur|Selangor|Penang|Pulau Pinang|Johor|Keramat|KL City)", re.IGNORECASE)


@dataclass
class ParsedListing:
    source: str
    name: str
    title: str
    area: str
    price: int
    bedrooms: str
    bathrooms: str
    size_sqft: float | None
    listed: str
    url: str
    features: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _size(text: str) -> float | None:
    m = _SIZE.search(text)
    if not m:
        return None
    raw = m.group(1).replace(",", "")
    try:
        value = float(raw[:-1]) * 1000 if raw.upper().endswith("K") else float(raw)
    except ValueError:
        return None
    return value if 80 < value < 100000 else None


def _features(source: str, text: str) -> list[str]:
    t = text.lower()
    out = []
    if re.search(r"fully\s*furnish|full\s*furnish|\bff\b|f/f", t):
        out.append("fully furnished")
    elif re.search(r"partial|semi\s*furnish", t):
        out.append("partially furnished")
    if re.search(r"\bmrt\b|\blrt\b|monorail|\bktm\b|station", t):
        out.append("near rail")
    if re.search(r"owner|tuan rumah|direct", t):
        out.append("owner listing")
    if source == "Speedhome" or re.search(r"zero.?deposit|free deposit|no deposit", t):
        out.append("zero deposit")
    return out


def parse_listings(markdown: str, source: str) -> list[ParsedListing]:
    text_all = _IMG.sub("", markdown).replace("\\\\\n", "\n").replace("\\\n", "\n")
    out: list[ParsedListing] = []
    seen: set[str] = set()
    for m in _CARD.finditer(text_all):
        text, url = m.group(1), m.group(2).split("#")[0]
        if not re.search(r"(RM|MYR)\s?[\d,]+", text, re.IGNORECASE) or not _LISTING_URL.search(url):
            continue
        if url in seen:
            continue
        pm = _PRICE_MONTHLY.search(text)
        unit = ""
        if pm:
            price = float(pm.group(1).replace(",", ""))
        else:
            pm = _PRICE_ANY.search(text)
            if not pm:
                continue
            price = float(pm.group(1).replace(",", ""))
            unit = (pm.group(2) or "").lower()
        if unit == "k":
            price *= 1_000
        elif unit in ("m", "mil"):
            price *= 1_000_000
        if not 50 <= price < 100_000_000:
            continue

        lines = [s.strip() for s in text.split("\n") if s.strip() and s.strip() != "* * *"]
        bold = next((i for i, s in enumerate(lines) if re.fullmatch(r"\*\*.+\*\*", s)), -1)
        name = lines[bold].replace("**", "") if bold >= 0 else ""
        address = ""
        if bold >= 0 and bold + 1 < len(lines) and not re.search(r"RM|^\d", lines[bold + 1]):
            address = lines[bold + 1]
        if not address:
            address = next((s.replace("**", "") for s in lines
                            if _PLACE.search(s) and "RM" not in s), "")
        if not name:
            before = text_all[max(0, m.start() - 400):m.start()]
            prev = re.search(r"\[\*\*([^*]+)\*\*\]\([^)]*\)[^\[]*$", before)
            name = prev.group(1) if prev else ""
        bed_m, bath_m = _BEDS.search(text), _BATHS.search(text)
        beds = bed_m.group(1) if bed_m else ""
        baths = bath_m.group(1) if bath_m else ""
        if not beds:
            nums = [s for s in lines if re.fullmatch(r"\d{1,2}(\+\d)?", s)]
            beds = nums[0] if nums else ""
            baths = baths or (nums[1] if len(nums) > 1 else "")
        listed = next((s.replace("**", "") for s in lines
                       if re.search(r"^listed|listed on|ago\b", s, re.IGNORECASE)), "")
        title = next((s for s in lines if not _TITLE_NOISE.search(s) and len(s) > 12), name)[:140]
        if title and title != name and (name == address or not name):
            name = title
        seen.add(url)
        out.append(ParsedListing(source=source, name=name or title, title=title, area=address,
                                 price=round(price), bedrooms=beds, bathrooms=baths,
                                 size_sqft=_size(text), listed=listed, url=url,
                                 features=_features(source, f"{title} {name}")))
    return out
