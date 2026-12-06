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
        return {"ok": None, "detail": "Could not reach Firecrawl to check the key"}
    if r.status_code in (401, 403):
        return {"ok": False, "detail": "Firecrawl rejected this key"}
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
            raise HTTPException(status_code=400, detail="Choose an admin password first")
    except AdminAuthError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    if new_password and len(new_password) < 8:
        raise HTTPException(status_code=400, detail="The admin password needs at least 8 characters")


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
           "firecrawl": {"configured": bool(key), "source": key_source(), "hint": mask(key) if key else ""}}
    if check and key:
        out["firecrawl"]["check"] = await check_firecrawl_key(key)
    return out


@router.put("/integrations/firecrawl")
async def set_firecrawl(body: KeyUpdate, store: Store):
    _verify(store, body.admin_password, body.new_admin_password)
    key = body.key.strip()
    result = await check_firecrawl_key(key)
    if result["ok"] is False:
        raise HTTPException(status_code=400, detail="Firecrawl rejected this key; nothing was saved")
    if body.new_admin_password:
        _set_password(store, body.new_admin_password)
    store.set_key("firecrawl", key)
    return {"saved": True, "hint": mask(key), "check": result}


@router.post("/integrations/firecrawl/delete")
def delete_firecrawl(body: AdminAuth, store: Store):
    _verify(store, body.admin_password)
    return {"deleted": store.delete_key("firecrawl"), "source": key_source()}
