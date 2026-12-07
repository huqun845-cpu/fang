"""Answer a one-sentence Chinese question from our own database, in well under a second.

The question is read with rules (city, rent/buy/short stay, bedrooms, budget, area, near rail,
furnishing, sort), never with a slow model call, and answered from listings the background
sweeps already saved.
"""
import re
import statistics
from bisect import bisect_right
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, timedelta, timezone

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.collector.sites import CITIES
from app.homes.models import HomeListing
from app.stays.geo import walk_minutes

CITY_WORDS = [
    ("cyb", r"赛城|cyberjaya|布城|putrajaya"),
    ("sel", (r"雪兰莪|雪州|selangor|八打灵|\bpj\b|petaling|梳邦|subang|莎阿南|shah alam|双威|sunway|"
             r"蒲种|puchong|巴生|klang|加影|kajang|沙登|seri kembangan|万挠|rawang")),
    ("pen", r"槟城|penang|乔治市|george ?town"),
    ("jb", r"新山|\bjb\b|johor"),
    ("srb", r"芙蓉|seremban"),
    ("mlk", r"马六甲|甲州|melaka|malacca"),
    ("kk", r"亚庇|\bkk\b|kota kinabalu|沙巴|sabah"),
    ("kch", r"古晋|kuching|砂拉越|sarawak"),
    ("kl", r"吉隆坡|隆市|\bkl\b|kuala lumpur"),
]
AREA_WORDS = {
    "武吉免登": "bukit bintang", "孟沙": "bangsar", "满家乐": "mont kiara", "蒙卡拉": "mont kiara",
    "白沙罗": "damansara", "双子塔": "klcc", "秋杰": "chow kit", "甲洞": "kepong", "蕉赖": "cheras",
    "旧巴生路": "old klang road", "大城堡": "sri petaling", "武吉加里尔": "bukit jalil", "安邦": "ampang",
    "敦拉萨": "tun razak", "半山芭": "pudu", "飞机场": "sungai besi", "冼都": "sentul", "斯里哈达": "sri hartamas",
    "茨厂街": "petaling street", "十五碑": "setapak", "文良港": "setapak", "增江": "jinjang",
    "梳邦再也": "subang jaya", "双威": "sunway", "八打灵": "petaling jaya", "蒲种": "puchong",
    "沙登": "seri kembangan", "加影": "kajang", "布特拉再也": "putrajaya", "莎阿南": "shah alam",
}
CN_NUM = {"一": 1, "单": 1, "两": 2, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6}
UNIT = {"万": 10_000, "w": 10_000, "k": 1_000, "千": 1_000, "百万": 1_000_000, "m": 1_000_000,
        "mil": 1_000_000}
CITY_ZH = {"kl": "吉隆坡", "sel": "雪兰莪", "cyb": "赛城", "pen": "槟城", "jb": "新山", "srb": "芙蓉",
           "mlk": "马六甲", "kk": "亚庇", "kch": "古晋"}
NEAR_RAIL_M = 1000
MYT = timezone(timedelta(hours=8))  # Malaysia
WANT_LABEL = {"pet": "能养宠物", "parking": "有车位", "nodeposit": "免押金", "linkway": "有盖连廊到地铁"}
WANT_FEATURE = {"pet": "pet friendly", "parking": "parking", "nodeposit": "zero deposit", "linkway": "linkway"}
WANT_WORDS = {
    "pet": r"养狗|养猫|宠物|带狗|带猫|pet",
    "parking": r"车位|停车|parking|carpark",
    "nodeposit": r"免押|零押|不要押金|免银行押金|zero deposit|no deposit",
    "linkway": r"连廊|有盖走廊|天桥|linkway|link bridge|直通地铁|直达地铁",
}
_NUM = r"(\d+(?:\.\d+)?)\s*(百万|万|千|mil|w|k|m)?"


@dataclass
class Parsed:
    deal: str = "rent"            # rent | buy | stay
    city: str = "kl"
    city_given: bool = False
    bedrooms: int | None = None
    min_price: int | None = None
    max_price: int | None = None
    keywords: list[str] = field(default_factory=list)
    near_rail: bool = False
    furnished: bool = False
    property_type: str = "any"    # any | condo | landed | room
    sort: str = "price"           # price | deal | newest | cuts
    auction: bool = False         # bank auction (lelong) only
    max_station_m: int | None = None  # measured walk to a station, from the viewing page
    with_photos: bool = False
    with_videos: bool = False
    wants: list[str] = field(default_factory=list)  # soft wishes, scored not filtered: pet, parking, nodeposit, linkway
    walk_max: int | None = None   # "步行10分钟以内"
    lease_months: int | None = None
    check_in: str | None = None   # short stays: ISO dates from "12月20号到23号", "明天住2晚"…
    check_out: str | None = None

    def describe(self) -> str:
        bits = [CITY_ZH.get(self.city) or (CITIES[self.city].name if self.city in CITIES else self.city),
                {"rent": "长租", "buy": "买房", "stay": "日租"}[self.deal]]
        if self.bedrooms:
            bits.append(f"{self.bedrooms}房")
        unit = "/晚" if self.deal == "stay" else ("" if self.deal == "buy" else "/月")
        if self.min_price and self.max_price:
            bits.append(f"RM{self.min_price:,}–{self.max_price:,}{unit}")
        elif self.max_price:
            bits.append(f"RM{self.max_price:,}{unit}以内")
        elif self.min_price:
            bits.append(f"RM{self.min_price:,}{unit}以上")
        if self.keywords:
            bits.append("、".join(self.keywords))
        if self.near_rail:
            bits.append("近地铁")
        if self.furnished:
            bits.append("带家具")
        if self.auction:
            bits.append("银行拍卖")
        if self.property_type != "any":
            bits.append({"condo": "公寓", "landed": "有地", "room": "单间"}[self.property_type])
        if self.walk_max:
            bits.append(f"步行{self.walk_max}分钟内")
        bits += [WANT_LABEL[w] for w in self.wants]
        if self.lease_months:
            bits.append(f"租{self.lease_months}个月")
        if self.check_in and self.check_out:
            bits.append(f"{_md(self.check_in)}入住–{_md(self.check_out)}退房")
        return " · ".join(bits)

    def tags(self) -> list[dict]:
        """The conditions understood, each one removable with ?drop=<key>."""
        out = []
        if self.bedrooms:
            out.append({"key": "bedrooms", "label": f"{self.bedrooms}房"})
        if self.max_price or self.min_price:
            unit = "/晚" if self.deal == "stay" else ("" if self.deal == "buy" else "/月")
            label = (f"RM{self.min_price:,}–{self.max_price:,}{unit}" if self.min_price and self.max_price else
                     f"RM{self.max_price:,}{unit}以内" if self.max_price else f"RM{self.min_price:,}{unit}以上")
            out.append({"key": "price", "label": label})
        out += [{"key": f"kw:{k}", "label": k} for k in self.keywords]
        if self.near_rail:
            out.append({"key": "near_rail", "label": "近地铁"})
        if self.walk_max:
            out.append({"key": "walk", "label": f"步行{self.walk_max}分钟内"})
        if self.furnished:
            out.append({"key": "furnished", "label": "带家具"})
        if self.property_type != "any":
            out.append({"key": "type", "label": {"condo": "公寓", "landed": "有地", "room": "单间"}[self.property_type]})
        out += [{"key": f"want:{w}", "label": WANT_LABEL[w], "soft": True} for w in self.wants]
        if self.lease_months:
            out.append({"key": "lease", "label": f"租{self.lease_months}个月", "soft": True})
        return out

    def drop(self, keys: list[str]) -> None:
        for k in keys:
            if k == "bedrooms":
                self.bedrooms = None
            elif k == "price":
                self.min_price = self.max_price = None
            elif k == "near_rail":
                self.near_rail = False
            elif k == "walk":
                self.walk_max = None
            elif k == "furnished":
                self.furnished = False
            elif k == "type":
                self.property_type = "any"
            elif k == "lease":
                self.lease_months = None
            elif k.startswith("kw:"):
                self.keywords = [x for x in self.keywords if x != k[3:]]
            elif k.startswith("want:"):
                self.wants = [x for x in self.wants if x != k[5:]]


def _md(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.month}月{d.day}日"


def parse_dates(t: str, today: date) -> tuple[date | None, date | None]:
    """Check-in and check-out from Chinese: 12月20号到23号, 12/20-12/23, 20号到23号, 明天住2晚, 今晚."""
    def mk(m: int | None, d: int) -> date | None:
        month = m or today.month
        try:
            out = date(today.year, month, d)
        except ValueError:
            return None
        if out < today - timedelta(days=1):  # a date already past means next year (or next month if no month given)
            try:
                out = date(today.year + 1, month, d) if m else (
                    date(today.year + (month == 12), month % 12 + 1, d))
            except ValueError:
                return None
        return out

    day = r"(?:(\d{1,2})\s*[月/.]\s*)?(\d{1,2})\s*[日号]?"
    m = re.search(day + r"\s*(?:到|至|-|~|—|–)\s*" + day + r"(?![\d万千kKmM])", t)
    if m and (m.group(1) or re.search(r"[日号]", m.group(0))):
        start = mk(int(m.group(1)) if m.group(1) else None, int(m.group(2)))
        end_month = int(m.group(3)) if m.group(3) else (start.month if start else None)
        end = mk(end_month, int(m.group(4))) if start else None
        if start and end and end <= start:
            end = mk((end_month % 12) + 1, int(m.group(4)))
        if start and end and 0 < (end - start).days <= 30:
            return start, end
    nights = re.search(r"(?:住|待)?\s*(\d{1,2}|[一两二三四五六七])\s*(?:晚|夜)", t)
    n = (int(nights.group(1)) if nights.group(1).isdigit() else CN_NUM.get(nights.group(1), 0)) if nights else 0
    start = None
    if "今晚" in t or "今天" in t:
        start = today
    elif "后天" in t:
        start = today + timedelta(days=2)
    elif "明天" in t or "明晚" in t:
        start = today + timedelta(days=1)
    else:
        one = re.search(r"(?:(\d{1,2})\s*月\s*)?(\d{1,2})\s*[日号]\s*(?:入住|开始|住|起)", t)
        if one:
            start = mk(int(one.group(1)) if one.group(1) else None, int(one.group(2)))
    if start:
        return start, start + timedelta(days=n or 1)
    return None, None


def _amount(num: str, unit: str | None) -> int:
    return round(float(num) * UNIT.get((unit or "").lower(), 1))


def parse(q: str, today: date | None = None) -> Parsed:
    t = q.strip().lower()
    p = Parsed()
    today = today or datetime.now(MYT).date()
    if re.search(r"日租|短租|每晚|一晚|晚上?\d|民宿|airbnb|酒店|住几晚|入住|退房|\d+晚", t):
        p.deal = "stay"
    elif re.search(r"买|购|出售|售价|for sale|\bbuy\b|首付|贷款|拍卖|法拍|银拍|lelong|auction", t):
        p.deal = "buy"
    p.auction = p.deal == "buy" and bool(re.search(r"拍卖|法拍|银拍|lelong|auction", t))
    for key, pat in CITY_WORDS:
        if re.search(pat, t):
            p.city, p.city_given = key, True
            break
    for zh, en in AREA_WORDS.items():
        if zh in t and en not in p.keywords:
            p.keywords.append(en)
    for short in re.findall(r"(?<![a-z])(klcc|ttdi|trx|pwtc|kl sentral)(?![a-z])", t):
        if short not in p.keywords:
            p.keywords.append(short)
    for word in re.findall(r"[a-z][a-z ]{3,30}[a-z]", t):
        w = word.strip()
        if not re.search(r"airbnb|for sale|buy|kuala lumpur|selangor|penang|johor|lrt|mrt|condo|"
                         r"bedroom|studio|sabah|sarawak|melaka|seremban|kuching|cyberjaya", w):
            p.keywords.append(w)

    m = re.search(r"(\d|[一两二三四五六单])\s*(?:房|室|卧|间房|bedroom|br\b|r\b)", t)
    if m:
        p.bedrooms = int(m.group(1)) if m.group(1).isdigit() else CN_NUM[m.group(1)]
    if re.search(r"studio|开间", t):
        p.bedrooms = p.bedrooms or 1

    if re.search(r"单间|房间|room\b|合租", t) and not p.bedrooms:
        p.property_type = "room"
    elif re.search(r"有地|排屋|独立式|双层|terrace|landed|bungalow|semi-d", t):
        p.property_type = "landed"
    elif re.search(r"公寓|condo|apartment|服务式", t):
        p.property_type = "condo"
    p.near_rail = bool(re.search(r"地铁|轻轨|捷运|lrt|mrt|monorail|ktm|车站|近站", t))
    p.furnished = bool(re.search(r"家具|家私|拎包|全装|fully furnish", t))
    p.wants = [w for w, pat in WANT_WORDS.items() if re.search(pat, t)]
    if p.deal == "stay" or re.search(r"\d+\s*[日号]\s*(?:到|至|-)|今晚|明晚|住\s*\d+\s*晚", t):
        cin, cout = parse_dates(t, today)
        if cin and cout:
            p.deal, p.check_in, p.check_out = "stay", cin.isoformat(), cout.isoformat()
            t = re.sub(r"(\d{1,2}\s*[月/.]\s*)?\d{1,2}\s*[日号]?\s*(到|至|-|~|—|–)\s*(\d{1,2}\s*[月/.]\s*)?\d{1,2}\s*[日号]", " ", t)
    m = re.search(r"步行\s*(\d{1,2})\s*分钟", t)
    if m:
        p.walk_max, p.near_rail = int(m.group(1)), True
    m = re.search(r"租\s*(\d{1,2})\s*个?月|(\d{1,2})\s*个月", t)
    if m:
        p.lease_months = int(m.group(1) or m.group(2))
    elif re.search(r"半年", t):
        p.lease_months = 6
    elif re.search(r"一年|1年|12个月", t):
        p.lease_months = 12
    if re.search(r"捡漏|划算|性价比|便宜.*好|低于", t):
        p.sort = "deal"
    elif re.search(r"最新|新上|刚上|新房源", t):
        p.sort = "newest"
    elif re.search(r"降价|减价", t):
        p.sort = "cuts"

    money = re.sub(r"(\d)\s*房", r"\1R", t)  # keep bedroom counts out of the price
    rng = re.search(_NUM + r"\s*(?:到|至|-|~|—|–)\s*" + _NUM, money)
    if rng:
        u = rng.group(4) or rng.group(2)
        p.min_price, p.max_price = _amount(rng.group(1), rng.group(2) or u), _amount(rng.group(3), u)
    else:
        mx = re.search(_NUM + r"\s*(?:块|元|rm|令吉)?\s*(?:以内|以下|之内|内|封顶|最多|左右|上下)", money) \
            or re.search(r"(?:预算|不超过|最多|低于|每晚|一晚|月租|rm)\s*" + _NUM, money)
        mn = re.search(_NUM + r"\s*(?:块|元|rm|令吉)?\s*以上", money)
        if mx:
            v = _amount(mx.group(1), mx.group(2))
            if re.search(r"左右|上下", mx.group(0)):
                p.min_price, p.max_price = round(v * 0.85), round(v * 1.15)
            else:
                p.max_price = v
        if mn:
            p.min_price = _amount(mn.group(1), mn.group(2))
        bare = None if (mx or mn) else re.search(r"(\d+(?:\.\d+)?)\s*(百万|万|mil|m|k)(?![a-z])", money)
        if bare:  # "1.2m" or "80万" alone is a budget ceiling
            p.max_price = _amount(bare.group(1), bare.group(2))
    # a bare "80万" for rent is a purchase budget
    if p.deal == "rent" and p.max_price and p.max_price >= 100_000:
        p.deal = "buy"
    return p


def _median_psf(db: Session, rows: list[HomeListing]) -> dict[str, float]:
    """Median price per sqft of each building, from every active listing we hold for it."""
    names = {r.group_key.split("|")[2] for r in rows if r.group_key and r.psf}
    if not names:
        return {}
    sample = db.scalars(select(HomeListing).where(
        HomeListing.active.is_(True), HomeListing.psf.is_not(None),
        HomeListing.deal == rows[0].deal, HomeListing.city == rows[0].city)).all()
    by: dict[str, list[float]] = {}
    for r in sample:
        if r.group_key:
            by.setdefault(r.group_key.split("|")[2], []).append(r.psf)
    return {k: statistics.median(v) for k, v in by.items() if k in names and len(v) >= 3}


def listing_dict(r: HomeListing, median: float | None, others: int) -> dict:
    first = r.first_seen if r.first_seen.tzinfo else r.first_seen.replace(tzinfo=UTC)
    below = round((1 - r.psf / median) * 100) if median and r.psf else None
    feats = r.features or []
    auction = next((f.split(" ", 1)[1] for f in feats if f.startswith("auction ")), None)
    estimate = next((f.split(" ", 1)[1] for f in feats if f.startswith("estimate ")), None)
    from app.collector.parser import clean_title
    size = _plausible_size(r)
    return {"source": r.source, "name": clean_title(r.name), "title": clean_title(r.title), "area": r.area, "url": r.url,
            "price": r.price, "first_price": r.first_price, "price_cuts": r.price_cuts,
            "bedrooms": r.bedrooms, "bathrooms": r.bathrooms, "size_sqft": size, "psf": r.psf if size else None,
            "features": r.features, "days_listed": (datetime.now(UTC) - first).days,
            "below_building_pct": below, "other_sites": others,
            "auction_date": auction, "auction_estimate": estimate,
            "photo": (r.photos or [None])[0], "photos": r.photos or [], "furnishing": r.furnishing,
            "lat": r.lat, "lon": r.lon, "station": r.station, "station_line": r.station_line,
            "station_m": r.station_m, "walk_min": walk_minutes(r.station_m) if r.station else None,
            "phone": r.phone, "key": r.key, "videos": r.videos or []}


def _is_room(r: HomeListing) -> bool:
    from app.collector.parser import is_room_listing
    return "room" in (r.features or []) or is_room_listing(r.title or r.name, r.url, r.source)


def _is_commercial(r: HomeListing) -> bool:
    from app.collector.parser import is_commercial_listing
    return is_commercial_listing(r.title or r.name, r.url)


def _plausible_size(r: HomeListing) -> float | None:
    """A size that makes the rent absurdly cheap per square foot is a parsing slip or a room."""
    if not r.size_sqft:
        return None
    psf = r.price / r.size_sqft
    if (r.deal == "rent" and psf < 0.5) or (r.deal == "buy" and psf < 50) or r.size_sqft > 20000:
        return None
    return r.size_sqft


def search_homes(db: Session, p: Parsed, limit: int = 20) -> tuple[list[dict], int]:
    s = select(HomeListing).where(HomeListing.active.is_(True), HomeListing.city == p.city,
                                  HomeListing.deal == p.deal)
    if p.bedrooms:
        s = s.where(HomeListing.bedrooms >= p.bedrooms) if p.bedrooms >= 4 else \
            s.where(HomeListing.bedrooms == p.bedrooms)
    if p.min_price:
        s = s.where(HomeListing.price >= p.min_price)
    if p.max_price:
        s = s.where(HomeListing.price <= p.max_price)
    for k in p.keywords:
        like = f"%{k}%"
        s = s.where(or_(HomeListing.name.ilike(like), HomeListing.area.ilike(like),
                        HomeListing.title.ilike(like), HomeListing.station.ilike(like)))
    rows = db.scalars(s.order_by(HomeListing.price).limit(3000)).all()  # cheapest first if capped
    if p.near_rail:  # measured distance where we know it, the listing's own words otherwise
        rows = [r for r in rows if (r.station and r.station_m is not None and r.station_m <= NEAR_RAIL_M)
                or (r.station_m is None and "near rail" in (r.features or []))]
    if p.max_station_m:
        rows = [r for r in rows if r.station and r.station_m is not None and r.station_m <= p.max_station_m]
    if p.walk_max:
        rows = [r for r in rows if r.station and r.station_m is not None
                and walk_minutes(r.station_m) <= p.walk_max]
    if p.with_photos:
        rows = [r for r in rows if r.photos]
    if p.with_videos:
        rows = [r for r in rows if r.videos]
    if p.furnished:
        rows = [r for r in rows if r.furnishing == "fully furnished"
                or (r.furnishing is None and "fully furnished" in (r.features or []))]
    if p.auction:
        rows = [r for r in rows if "bank auction" in (r.features or [])]
    # Rooms in shared homes and whole units are different things: never mix them.
    want_room = p.property_type == "room"
    rows = [r for r in rows if _is_room(r) == want_room and not _is_commercial(r)]
    # one entry per unit across sites: the cheapest
    groups: dict[str, list[HomeListing]] = {}
    for r in rows:
        groups.setdefault(r.group_key or r.key, []).append(r)
    best = [(min(g, key=lambda x: x.price), len(g) - 1) for g in groups.values()]
    med = _median_psf(db, [b for b, _ in best]) if best else {}
    items = [listing_dict(b, med.get(b.group_key.split("|")[2]) if b.group_key else None, n)
             for b, n in best]
    prices = sorted(x["price"] for x in items)
    if len(prices) >= 5:  # where this price sits among everything that matched the question
        for x in items:
            x["cheaper_than_pct"] = round(100 * (len(prices) - bisect_right(prices, x["price"])) / len(prices))
    keys = {
        "price": lambda x: x["price"],
        "deal": lambda x: (-(x["below_building_pct"] or -100), x["price"]),
        "newest": lambda x: (x["days_listed"], x["price"]),
        "cuts": lambda x: (-x["price_cuts"], -(x["first_price"] - x["price"]), x["price"]),
        "distance": lambda x: (x["station_m"] if x["station_m"] is not None else 10**9, x["price"]),
    }
    for x in items:
        x["match"] = match(p, x)
    if p.wants and p.sort == "price":  # wishes given: the best match first, then the cheapest
        items.sort(key=lambda x: (-x["match"]["pct"], x["price"]))
    else:
        items.sort(key=keys[p.sort])
    return items[:limit], len(items)


def match(p: Parsed, x: dict) -> dict:
    """How well a listing fits the question: a percentage, what it meets and what to check first."""
    met, risks, score, total = [], [], 0.0, 0.0
    feats = set(x.get("features") or [])
    if p.max_price:
        total += 2
        score += 2
        met.append(f"在预算内（RM{x['price']:,}）")
    if p.near_rail or p.walk_max:
        total += 2
        if x.get("walk_min") is not None:
            score += 2 if x["walk_min"] <= (p.walk_max or 10) else 1
            met.append(f"步行{x['walk_min']}分钟到{x['station']}")
        else:
            risks.append("地铁距离未核实")
    for w in p.wants:
        total += 1
        if WANT_FEATURE[w] in feats:
            score += 1
            met.append(WANT_LABEL[w])
        else:
            risks.append(f"{WANT_LABEL[w]}需问房东")
    total += 1
    if x.get("photos"):
        score += 1
        met.append("有实拍图" + ("和视频" if x.get("videos") else ""))
    else:
        risks.append("实拍未验证")
    if not x.get("phone"):
        risks.append("没有公开电话")
    pct = round(100 * score / total) if total else 100
    return {"pct": pct, "met": met, "risks": risks}


def summarize(p: Parsed, items: list[dict], total: int) -> str:
    if not total:
        return (f"库里暂时没有符合「{p.describe()}」的房源。可以放宽预算或房数，"
                "或者等下一次后台采集。")
    prices = sorted(x["price"] for x in items)
    unit = "" if p.deal == "buy" else "/月"
    top = items[0]
    line = (f"「{p.describe()}」库里有 {total} 套，最低 RM{prices[0]:,}{unit}，"
            f"中位 RM{int(statistics.median(prices)):,}{unit}。")
    pick = f"首推 {top['name'] or top['title']}（{top['source']}，RM{top['price']:,}{unit}"
    if top.get("below_building_pct") and top["below_building_pct"] > 0:
        pick += f"，比同楼盘便宜 {top['below_building_pct']}%"
    if top.get("cheaper_than_pct") is not None and top["cheaper_than_pct"] >= 50:
        pick += f"，比 {top['cheaper_than_pct']}% 的同类房源便宜"
    if top.get("auction_date"):
        pick += f"，{top['auction_date']} 开拍"
        if top.get("auction_estimate"):
            pick += f"，估值 {top['auction_estimate']}"
    if top.get("price_cuts"):
        pick += f"，降过 {top['price_cuts']} 次价"
    if top.get("station") and top.get("station_m") is not None and top["station_m"] <= 2000:
        pick += f"，离 {top['station']} 站步行约 {top['walk_min']} 分钟"
    return line + pick + "）。"


def answer(db: Session, q: str, stays: list | None = None, limit: int = 20,
           drop: list[str] | None = None) -> dict:
    started = datetime.now(UTC)
    p = parse(q)
    p.drop(drop or [])
    if p.deal == "stay":
        items, total, text = stays_answer(p, stays or [], limit, db)
    else:
        items, total = search_homes(db, p, limit)
        text = summarize(p, items, total)
    took = round((datetime.now(UTC) - started).total_seconds() * 1000)
    return {"query": q, "parsed": asdict(p), "understood": p.describe(), "tags": p.tags(), "answer": text,
            "total": total, "items": items, "took_ms": took}


def stay_percentile(db: Session | None, key: str, per_night: float) -> int | None:
    """Where tonight's price sits among this listing's prices seen in the last 30 days (0 = lowest)."""
    if db is None:
        return None
    from datetime import timedelta

    from app.stays.tracking_models import StaySnapshot
    since = datetime.now(UTC) - timedelta(days=30)
    seen = db.scalars(select(StaySnapshot.per_night).where(StaySnapshot.key == key,
                                                           StaySnapshot.observed_at >= since)).all()
    if len(seen) < 3:
        return None
    return round(100 * sum(1 for v in seen if v < per_night - 0.5) / len(seen))


def stays_answer(p: Parsed, stays: list, limit: int, db: Session | None = None
                 ) -> tuple[list[dict], int, str]:
    """Short stays come from the latest finished collection run."""
    from app.stays.fees import fees_for, fees_sentence
    from app.stays.merge import filter_stays

    if not stays:
        if p.check_in:
            return [], 0, (f"还没有 {_md(p.check_in)} 入住、{_md(p.check_out)} 退房的日租价格。"
                           "点下面的“实时查价”，几分钟后就有结果。")
        return [], 0, "还没有日租采集结果。到“日租”页开一次采集，或者设一个定时采集。"
    found = filter_stays(stays, bedrooms=[min(p.bedrooms, 4)] if p.bedrooms else None,
                         max_station_m=800 if p.near_rail else None,
                         max_per_night=p.max_price or None, cheapest_only=not p.check_out,
                         check_out=p.check_out,
                         sort="value" if p.sort == "deal" else "price")
    if p.keywords:
        found = [s for s in found if any(k in f"{s.name} {s.address or ''} {s.station or ''}".lower()
                                         for k in p.keywords)] or found
    items = []
    for s in found[:limit]:
        price = (s.prices.get(p.check_out) if p.check_out else None) or (
            min(s.prices.values(), key=lambda x: x.per_night) if s.prices else None)
        items.append({"source": s.platform, "name": s.name, "url": s.url, "bedrooms": s.bedrooms,
                      "per_night": price.per_night if price else None, "rating": s.rating,
                      "station": s.station, "walk_min": s.walk_min,
                      "photo": s.photos[0] if s.photos else None,
                      "photos": s.photos[:6],
                      "nights": price.nights if price else None,
                      "total": price.total if price else None,
                      "lat": s.lat, "lon": s.lon, "area": s.area, "reviews": s.reviews,
                      "beds": s.beds, "bathrooms": s.bathrooms, "size_sqm": s.size_sqm,
                      "station_line": s.station_line, "station_m": s.station_m,
                      "free_cancellation": s.free_cancellation, "no_prepayment": s.no_prepayment,
                      "also_on": [x for x in s.group_platforms if x != s.platform],
                      "extra_fees": fees_for(s.address, s.name).as_dict(),
                      "price_pct_30d": stay_percentile(db, s.key, price.per_night) if price else None})
    if not found:
        return [], 0, f"最近一次日租采集里没有符合「{p.describe()}」的房源。"
    top = items[0]
    near = f"，离 {top['station']} 步行 {top['walk_min']} 分钟" if top.get("station") else ""
    if top.get("price_pct_30d") is not None and top["price_pct_30d"] <= 20:
        near += "，现价处于它近 30 天的最低价区间"
    top_stay = found[0]
    fees = fees_sentence(fees_for(top_stay.address, top_stay.name), top.get("nights") or 1)
    return items, len(found), (f"「{p.describe()}」最近一次采集里有 {len(found)} 套，"
                               f"最便宜 {top['name']}（{top['source']}，RM{top['per_night']:,.0f}/晚{near}）。"
                               f"另外，{fees}")
