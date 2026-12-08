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
    out += extra_features(t)
    return out


def extra_features(t: str) -> list[str]:
    """Pets, parking and a covered link to the station, when the text says so."""
    out = []
    if re.search(r"pet.?friendly|pets? allowed|pets? (are )?welcome|benarkan haiwan", t):
        out.append("pet friendly")
    if re.search(r"\b(\d\s*)?(car ?park|parking)( bay| lot)?s?\b(?! not| fee)", t) and not re.search(r"no parking", t):
        out.append("parking")
    if re.search(r"link ?bridge|link ?way|covered walkway|sheltered walkway|connected to (the )?(lrt|mrt|monorail|station)|"
                 r"direct (access|link) to (the )?(lrt|mrt|station)", t):
        out.append("linkway")
    return out


def parse_listings(markdown: str, source: str) -> list[ParsedListing]:
    if source == "Carousell":
        return parse_carousell(markdown)
    if source == "Settlers":
        return parse_auctions(markdown)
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


# Carousell: each card is [![title](photo)\\ title \\ RM1,234](https://www.carousell.com.my/p/...)
# followed by the description, up to "[See listing details]". The seller's avatar before it says
# how long ago the listing went up.
_C_CARD = re.compile(r"\[!\[[^\]]*\]\(https://media\.karousell\.com/[^)]+\)(?:\\+\n)+(.+?)(?:\\+\n)+"
                     r"RM\s?([\d,]+)(?:\.\d+)?\]\((https://www\.carousell\.com\.my/p/[^)?\s]+)")
_C_AGE = re.compile(r"(\d+)\s+(minute|hour|day|week|month|year)s?\s+ago", re.IGNORECASE)
_C_BEDS = re.compile(r"(?:bed\s?rooms?|rooms?|bilik)\s*[-:]\s*(\d)|(\d)\s*(?:\+\s*\d\s*)?(?:r\b|rooms?\b|bed\s?rooms?|"
                     r"bilik(?! air)|br\b)", re.IGNORECASE)
_C_BATHS = re.compile(r"(?:bath\s?rooms?|bilik air)\s*[-:]\s*(\d)|(\d)\s*(?:b\b|baths?\b|bath\s?rooms?|bilik air)",
                      re.IGNORECASE)
_C_SIZE = re.compile(r"(\d[\d,]{2,5})\s*(?:sq\.?\s?ft|sqft|sf\b|kaki persegi)", re.IGNORECASE)


def _first(m: re.Match | None) -> str:
    return next((g for g in m.groups() if g), "") if m else ""


def parse_carousell(markdown: str) -> list[ParsedListing]:
    out: list[ParsedListing] = []
    seen: set[str] = set()
    for m in _C_CARD.finditer(markdown):
        title = m.group(1).replace("\\", "").strip()
        url = m.group(3).rstrip("/") + "/"
        if url in seen:
            continue
        seen.add(url)
        age = _C_AGE.search(markdown[max(0, m.start() - 300):m.start()])
        if age and age.group(2).lower() == "year":
            continue  # bumped years-old posts are rarely still available
        end = markdown.find("[See listing details]", m.end())
        desc = markdown[m.end():end if end > 0 else m.end() + 1500]
        text = f"{title}\n{desc}"
        price = int(m.group(2).replace(",", ""))
        if not 100 <= price < 100_000_000:
            continue
        size = _C_SIZE.search(text)
        name = re.sub(r"\[(?:wtr|wts|for rent|for sale)\]|\b(?:for rent|for sale|untuk disewa|disewa)\b",
                      "", title, flags=re.IGNORECASE).strip(" -|,") or title
        out.append(ParsedListing(
            source="Carousell", name=name[:140], title=title[:140], area=title[:140], price=price,
            bedrooms=_first(_C_BEDS.search(text)), bathrooms=_first(_C_BATHS.search(text)),
            size_sqft=_size(size.group(0)) if size else None,
            listed=age.group(0) if age else "", url=url, features=_features("Carousell", text)))
    return out


# settlers.com.my auction cards: "## [address](https://settlers.com.my/property/...)", the reserve
# price and the site's estimate, size, tenure and "Auction Date: 7 Dec 2026".
_A_CARD = re.compile(r"^## \[([^\]]+)\]\((https://settlers\.com\.my/property/[^)]+)\)", re.MULTILINE)
_A_PRICES = re.compile(r"^- RM([\d,]+)\s*\n(?:- RM([\d,]+))?", re.MULTILINE)
_A_DATE = re.compile(r"Auction Date:\s*(\d{1,2} \w{3} \d{4})")
_A_BELOW = re.compile(r"(\d+)% BELOW ESTIMATE")
_A_TENURE = re.compile(r"^- (Freehold|Leasehold)", re.MULTILINE)
_BUILDING_WORDS = re.compile(r"condo|residen|suite|apartment|court|tower|park|villa|heights|vista|"
                             r"pangsapuri|kondominium|mansion|square|city", re.IGNORECASE)


def parse_auctions(markdown: str, today=None) -> list[ParsedListing]:
    from datetime import UTC, datetime, timedelta

    today = today or (datetime.now(UTC) + timedelta(hours=8)).date()
    cards = list(_A_CARD.finditer(markdown))
    out = []
    for i, m in enumerate(cards):
        block = markdown[m.end():cards[i + 1].start() if i + 1 < len(cards) else len(markdown)]
        prices, date = _A_PRICES.search(block), _A_DATE.search(block)
        if not prices or not date:
            continue
        try:
            when = datetime.strptime(date.group(1), "%d %b %Y").replace(tzinfo=UTC).date()
        except ValueError:
            continue
        if when < today:
            continue  # past auction
        address = m.group(1).strip()
        parts = [p.strip() for p in address.split(",")]
        name = next((p for p in parts[1:] if _BUILDING_WORDS.search(p)), parts[1] if len(parts) > 1 else address)
        features = ["bank auction", f"auction {when.isoformat()}"]
        if prices.group(2):
            features.append(f"estimate RM{prices.group(2)}")
        below = _A_BELOW.search(block)
        if below:
            features.append(f"{below.group(1)}% below estimate")
        tenure = _A_TENURE.search(block)
        if tenure:
            features.append(tenure.group(1).lower())
        out.append(ParsedListing(
            source="Settlers", name=name[:140], title=f"Bank auction: {address}"[:140], area=address[:300],
            price=int(prices.group(1).replace(",", "")), bedrooms="", bathrooms="",
            size_sqft=_size(block.replace("**", "")), listed=f"auction {when.isoformat()}", url=m.group(2), features=features))
    return out


_ROOM = re.compile(
    r"\broom[\s-]*(?:rental|for[\s-]*rent|to[\s-]*let)|\brooms?[\s-]*for[\s-]*rent|\broom-rentals?|\brooms-for-rent|"
    r"\b(?:single|master|middle|medium|small|big|queen|twin|share[d]?|sharing)[\s-]+(?:bed)?room\b|"
    r"\bco-?living\b|\bsewa[\s-]+bilik\b|\bbilik[\s-]+(?:sewa|untuk[\s-]+disewa)\b|单间|合租|房间出租",
    re.IGNORECASE)


def is_room_listing(title: str | None, url: str | None, source: str | None = None) -> bool:
    """A room in a shared home, not a whole unit (iBilik is rooms only)."""
    if (source or "").lower() == "ibilik":
        return True
    return bool(_ROOM.search(f"{title or ''} {url or ''}"))


_COMMERCIAL = re.compile(
    r"\boffice\b|\bshop[\s-]*(?:lot|house|office)\b|\bretail\b|\bwarehouse\b|\bfactory\b|\bco-?working\b|"
    r"\bcommercial\b|\bvirtual office\b|\bpejabat\b|\bkedai\b|\bkilang\b|\bgudang\b|写字楼|办公室|店铺|商铺|仓库|厂房",
    re.IGNORECASE)


def is_commercial_listing(title: str | None, url: str | None) -> bool:
    """Offices, shops and warehouses are not homes. (“SOHO” and “serviced residence” stay.)"""
    return bool(_COMMERCIAL.search(f"{title or ''} {url or ''}"))


def clean_title(text: str | None) -> str:
    """Drop markdown left over in titles: #, **, leading bullets."""
    return re.sub(r"\s{2,}", " ", re.sub(r"[#*_`]+|^\s*[-•]\s*", " ", text or "")).strip()
