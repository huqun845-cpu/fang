"""Site sign-in: one password (the admin password), a signed HttpOnly cookie, checked on every API call.

Turned on with SITE_LOGIN=true. The web app sends the cookie through its /api/backend proxy, so
the browser never talks to the API directly and the cookie never reaches page scripts.
"""
import hashlib
import hmac
import time

from app.core.config import settings
from app.core.secrets import AdminAuthError, get_secret_store
from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

COOKIE = "fang_session"
OPEN_PATHS = ("/api/v1/auth/", "/api/v1/health")

router = APIRouter(prefix="/auth", tags=["auth"])


def make_token(key: bytes, days: int, now: float | None = None) -> str:
    expires = int((now or time.time()) + days * 86400)
    sig = hmac.new(key, str(expires).encode(), hashlib.sha256).hexdigest()
    return f"{expires}.{sig}"


def valid_token(key: bytes, token: str, now: float | None = None) -> bool:
    expires, _, sig = token.partition(".")
    if not expires.isdigit() or int(expires) < (now or time.time()):
        return False
    good = hmac.new(key, expires.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig, good)


def signed_in(request: Request) -> bool:
    token = request.cookies.get(COOKIE, "")
    return bool(token) and valid_token(get_secret_store().session_key(), token)


async def require_login(request: Request, call_next):
    """Middleware: with SITE_LOGIN on, every API path except sign-in and health needs a session."""
    path = request.url.path
    if (settings.site_login and path.startswith("/api/") and request.method != "OPTIONS"
            and not path.startswith(OPEN_PATHS) and not signed_in(request)):
        return JSONResponse({"detail": "Sign in first"}, status_code=401)
    return await call_next(request)


class Login(BaseModel):
    password: str = Field(min_length=1, max_length=200)
    remember: bool = True


def _secure(request: Request) -> bool:
    proto = request.headers.get("x-forwarded-proto", request.url.scheme)
    return proto.split(",")[0].strip() == "https"


@router.post("/login", status_code=status.HTTP_204_NO_CONTENT)
def login(body: Login, request: Request, response: Response):
    store = get_secret_store()
    if not store.admin_password_set():
        raise HTTPException(status_code=503, detail="No site password is set on the server (ADMIN_PASSWORD).")
    try:
        store.check_admin(body.password)
    except AdminAuthError as exc:
        locked = "Too many" in str(exc)
        raise HTTPException(status_code=429 if locked else 401,
                            detail="尝试太多次，请一分钟后再试" if locked else "密码不对") from exc
    days = settings.session_days if body.remember else 1
    response.set_cookie(COOKIE, make_token(store.session_key(), days),
                        max_age=days * 86400 if body.remember else None,
                        httponly=True, secure=_secure(request), samesite="lax", path="/")


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response):
    response.delete_cookie(COOKIE, path="/")


@router.get("/me")
def me(request: Request):
    return {"required": settings.site_login, "signed_in": (not settings.site_login) or signed_in(request),
            "password_set": get_secret_store().admin_password_set()}
