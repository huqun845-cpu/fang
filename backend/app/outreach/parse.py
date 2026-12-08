"""Read landlord replies into the comparison table, and say what to do next.

With an Anthropic key (settings page) Claude reads the whole conversation; without one, or when the
call fails, simple rules pick out the obvious parts. Facts always come from what the advertiser wrote.
"""
import json
import logging
import re
from datetime import UTC, datetime

from app.core.secrets import get_secret_store

log = logging.getLogger(__name__)
MODEL = "claude-opus-5-5"
AI_TIMEOUT_S = 25

FIELDS = ("available", "move_in", "rent", "deposit", "viewing_ok", "viewing_times", "photos_real",
          "bills", "lease", "notes", "summary")

SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": list(FIELDS),
    "properties": {
        "available": {"type": ["boolean", "null"], "description": "房子还在吗；没说就是 null"},
        "move_in": {"type": ["string", "null"], "description": "最早入住时间，中文"},
        "rent": {"type": ["integer", "null"], "description": "房东确认的月租（RM）"},
        "deposit": {"type": ["string", "null"], "description": "押金，如“2+1（2 个月押金 + 1 个月水电押金）”"},
        "viewing_ok": {"type": ["boolean", "null"], "description": "能不能线下看房"},
        "viewing_times": {"type": ["string", "null"], "description": "房东说的可看房时间，中文"},
        "photos_real": {"type": ["boolean", "null"], "description": "照片是不是这套房实拍"},
        "bills": {"type": ["string", "null"], "description": "租金包含哪些费用"},
        "lease": {"type": ["string", "null"], "description": "最短租期"},
        "notes": {"type": ["string", "null"], "description": "其他要注意的，中文，一句话"},
        "summary": {"type": "string", "description": "房东回复的一句话中文总结"},
    },
}

PROMPT = """下面是租客发给马来西亚房东/中介的 WhatsApp 问询，以及对方的回复（可能是英文、马来文或中文）。
只根据对方（房东）写的内容填表，没提到的字段填 null，不要猜。金额用 RM。时间、说明都写成简体中文。

房源：{listing}

租客发出的问题：
{questions}

房东的回复（按时间顺序）：
{replies}"""


def ai_key() -> str:
    return get_secret_store().get_key("anthropic")


async def ai_parse(listing: str, questions: str, replies: list[str], key: str | None = None) -> dict | None:
    """Claude reads the conversation. None when there is no key, it declines, or the call fails."""
    key = key or ai_key()
    if not key or not replies:
        return None
    try:
        import anthropic
        client = anthropic.AsyncAnthropic(api_key=key, timeout=AI_TIMEOUT_S, max_retries=1)
        msg = await client.beta.messages.create(
            model=MODEL, max_tokens=2048,
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
            messages=[{"role": "user", "content": PROMPT.format(
                listing=listing, questions=questions or "（无）",
                replies="\n".join(f"- {r}" for r in replies))}])
    except Exception as exc:  # noqa: BLE001 - any SDK or network failure falls back to the rules
        log.warning("AI reply parsing failed: %s", exc.__class__.__name__)
        return None
    if msg.stop_reason == "refusal":
        log.warning("AI declined to read a landlord reply")
        return None
    text = "".join(getattr(b, "text", "") for b in msg.content if getattr(b, "type", "") == "text")
    try:
        data = json.loads(text)
    except ValueError:
        return None
    return {k: data.get(k) for k in FIELDS}


# ---- rules, for when there is no AI key

YES = r"(yes|yup|yea|ok|okay|sure|can|boleh|ada|available|still|还在|可以|有)"
NO = r"(no|not|sorry|taken|rented|tak|tiada|sudah|没有|租出|不可以|不行)"
DAYS = (r"(today|tonight|tomorrow|this weekend|weekend|weekday|mon(day)?|tue(s(day)?)?|wed(nesday)?|"
        r"thu(rs(day)?)?|fri(day)?|sat(urday)?|sun(day)?|esok|hari ini|hujung minggu|"
        r"今天|明天|后天|周[一二三四五六日末]|星期[一二三四五六日天]|\d{1,2}\s*(am|pm)|\d{1,2}[:.]\d{2}|"
        r"\d{1,2}[/月]\d{1,2}日?)")


def rule_parse(replies: list[str]) -> dict:
    text = " ".join(replies)
    low = text.lower()
    out: dict = dict.fromkeys(FIELDS)
    if re.search(r"(already|been)\s+(rented|taken)|not available|no longer|sudah (di)?sewa|已经?租出|没有了", low):
        out["available"] = False
    elif re.search(r"\b(still available|available|masih ada)\b|还在|还有", low):
        out["available"] = True
    m = re.search(r"(?<![\d.])(\d)\s*\+\s*(\d(?:\.\d)?)(?!\d|\.\d)", text)
    if m:
        out["deposit"] = f"{m.group(1)}+{m.group(2)}（{m.group(1)} 个月押金 + {m.group(2)} 个月水电押金）"
    elif re.search(r"(no|zero|without)\s+deposit|免押金|tiada deposit", low):
        out["deposit"] = "免押金"
    else:
        m = re.search(r"deposit[^0-9]{0,20}(rm\s?[\d,]+|\d+\s*months?)", low)
        if m:
            out["deposit"] = m.group(1).upper().replace("MONTHS", "个月").replace("MONTH", "个月")
    m = re.search(r"\brm\s?([\d,]{3,6})\b", low)
    if m:
        try:
            out["rent"] = int(m.group(1).replace(",", ""))
        except ValueError:
            pass
    if re.search(r"(can(not|'t)|unable to|tak boleh|不能|不可以)\s*(view|see|tengok|看房)", low):
        out["viewing_ok"] = False
    elif re.search(r"(can|welcome to|boleh|可以)\s*(view|viewing|come|see|tengok|看)|viewing (is )?(ok|fine)", low):
        out["viewing_ok"] = True
    times = [m.group(0) for m in re.finditer(DAYS, low)]
    if times:
        out["viewing_times"] = "、".join(dict.fromkeys(times))
        if out["viewing_ok"] is None:
            out["viewing_ok"] = True
    if re.search(r"(real|actual) (photos?|pictures?)|gambar sebenar|实拍", low):
        out["photos_real"] = True
    out["summary"] = (text[:120] + ("…" if len(text) > 120 else "")) if text else ""
    return out


def merge(old: dict, new: dict) -> dict:
    merged = dict(old or {})
    for k, v in (new or {}).items():
        if v not in (None, ""):
            merged[k] = v
    return merged


def next_step(status: str, facts: dict, last_sent_at: datetime | None, last_reply_at: datetime | None,
              now: datetime | None = None) -> str:
    """One Chinese line telling the user what to do with this landlord now."""
    now = now or datetime.now(UTC)
    f = facts or {}
    if status == "failed":
        return "没发出去，看错误原因，修好后再发，或改用 WhatsApp 手动联系"
    if not last_reply_at:
        if last_sent_at:
            sent = last_sent_at if last_sent_at.tzinfo else last_sent_at.replace(tzinfo=UTC)
            hours = (now - sent).total_seconds() / 3600
            if hours >= 48:
                return "房东两天没回，可以打电话，或者换一套"
        return "等房东回复"
    if f.get("available") is False:
        return "房东说已经租出，标记淘汰这套"
    if f.get("viewing_ok") and f.get("viewing_times"):
        return f"约看房：房东说 {f['viewing_times']} 有空，回复确认具体时间"
    if f.get("viewing_ok") is False:
        return "房东不方便线下看，要一段实拍视频再决定"
    missing = [label for key, label in (("deposit", "押金"), ("viewing_ok", "能不能看房"),
                                        ("move_in", "入住时间")) if f.get(key) in (None, "")]
    if missing:
        return f"追问{'、'.join(missing)}"
    return "信息齐了，在对比表里比一比，决定约不约看房"
