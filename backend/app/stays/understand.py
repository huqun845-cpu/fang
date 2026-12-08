"""One Chinese sentence → short-stay search conditions, and "帮我挑" picks with reasons.

Rules always work; with an Anthropic key (settings page) Claude reads the sentence and writes the
reasons instead. The page says which one answered.
"""
import json
import logging
import re
from datetime import date, datetime

from app.core.secrets import get_secret_store
from app.homes.ask import MYT, parse
from app.stays.geo import WALK_FACTOR, WALK_M_PER_MIN, stations
from app.stays.merge import best_score
from app.stays.models import Stay

log = logging.getLogger(__name__)
MODEL = "claude-opus-5-5"
NEAR_M = 1500   # "KLCC 附近"

# Places people name, with rough centre points (good enough for a 1.5 km radius).
PLACES: list[tuple[str, str, float, float]] = [
    (r"klcc|双子塔|双峰塔|国油", "KLCC", 3.1579, 101.7123),
    (r"bukit\s*bintang|武吉免登|星光大道", "Bukit Bintang", 3.1466, 101.7110),
    (r"pavilion|柏威年", "Pavilion", 3.1490, 101.7134),
    (r"\btrx\b|敦拉萨|交易所", "TRX", 3.1424, 101.7189),
    (r"kl\s*sentral|中央车站|中环广场|吉隆坡中央", "KL Sentral", 3.1340, 101.6862),
    (r"mid\s*valley|谷中城", "Mid Valley", 3.1180, 101.6770),
    (r"chinatown|petaling\s*street|茨厂街|唐人街|苏丹街", "Chinatown", 3.1435, 101.6976),
    (r"bangsar\s*south|孟沙南", "Bangsar South", 3.1107, 101.6656),
    (r"bangsar|孟沙", "Bangsar", 3.1300, 101.6710),
    (r"mont\s*kiara|满家乐", "Mont Kiara", 3.1676, 101.6522),
    (r"chow\s*kit|秋杰", "Chow Kit", 3.1650, 101.6990),
    (r"sunway|双威", "Sunway", 3.0731, 101.6070),
    (r"bukit\s*jalil|武吉加里尔", "Bukit Jalil", 3.0580, 101.6900),
    (r"titiwangsa|蒂蒂旺沙", "Titiwangsa", 3.1730, 101.6960),
    (r"batu\s*caves|黑风洞", "Batu Caves", 3.2379, 101.6840),
]

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["check_in", "check_out", "bedrooms", "place", "max_per_night", "max_total",
                 "near_rail", "walk_minutes", "free_cancellation", "no_prepayment", "sort"],
    "properties": {
        "check_in": {"type": ["string", "null"], "description": "YYYY-MM-DD"},
        "check_out": {"type": ["string", "null"], "description": "YYYY-MM-DD"},
        "bedrooms": {"type": "array", "items": {"type": "integer"}, "description": "房数，4 表示 4 房及以上"},
        "place": {"type": ["string", "null"], "description": "地点或地铁站英文名，如 KLCC、Bukit Bintang、Pasar Seni"},
        "max_per_night": {"type": ["number", "null"]},
        "max_total": {"type": ["number", "null"], "description": "整段住宿总价上限 RM"},
        "near_rail": {"type": "boolean"},
        "walk_minutes": {"type": ["integer", "null"], "description": "到地铁站步行分钟上限"},
        "free_cancellation": {"type": "boolean"},
        "no_prepayment": {"type": "boolean"},
        "sort": {"type": "string", "enum": ["best", "price", "distance", "rating"]},
    },
}

PROMPT = """今天是 {today}（马来西亚时间）。把这句吉隆坡日租需求读成搜索条件，没说的填 null / false / 空数组，不要猜。
年份没说就用今天之后最近的那个日期。sort：说便宜用 price，说离地铁近用 distance，说评分好用 rating，否则 best。

需求：{q}"""


def find_place(text: str) -> tuple[str, float, float] | None:
    low = text.lower()
    for pat, name, lat, lon in PLACES:
        if re.search(pat, low):
            return name, lat, lon
    for st in sorted(stations(), key=lambda s: -len(s.name)):   # longest name first: "Bukit Bintang" over "Bukit"
        if len(st.name) >= 4 and re.search(rf"(?<![a-z]){re.escape(st.name.lower())}(?![a-z])", low):
            return st.name, st.lat, st.lon
    return None


def _walk_m(minutes: int) -> int:
    return round(minutes * WALK_M_PER_MIN / WALK_FACTOR)


def rule_understand(q: str, today: date | None = None) -> dict:
    t = q.strip().lower()
    p = parse(q, today)
    out: dict = {"check_in": p.check_in, "check_out": p.check_out,
                 "bedrooms": [min(p.bedrooms, 4)] if p.bedrooms else [],
                 "place": None, "near_lat": None, "near_lon": None, "near_m": None,
                 "max_per_night": None, "max_total": None, "max_station_m": None,
                 "free_cancellation": bool(re.search(r"免费取消|可取消|能取消|可以取消|free cancel", t)),
                 "no_prepayment": bool(re.search(r"无需预付|不用预付|不预付|到店付|no prepay", t)),
                 "sort": "best"}
    if p.max_price:
        if re.search(r"总价|总共|一共|全部|总预算|total", t):
            out["max_total"] = p.max_price
        else:
            out["max_per_night"] = p.max_price
    if p.walk_max:
        out["max_station_m"] = _walk_m(p.walk_max)
    elif p.near_rail:
        out["max_station_m"] = 800
    place = find_place(q)
    if place:
        out["place"], out["near_lat"], out["near_lon"], out["near_m"] = place[0], place[1], place[2], NEAR_M
    if re.search(r"最便宜|便宜点|省钱", t):
        out["sort"] = "price"
    elif re.search(r"离地铁最近|最近的", t):
        out["sort"] = "distance"
    elif re.search(r"评分最高|评价最好|口碑", t):
        out["sort"] = "rating"
    return out


async def ai_understand(q: str, key: str, today: date) -> dict | None:
    try:
        import anthropic
        client = anthropic.AsyncAnthropic(api_key=key, timeout=30, max_retries=1)
        msg = await client.beta.messages.create(
            model=MODEL, max_tokens=1500, betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
            messages=[{"role": "user", "content": PROMPT.format(today=today.isoformat(), q=q)}])
        if msg.stop_reason == "refusal":
            return None
        data = json.loads("".join(getattr(b, "text", "") for b in msg.content if getattr(b, "type", "") == "text"))
    except Exception as exc:  # noqa: BLE001 - fall back to the rules
        log.warning("AI stay parse failed: %s", exc.__class__.__name__)
        return None
    out = {k: data.get(k) for k in ("check_in", "check_out", "max_per_night", "max_total",
                                    "free_cancellation", "no_prepayment", "sort")}
    out["bedrooms"] = sorted({min(max(int(b), 1), 4) for b in data.get("bedrooms") or []})
    out["max_station_m"] = _walk_m(data["walk_minutes"]) if data.get("walk_minutes") else (800 if data.get("near_rail") else None)
    place = find_place(data.get("place") or "") if data.get("place") else None
    out["place"] = place[0] if place else data.get("place")
    out["near_lat"], out["near_lon"], out["near_m"] = (place[1], place[2], NEAR_M) if place else (None, None, None)
    for k in ("check_in", "check_out"):
        try:
            out[k] = date.fromisoformat(out[k]).isoformat() if out[k] else None
        except ValueError:
            out[k] = None
    return out


async def understand(q: str, use_ai: bool = True) -> dict:
    today = datetime.now(MYT).date()
    key = get_secret_store().get_key("anthropic") if use_ai else ""
    if key:
        got = await ai_understand(q, key, today)
        if got is not None:
            return {**got, "mode": "ai"}
    return {**rule_understand(q, today), "mode": "rules"}


# ---- 帮我挑

def _night(s: Stay, co: str | None) -> float:
    p = s.prices.get(co) if co else None
    return (p or next(iter(s.prices.values()))).per_night


def rule_picks(stays: list[Stay], check_out: str | None, n: int = 3) -> list[dict]:
    """Top stays by the best-match order, each with the reasons that set it apart."""
    pool = sorted(stays, key=lambda s: best_score(s, check_out))[:30]
    if not pool:
        return []
    cheapest = min(_night(s, check_out) for s in pool)
    nearest = min((s.station_m for s in pool if s.station_m is not None), default=None)
    out = []
    for s in pool[:n]:
        why = []
        night = _night(s, check_out)
        why.append("这批里最便宜" if night == cheapest else f"每晚 RM{night:.0f}")
        if s.station_m is not None:
            why.append(f"{'离地铁最近，' if s.station_m == nearest else ''}走到 {s.station} 站约 {max(1, round(s.station_m * WALK_FACTOR / WALK_M_PER_MIN))} 分钟")
        if s.rating:
            why.append(f"评分 {s.rating:.1f}" + (f"（{s.reviews} 条评价）" if s.reviews else ""))
        if s.free_cancellation:
            why.append("可免费取消")
        if s.no_prepayment:
            why.append("无需预付")
        risk = []
        if s.reviews is not None and s.reviews < 5:
            risk.append("评价很少")
        if s.free_cancellation is False:
            risk.append("不能免费取消")
        out.append({"key": s.key, "reason": "，".join(why) + ("。注意：" + "、".join(risk) if risk else "。")})
    return out


async def ai_picks(stays: list[Stay], check_out: str | None, key: str, n: int = 3) -> list[dict] | None:
    pool = sorted(stays, key=lambda s: best_score(s, check_out))[:15]
    if not pool:
        return []
    lines = [f"{s.key} | {s.name} | {s.bedrooms}房 | RM{_night(s, check_out):.0f}/晚 | "
             f"{s.station or '无'} {s.station_m if s.station_m is not None else '-'}米 | 评分 {s.rating or '-'} "
             f"({s.reviews or 0}条) | 免费取消:{'是' if s.free_cancellation else '否/未知'} | "
             f"无需预付:{'是' if s.no_prepayment else '否/未知'}" for s in pool]
    schema = {"type": "object", "additionalProperties": False, "required": ["picks"], "properties": {"picks": {
        "type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["key", "reason"],
                                   "properties": {"key": {"type": "string"}, "reason": {"type": "string"}}}}}}
    prompt = (f"从下面吉隆坡日租房源里挑出最值得订的 {n} 套，综合价格、评分和评价数、到地铁站距离、能否免费取消。"
              "每套用一两句简体中文写理由，有风险（评价少、不能取消、离站远）要直说。只用给出的信息。key 原样返回。\n\n"
              + "\n".join(lines))
    try:
        import anthropic
        client = anthropic.AsyncAnthropic(api_key=key, timeout=45, max_retries=1)
        msg = await client.beta.messages.create(
            model=MODEL, max_tokens=2000, betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": schema}},
            messages=[{"role": "user", "content": prompt}])
        if msg.stop_reason == "refusal":
            return None
        data = json.loads("".join(getattr(b, "text", "") for b in msg.content if getattr(b, "type", "") == "text"))
    except Exception as exc:  # noqa: BLE001
        log.warning("AI picks failed: %s", exc.__class__.__name__)
        return None
    keys = {s.key for s in pool}
    picks = [p for p in data.get("picks", []) if p.get("key") in keys][:n]
    return picks or None


async def picks(stays: list[Stay], check_out: str | None) -> dict:
    key = get_secret_store().get_key("anthropic")
    if key:
        got = await ai_picks(stays, check_out, key)
        if got:
            return {"mode": "ai", "picks": got}
    return {"mode": "rules", "picks": rule_picks(stays, check_out)}
