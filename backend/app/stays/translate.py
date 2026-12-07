"""Chinese titles for short-stay listings, translated once and kept on disk.

Uses the Anthropic key from the settings page. Without a key nothing is translated and the page
falls back to titles built by rules. Each distinct title is sent to the model only once.
"""
import hashlib
import json
import logging
import threading
from pathlib import Path

from app.core.config import settings
from app.core.secrets import get_secret_store

log = logging.getLogger(__name__)
MODEL = "claude-opus-5-5"
MAX_BATCH = 60
MAX_LEN = 300
_lock = threading.Lock()

SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["items"],
    "properties": {"items": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["i", "zh"],
        "properties": {"i": {"type": "integer"}, "zh": {"type": "string"}}}}},
}

PROMPT = """把下面马来西亚吉隆坡日租房源的标题翻译成自然、简洁的简体中文（英文、马来文都要翻）。
规则：楼盘名、商场名、地铁站名等专有名词保留英文原名（例如 Regalia Residence、KLCC、Pavilion）；
不要添加原文没有的信息；去掉表情符号和重复的广告词；每条不超过 40 个汉字。
按编号返回。

{lines}"""


def _path() -> Path:
    return Path(settings.stays_data_dir) / "i18n" / "titles.json"


TEXT_PROMPT = """把下面马来西亚吉隆坡日租房源的介绍、设施或规则翻译成自然的简体中文。
专有名词（楼盘、商场、地铁站、品牌）保留英文原名；不要添加或删减信息；保留原来的换行。
按编号返回。

{lines}"""
TEXT_MAX_LEN = 4000
TEXT_BATCH = 6


def _key(text: str, kind: str = "title") -> str:
    raw = text.strip() if kind == "title" else f"text:{text.strip()}"
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def _load() -> dict[str, str]:
    try:
        return json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save(cache: dict[str, str]) -> None:
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def cached(texts: list[str], kind: str = "title") -> dict[str, str]:
    cache = _load()
    return {t: cache[_key(t, kind)] for t in texts if _key(t, kind) in cache}


async def ask_model(texts: list[str], key: str, kind: str = "title") -> dict[int, str]:
    import anthropic
    client = anthropic.AsyncAnthropic(api_key=key, timeout=120, max_retries=1)
    if kind == "title":
        lines = "\n".join(f"{i}. {t}" for i, t in enumerate(texts))
        prompt = PROMPT.format(lines=lines)
    else:
        lines = "\n\n".join(f"[{i}]\n{t}" for i, t in enumerate(texts))
        prompt = TEXT_PROMPT.format(lines=lines)
    msg = await client.beta.messages.create(
        model=MODEL, max_tokens=8000,
        betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}},
        messages=[{"role": "user", "content": prompt}])
    if msg.stop_reason == "refusal":
        return {}
    text = "".join(getattr(b, "text", "") for b in msg.content if getattr(b, "type", "") == "text")
    data = json.loads(text)
    return {int(x["i"]): str(x["zh"]).strip() for x in data.get("items", []) if str(x.get("zh", "")).strip()}


async def translate(texts: list[str], asker=None, kind: str = "title") -> tuple[dict[str, str], bool]:
    """Chinese for each text (cached ones free). Returns (translations, ai_available)."""
    limit, batch = (MAX_LEN, MAX_BATCH) if kind == "title" else (TEXT_MAX_LEN, TEXT_BATCH)
    texts = list(dict.fromkeys(t.strip()[:limit] for t in texts if t and t.strip()))
    out = cached(texts, kind)
    key = get_secret_store().get_key("anthropic")
    if not key and asker is None:
        return out, False
    missing = [t for t in texts if t not in out][:batch]
    if missing:
        try:
            got = await asker(missing, key) if asker else await ask_model(missing, key, kind)
        except Exception as exc:  # noqa: BLE001 - a failed call just leaves the original titles
            log.warning("title translation failed: %s", exc.__class__.__name__)
            got = {}
        if got:
            with _lock:
                cache = _load()
                for i, zh in got.items():
                    if 0 <= i < len(missing):
                        cache[_key(missing[i], kind)] = zh
                        out[missing[i]] = zh
                _save(cache)
    return out, True
