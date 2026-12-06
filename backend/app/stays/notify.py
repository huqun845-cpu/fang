"""Send alerts to Telegram. The bot token and chat id are set on the settings page."""
import httpx

from app.core.secrets import get_secret_store
from app.stays.tracking import Sender

TELEGRAM = "https://api.telegram.org/bot{token}/{method}"
MAX_LEN = 4000


async def telegram_call(token: str, method: str, payload: dict | None = None) -> dict:
    async with httpx.AsyncClient(timeout=20) as client:
        r = await client.post(TELEGRAM.format(token=token, method=method), json=payload or {})
    data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    if not data.get("ok"):
        raise RuntimeError(data.get("description") or f"Telegram answered {r.status_code}")
    return data


def telegram_sender(token: str, chat_id: str) -> Sender:
    async def send(text: str) -> str:
        try:
            await telegram_call(token, "sendMessage", {
                "chat_id": chat_id, "text": text[:MAX_LEN], "parse_mode": "HTML",
                "disable_web_page_preview": True})
            return ""
        except (httpx.HTTPError, RuntimeError, ValueError) as exc:
            return str(exc)
    return send


def configured_sender() -> Sender | None:
    store = get_secret_store()
    token, chat = store.get_key("telegram_bot_token"), store.get_key("telegram_chat_id")
    return telegram_sender(token, chat) if token and chat else None


async def find_chat_id(token: str) -> str | None:
    """The chat of the latest message sent to the bot: the person messages the bot once, then we look."""
    data = await telegram_call(token, "getUpdates", {"limit": 20})
    for upd in reversed(data.get("result") or []):
        msg = upd.get("message") or upd.get("channel_post") or {}
        chat = msg.get("chat") or {}
        if chat.get("id") is not None:
            return str(chat["id"])
    return None
