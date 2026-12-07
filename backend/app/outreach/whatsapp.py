"""WhatsApp Cloud API: send from the user's own business number, check webhook signatures.

Settings come from the settings page (secrets.json), never from the repository.
First contact must be an approved template; free text only inside 24 hours after their last reply.
"""
import hashlib
import hmac
import re
from dataclasses import dataclass

import httpx

from app.core.secrets import get_secret_store

GRAPH = "https://graph.facebook.com/v26.0"
WINDOW_HOURS = 24
PARAM_LIMIT = 900  # a template body is at most 1024 characters with the variables filled in

KEYS = {"token": "wa_token", "phone_number_id": "wa_phone_number_id", "verify_token": "wa_verify_token",
        "app_secret": "wa_app_secret", "template": "wa_template", "template_lang": "wa_template_lang",
        "template_params": "wa_template_params"}

ERRORS = {  # Cloud API error codes the user can act on
    190: "WhatsApp 访问令牌失效或过期了，请在设置页换一个永久令牌",
    131030: "这个号码不在测试收件人名单里（测试号只能发给你在 Meta 后台加过的号码）",
    131047: "超过 24 小时没回复，只能用审核通过的模板再发",
    131026: "对方号码收不到消息（可能没装 WhatsApp）",
    131049: "WhatsApp 为了保护对方没有投递（同一人短时间收到太多商业消息）",
    131056: "给同一个号码发得太快了，请稍后再发",
    132000: "模板变量个数不对：请在设置页把“模板变量个数”改成和 Meta 后台模板一致",
    132001: "模板名或语言不对，或者模板还没审核通过",
    368: "号码因违反政策被暂时限制发送",
    100: "参数不对（检查电话号码编号 Phone number ID）",
}


@dataclass
class WaConfig:
    token: str
    phone_number_id: str
    verify_token: str
    app_secret: str
    template: str
    template_lang: str
    template_params: int

    @property
    def ready(self) -> bool:
        return bool(self.token and self.phone_number_id and self.template)


def load_config() -> WaConfig:
    store = get_secret_store()
    get = store.get_key
    try:
        params = int(get(KEYS["template_params"]) or 2)
    except ValueError:
        params = 2
    return WaConfig(token=get(KEYS["token"]), phone_number_id=get(KEYS["phone_number_id"]),
                    verify_token=get(KEYS["verify_token"]), app_secret=get(KEYS["app_secret"]),
                    template=get(KEYS["template"]), template_lang=get(KEYS["template_lang"]) or "zh_CN",
                    template_params=max(0, min(2, params)))


def normalize_phone(raw: str | None) -> str | None:
    """Malaysian mobile numbers to 60XXXXXXXXX; other numbers that already carry a country code pass."""
    digits = re.sub(r"\D", "", raw or "")
    if digits.startswith("0"):
        digits = "6" + digits
    elif digits.startswith("1") and len(digits) in (9, 10):
        digits = "60" + digits
    if digits.startswith("60"):
        return digits if re.fullmatch(r"601\d{8,9}", digits) else None
    return digits if 10 <= len(digits) <= 15 else None


def one_line(text: str, limit: int = PARAM_LIMIT) -> str:
    """Template variables may not hold new lines, tabs or more than four spaces in a row."""
    flat = re.sub(r"\s+", " ", text.replace("\n", " / ")).strip()
    return flat if len(flat) <= limit else flat[: limit - 1] + "…"


def verify_signature(app_secret: str, body: bytes, header: str | None) -> bool:
    if not app_secret or not header or not header.startswith("sha256="):
        return False
    want = hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(want, header.removeprefix("sha256="))


class WaError(RuntimeError):
    def __init__(self, message: str, code: int | None = None):
        super().__init__(message)
        self.code = code


async def _post(cfg: WaConfig, payload: dict) -> str:
    """Send one message; returns the WhatsApp message id."""
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            r = await client.post(f"{GRAPH}/{cfg.phone_number_id}/messages", json=payload,
                                  headers={"Authorization": f"Bearer {cfg.token}"})
    except httpx.HTTPError as exc:
        raise WaError(f"连不上 WhatsApp 接口：{exc.__class__.__name__}") from exc
    data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    if r.status_code >= 400 or "error" in data:
        err = data.get("error") or {}
        code = err.get("code")
        detail = ERRORS.get(code) or err.get("message") or f"WhatsApp 返回 {r.status_code}"
        raise WaError(detail, code)
    return ((data.get("messages") or [{}])[0]).get("id", "")


async def send_text(cfg: WaConfig, to: str, body: str) -> str:
    return await _post(cfg, {"messaging_product": "whatsapp", "recipient_type": "individual", "to": to,
                             "type": "text", "text": {"preview_url": False, "body": body[:4096]}})


async def send_template(cfg: WaConfig, to: str, params: list[str]) -> str:
    template: dict = {"name": cfg.template, "language": {"code": cfg.template_lang}}
    used = params[: cfg.template_params]
    if used:
        template["components"] = [{"type": "body", "parameters": [
            {"type": "text", "text": one_line(p) or "-"} for p in used]}]
    return await _post(cfg, {"messaging_product": "whatsapp", "to": to, "type": "template",
                             "template": template})


async def check_number(cfg: WaConfig) -> dict:
    """Ask Meta for the business number behind the phone number id. Sends nothing."""
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            r = await client.get(f"{GRAPH}/{cfg.phone_number_id}",
                                 params={"fields": "display_phone_number,verified_name,quality_rating"},
                                 headers={"Authorization": f"Bearer {cfg.token}"})
    except httpx.HTTPError:
        return {"ok": None, "detail": "连不上 Meta，暂时无法验证"}
    data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    if r.status_code >= 400:
        err = data.get("error") or {}
        return {"ok": False, "detail": ERRORS.get(err.get("code")) or err.get("message") or str(r.status_code)}
    return {"ok": True, "display_phone": data.get("display_phone_number", ""),
            "name": data.get("verified_name", ""), "quality": data.get("quality_rating", "")}
