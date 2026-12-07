"""Admin endpoints for setting API keys without touching server files."""
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.core.secrets import (
    AdminAuthError,
    SecretStore,
    firecrawl_key,
    get_secret_store,
    key_source,
    mask,
)

router = APIRouter(prefix="/admin", tags=["admin"])
CREDIT_URL = "https://api.firecrawl.dev/v2/team/credit-usage"
Store = Annotated[SecretStore, Depends(get_secret_store)]


async def check_firecrawl_key(key: str) -> dict:
    """Ask Firecrawl for the key's remaining credits. Costs no credits."""
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            r = await client.get(CREDIT_URL, headers={"Authorization": f"Bearer {key}"})
    except httpx.HTTPError:
        return {"ok": None, "detail": "连不上 Firecrawl，暂时无法验证密钥"}
    if r.status_code in (401, 403):
        return {"ok": False, "detail": "Firecrawl 不接受这个密钥"}
    if r.status_code >= 400:
        return {"ok": None, "detail": f"Firecrawl answered {r.status_code}"}
    data = (r.json() or {}).get("data") or {}
    credits = data.get("remainingCredits", data.get("remaining_credits"))
    return {"ok": True, "remaining_credits": credits}


class KeyUpdate(BaseModel):
    key: str = Field(min_length=10, max_length=200)
    admin_password: str = Field(default="", max_length=200)
    new_admin_password: str = Field(default="", max_length=200)


class AdminAuth(BaseModel):
    admin_password: str = Field(default="", max_length=200)


def _verify(store: SecretStore, password: str, new_password: str = "") -> None:
    try:
        if store.admin_password_set():
            store.check_admin(password)
        elif not new_password:
            raise HTTPException(status_code=400, detail="请先设置管理密码")
    except AdminAuthError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    if new_password and len(new_password) < 8:
        raise HTTPException(status_code=400, detail="管理密码至少 8 位")


def _set_password(store: SecretStore, new_password: str) -> None:
    try:
        store.set_admin_password(new_password)
    except AdminAuthError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc


@router.get("/integrations")
async def integrations(store: Store, check: bool = False):
    """Which keys are set (never the keys themselves). check=true also asks Firecrawl for credits."""
    key = firecrawl_key()
    out = {"admin_password_set": store.admin_password_set(),
           "firecrawl": {"configured": bool(key), "source": key_source(), "hint": mask(key) if key else ""},
           "telegram": {"configured": bool(store.get_key("telegram_bot_token") and store.get_key("telegram_chat_id")),
                        "chat_id": store.get_key("telegram_chat_id")}}
    if check and key:
        out["firecrawl"]["check"] = await check_firecrawl_key(key)
    return out


@router.put("/integrations/firecrawl")
async def set_firecrawl(body: KeyUpdate, store: Store):
    _verify(store, body.admin_password, body.new_admin_password)
    key = body.key.strip()
    result = await check_firecrawl_key(key)
    if result["ok"] is False:
        raise HTTPException(status_code=400, detail="Firecrawl 不接受这个密钥，没有保存")
    if body.new_admin_password:
        _set_password(store, body.new_admin_password)
    store.set_key("firecrawl", key)
    return {"saved": True, "hint": mask(key), "check": result}


@router.post("/integrations/firecrawl/delete")
def delete_firecrawl(body: AdminAuth, store: Store):
    _verify(store, body.admin_password)
    return {"deleted": store.delete_key("firecrawl"), "source": key_source()}


class TelegramUpdate(BaseModel):
    bot_token: str = Field(min_length=20, max_length=120)
    chat_id: str = Field(default="", max_length=40)
    admin_password: str = Field(default="", max_length=200)
    new_admin_password: str = Field(default="", max_length=200)


@router.put("/integrations/telegram")
async def set_telegram(body: TelegramUpdate, store: Store):
    """Save the bot. Without a chat id, the chat of the latest message sent to the bot is used."""
    from app.stays.notify import find_chat_id, telegram_call
    _verify(store, body.admin_password, body.new_admin_password)
    token = body.bot_token.strip()
    try:
        me = await telegram_call(token, "getMe")
        chat = body.chat_id.strip() or await find_chat_id(token)
    except (httpx.HTTPError, RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=f"Telegram 不接受这个机器人令牌：{exc}") from exc
    if not chat:
        bot = (me.get("result") or {}).get("username", "your bot")
        raise HTTPException(status_code=400,
                            detail=f"请先在 Telegram 里给 @{bot} 发一句话，再保存一次")
    if body.new_admin_password:
        _set_password(store, body.new_admin_password)
    store.set_key("telegram_bot_token", token)
    store.set_key("telegram_chat_id", chat)
    return {"saved": True, "bot": (me.get("result") or {}).get("username", ""), "chat_id": chat}


@router.post("/integrations/telegram/test")
async def test_telegram(body: AdminAuth, store: Store):
    from app.stays.notify import configured_sender
    _verify(store, body.admin_password)
    send = configured_sender()
    if send is None:
        raise HTTPException(status_code=400, detail="还没接好 Telegram")
    error = await send("找房系统：Telegram 提醒已接通。降价、新房源会发到这里。")
    if error:
        raise HTTPException(status_code=502, detail=f"Telegram 拒收了这条消息：{error}")
    return {"sent": True}


@router.post("/integrations/telegram/delete")
def delete_telegram(body: AdminAuth, store: Store):
    _verify(store, body.admin_password)
    removed = store.delete_key("telegram_bot_token")
    store.delete_key("telegram_chat_id")
    return {"deleted": removed}


class LoginUpdate(BaseModel):
    admin_password: str = Field(default="", max_length=200)
    new_admin_password: str = Field(default="", max_length=200)
    enabled: bool | None = None
    username: str = Field(default="", max_length=80)
    new_password: str = Field(default="", max_length=200)


@router.get("/login")
def login_settings(store: Store):
    """Whether the site asks for a login, and the username (never the password)."""
    return store.login_config()


@router.put("/login")
def update_login(body: LoginUpdate, store: Store):
    """Turn the login on or off, or change its username and password. Needs the admin password."""
    _verify(store, body.admin_password, body.new_admin_password)
    if body.new_admin_password:
        _set_password(store, body.new_admin_password)
    try:
        store.set_login(body.enabled, body.username, body.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return store.login_config()


class FeaturesUpdate(BaseModel):
    admin_password: str = Field(default="", max_length=200)
    rent: bool | None = None


@router.get("/features")
def features(store: Store):
    """What the pages show. rent=false hides monthly rentals; listings keep being collected."""
    return store.features()


@router.put("/features")
def update_features(body: FeaturesUpdate, store: Store):
    _verify(store, body.admin_password)
    return store.set_features(rent=body.rent)
