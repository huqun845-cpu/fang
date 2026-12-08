"""AI landlord inquiries: send the questions the user approved, read the replies, suggest the next step.

Nothing is ever sent without the user pressing "全部发送" (confirm=true plus the admin password),
and tests never reach Meta: the sender is a dependency they replace.
"""
import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.admin_settings import _set_password, _verify
from app.core.secrets import SecretStore, get_secret_store, mask
from app.db import get_db
from app.homes.models import HomeListing
from app.outreach import parse, whatsapp
from app.outreach.models import OutreachMessage, OutreachThread

log = logging.getLogger(__name__)
router = APIRouter(tags=["outreach"])
DB = Annotated[Session, Depends(get_db)]
Store = Annotated[SecretStore, Depends(get_secret_store)]

MAX_BATCH = 20
DAILY_CAP = 60          # keeps a new business number's quality rating safe
RESEND_DAYS = 7         # the same listing is not asked twice within a week
SEND_GAP_S = 1.0


def now_utc() -> datetime:
    return datetime.now(UTC)


def _aware(dt: datetime | None) -> datetime | None:
    return dt.replace(tzinfo=UTC) if dt and dt.tzinfo is None else dt


# ---- sending, replaceable in tests

class Sender:
    """Sends through the WhatsApp Cloud API with the settings saved on the settings page."""

    def __init__(self, cfg: whatsapp.WaConfig):
        self.cfg = cfg

    async def template(self, to: str, params: list[str]) -> str:
        return await whatsapp.send_template(self.cfg, to, params)

    async def text(self, to: str, body: str) -> str:
        return await whatsapp.send_text(self.cfg, to, body)


def get_sender() -> Sender | None:
    cfg = whatsapp.load_config()
    return Sender(cfg) if cfg.ready else None


Parser = Callable[[str, str, list[str]], Awaitable[dict | None]]


def get_ai_parser() -> Parser:
    return parse.ai_parse


def get_notifier() -> Callable[[str], Awaitable[str]] | None:
    from app.stays.notify import configured_sender
    return configured_sender()


# ---- views

def _listing_line(rec: HomeListing | None, name: str) -> str:
    if rec is None:
        return name
    bits = [rec.name or rec.title or name]
    if rec.bedrooms:
        bits.append(f"{rec.bedrooms}房")
    if rec.price:
        bits.append(f"RM{rec.price:,}" + ("/月" if rec.deal == "rent" else ""))
    return " ".join(bits)


def _thread(t: OutreachThread, msgs: list[OutreachMessage]) -> dict:
    return {"id": t.id, "key": t.listing_key, "phone": t.phone, "name": t.name, "status": t.status,
            "facts": t.facts or {}, "parsed_by": t.parsed_by, "error": t.error,
            "last_sent_at": t.last_sent_at, "last_reply_at": t.last_reply_at,
            "waiting_questions": bool(t.pending_text),
            "next_step": parse.next_step(t.status, t.facts or {}, _aware(t.last_sent_at), _aware(t.last_reply_at)),
            "messages": [{"direction": m.direction, "kind": m.kind, "body": m.body, "status": m.status,
                          "error": m.error, "at": m.created_at} for m in msgs]}


@router.get("/outreach/status")
def outreach_status():
    cfg = whatsapp.load_config()
    return {"whatsapp": cfg.ready, "webhook": bool(cfg.verify_token and cfg.app_secret),
            "template": cfg.template, "template_params": cfg.template_params,
            "ai": bool(parse.ai_key()), "max_batch": MAX_BATCH, "daily_cap": DAILY_CAP}


@router.get("/outreach/threads")
def list_threads(db: DB, limit: Annotated[int, Query(ge=1, le=500)] = 200):
    threads = db.scalars(select(OutreachThread).order_by(OutreachThread.created_at.desc()).limit(limit)).all()
    msgs: dict[int, list[OutreachMessage]] = {}
    if threads:
        for m in db.scalars(select(OutreachMessage).where(OutreachMessage.thread_id.in_([t.id for t in threads]))
                            .order_by(OutreachMessage.created_at, OutreachMessage.id)):
            msgs.setdefault(m.thread_id, []).append(m)
    return [_thread(t, msgs.get(t.id, [])) for t in threads]


# ---- send (only after the user pressed "全部发送")

class SendItem(BaseModel):
    key: str = Field(min_length=8, max_length=600)
    text: str = Field(min_length=5, max_length=3000)


class SendBody(BaseModel):
    confirm: bool = False
    admin_password: str = Field(default="", max_length=200)
    resend: bool = False
    items: list[SendItem] = Field(min_length=1, max_length=MAX_BATCH)


@router.post("/outreach/send")
async def send_inquiries(body: SendBody, db: DB, store: Store,
                         sender: Annotated[Sender | None, Depends(get_sender)]):
    if not body.confirm:
        raise HTTPException(status_code=400, detail="需要你在预览里确认后才会发送")
    _verify(store, body.admin_password)
    if sender is None:
        raise HTTPException(status_code=503, detail="WhatsApp 官方接口还没配置，请先在设置页填写，或用“打开 WhatsApp 发送”")
    since = now_utc() - timedelta(hours=24)
    sent_today = db.scalar(select(func.count()).select_from(OutreachMessage).where(
        OutreachMessage.direction == "out", OutreachMessage.created_at >= since)) or 0
    results = []
    first = True
    for item in body.items:
        rec = db.get(HomeListing, item.key)
        name = (rec.name or rec.title) if rec else ""
        phone = whatsapp.normalize_phone(rec.phone if rec else None)
        if rec is None:
            results.append({"key": item.key, "ok": False, "detail": "库里没有这套房源"})
            continue
        if not phone:
            results.append({"key": item.key, "ok": False, "detail": "房源没有公开的手机号，请用原帖联系"})
            continue
        recent = db.scalars(select(OutreachThread).where(
            OutreachThread.listing_key == item.key, OutreachThread.status != "failed")
            .order_by(OutreachThread.created_at.desc())).first()
        if recent and not body.resend and _aware(recent.last_sent_at) and \
                _aware(recent.last_sent_at) > now_utc() - timedelta(days=RESEND_DAYS):
            results.append({"key": item.key, "ok": False, "skipped": True, "thread_id": recent.id,
                            "detail": "一周内已经问过这套，没有重复发送"})
            continue
        if sent_today >= DAILY_CAP:
            results.append({"key": item.key, "ok": False, "detail": f"24 小时内最多发 {DAILY_CAP} 条，保护号码质量，明天再发"})
            continue
        if not first:
            await asyncio.sleep(SEND_GAP_S)
        first = False
        # Inside 24 hours of their last reply the full questions can go as plain text.
        open_window = db.scalars(select(OutreachThread).where(
            OutreachThread.phone == phone, OutreachThread.last_reply_at >= since)).first() is not None
        thread = OutreachThread(listing_key=item.key, phone=phone, name=name, question_text=item.text,
                                facts={}, status="sent", last_sent_at=now_utc())
        db.add(thread)
        db.flush()
        try:
            if open_window:
                wa_id, kind = await sender.text(phone, item.text), "text"
            else:
                wa_id = await sender.template(phone, [_listing_line(rec, name), item.text])
                kind = "template"
                if sender.cfg.template_params < 2:
                    thread.pending_text = item.text  # goes out when they first reply
        except whatsapp.WaError as exc:
            thread.status, thread.error = "failed", str(exc)
            db.add(OutreachMessage(thread_id=thread.id, direction="out", kind="template", body=item.text,
                                   status="failed", error=str(exc)))
            db.commit()
            results.append({"key": item.key, "ok": False, "thread_id": thread.id, "detail": str(exc)})
            if exc.code in (190, 368, 132001, 132000):  # every later message would fail the same way
                break
            continue
        db.add(OutreachMessage(thread_id=thread.id, direction="out", kind=kind, wa_id=wa_id or None,
                               body=item.text, status="sent"))
        db.commit()
        sent_today += 1
        results.append({"key": item.key, "ok": True, "thread_id": thread.id, "kind": kind})
    return {"sent": sum(1 for r in results if r["ok"]), "results": results}


# ---- webhook (Meta calls this; no login, signature checked instead)

@router.get("/outreach/webhook")
def verify_webhook(mode: Annotated[str, Query(alias="hub.mode")] = "",
                   token: Annotated[str, Query(alias="hub.verify_token")] = "",
                   challenge: Annotated[str, Query(alias="hub.challenge")] = ""):
    cfg = whatsapp.load_config()
    if mode == "subscribe" and cfg.verify_token and token == cfg.verify_token:
        return Response(content=challenge, media_type="text/plain")
    raise HTTPException(status_code=403, detail="验证令牌不对")


def _body_of(m: dict) -> str:
    kind = m.get("type")
    if kind == "text":
        return (m.get("text") or {}).get("body", "")
    if kind == "button":
        return (m.get("button") or {}).get("text", "")
    if kind == "interactive":
        inter = m.get("interactive") or {}
        return (inter.get("button_reply") or inter.get("list_reply") or {}).get("title", "")
    if kind in ("image", "video", "document", "audio"):
        caption = (m.get(kind) or {}).get("caption", "")
        label = {"image": "图片", "video": "视频", "document": "文件", "audio": "语音"}[kind]
        return f"[{label}] {caption}".strip()
    if kind == "location":
        return "[位置]"
    return f"[{kind or '消息'}]"


@router.post("/outreach/webhook")
async def receive_webhook(request: Request, db: DB,
                          sender: Annotated[Sender | None, Depends(get_sender)],
                          ai: Annotated[Parser, Depends(get_ai_parser)],
                          notify: Annotated[Callable | None, Depends(get_notifier)]):
    raw = await request.body()
    cfg = whatsapp.load_config()
    if not whatsapp.verify_signature(cfg.app_secret, raw, request.headers.get("x-hub-signature-256")):
        raise HTTPException(status_code=403, detail="签名不对")
    try:
        payload = await request.json()
    except ValueError:
        return {"ok": True}
    touched: dict[int, OutreachThread] = {}
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            for st in value.get("statuses") or []:
                _apply_status(db, st)
            for m in value.get("messages") or []:
                thread = _store_reply(db, m)
                if thread is not None:
                    touched[thread.id] = thread
    db.commit()
    for thread in touched.values():
        await _after_reply(db, thread, sender, ai, notify)
    return {"ok": True}


def _apply_status(db: Session, st: dict) -> None:
    msg = db.scalars(select(OutreachMessage).where(OutreachMessage.wa_id == st.get("id"))).first()
    if msg is None:
        return
    status = st.get("status", "")
    order = ["", "sent", "delivered", "read"]
    if status == "failed":
        err = (st.get("errors") or [{}])[0]
        msg.status = "failed"
        msg.error = whatsapp.ERRORS.get(err.get("code")) or err.get("title") or "发送失败"
        thread = db.get(OutreachThread, msg.thread_id)
        if thread and not thread.last_reply_at:
            thread.status, thread.error = "failed", msg.error
    elif status in order and (msg.status not in order or order.index(status) > order.index(msg.status)):
        msg.status = status


def _store_reply(db: Session, m: dict) -> OutreachThread | None:
    wa_id, phone = m.get("id"), whatsapp.normalize_phone(m.get("from"))
    if not phone or (wa_id and db.scalars(select(OutreachMessage).where(OutreachMessage.wa_id == wa_id)).first()):
        return None
    # Messages from people we never wrote to are not kept.
    thread = db.scalars(select(OutreachThread).where(OutreachThread.phone == phone)
                        .order_by(OutreachThread.last_sent_at.desc(), OutreachThread.id.desc())).first()
    if thread is None:
        return None
    db.add(OutreachMessage(thread_id=thread.id, direction="in", kind="text", wa_id=wa_id,
                           body=_body_of(m)[:4000], status="received"))
    thread.status, thread.error, thread.last_reply_at = "replied", "", now_utc()
    return thread


async def _after_reply(db: Session, thread: OutreachThread, sender: Sender | None, ai: Parser,
                       notify: Callable | None) -> None:
    # The user approved these questions; the template only opened the chat.
    if thread.pending_text and sender is not None:
        try:
            wa_id = await sender.text(thread.phone, thread.pending_text)
            db.add(OutreachMessage(thread_id=thread.id, direction="out", kind="text", wa_id=wa_id or None,
                                   body=thread.pending_text, status="sent"))
            thread.pending_text = ""
        except whatsapp.WaError as exc:
            log.warning("follow-up questions not sent: %s", exc)
    replies = [m.body for m in db.scalars(select(OutreachMessage).where(
        OutreachMessage.thread_id == thread.id, OutreachMessage.direction == "in")
        .order_by(OutreachMessage.created_at, OutreachMessage.id))]
    rec = db.get(HomeListing, thread.listing_key)
    facts = None
    try:
        facts = await asyncio.wait_for(ai(_listing_line(rec, thread.name), thread.question_text, replies),
                                       timeout=parse.AI_TIMEOUT_S + 5)
    except Exception as exc:  # noqa: BLE001 - timeouts and any AI failure fall back to the rules
        log.warning("AI parse skipped: %s", exc.__class__.__name__)
    if facts:
        thread.facts, thread.parsed_by = parse.merge(thread.facts or {}, facts), "ai"
    else:
        thread.facts, thread.parsed_by = parse.merge(thread.facts or {}, parse.rule_parse(replies)), "rules"
    db.commit()
    if notify is not None:
        step = parse.next_step(thread.status, thread.facts, _aware(thread.last_sent_at), _aware(thread.last_reply_at))
        summary = (thread.facts or {}).get("summary") or (replies[-1] if replies else "")
        await notify(f"🏠 {thread.name or '房东'} 回复了：{summary}\n下一步：{step}")


# ---- settings page

class WhatsAppUpdate(BaseModel):
    token: str = Field(default="", max_length=600)
    phone_number_id: str = Field(default="", max_length=40)
    verify_token: str = Field(default="", max_length=120)
    app_secret: str = Field(default="", max_length=120)
    template: str = Field(default="", max_length=120)
    template_lang: str = Field(default="", max_length=12)
    template_params: int | None = Field(default=None, ge=0, le=2)
    admin_password: str = Field(default="", max_length=200)
    new_admin_password: str = Field(default="", max_length=200)


@router.get("/admin/integrations/outreach")
def outreach_settings(store: Store):
    cfg = whatsapp.load_config()
    key = parse.ai_key()
    return {"whatsapp": {"configured": cfg.ready, "phone_number_id": cfg.phone_number_id,
                         "token_hint": mask(cfg.token) if cfg.token else "",
                         "verify_token_set": bool(cfg.verify_token), "app_secret_set": bool(cfg.app_secret),
                         "template": cfg.template, "template_lang": cfg.template_lang,
                         "template_params": cfg.template_params},
            "ai": {"configured": bool(key), "hint": mask(key) if key else "", "model": parse.MODEL},
            "admin_password_set": store.admin_password_set()}


@router.put("/admin/integrations/whatsapp")
async def set_whatsapp(body: WhatsAppUpdate, store: Store):
    _verify(store, body.admin_password, body.new_admin_password)
    fields = {"token": body.token.strip(), "phone_number_id": body.phone_number_id.strip(),
              "verify_token": body.verify_token.strip(), "app_secret": body.app_secret.strip(),
              "template": body.template.strip(), "template_lang": body.template_lang.strip()}
    if body.template_params is not None:
        fields["template_params"] = str(body.template_params)
    if fields["phone_number_id"] and not fields["phone_number_id"].isdigit():
        raise HTTPException(status_code=400, detail="电话号码编号（Phone number ID）应该是一串数字")
    current = whatsapp.load_config()
    trial = whatsapp.WaConfig(token=fields["token"] or current.token,
                              phone_number_id=fields["phone_number_id"] or current.phone_number_id,
                              verify_token="", app_secret="", template="", template_lang="", template_params=0)
    check = None
    if fields["token"] or fields["phone_number_id"]:
        if not (trial.token and trial.phone_number_id):
            raise HTTPException(status_code=400, detail="访问令牌和电话号码编号要一起填")
        check = await whatsapp.check_number(trial)
        if check["ok"] is False:
            raise HTTPException(status_code=400, detail=f"Meta 不接受：{check['detail']}，没有保存")
    if body.new_admin_password:
        _set_password(store, body.new_admin_password)
    for name, value in fields.items():
        if value:
            store.set_key(whatsapp.KEYS[name], value)
    return {"saved": True, "check": check, **outreach_settings(store)}


class AiKeyUpdate(BaseModel):
    key: str = Field(min_length=20, max_length=300)
    admin_password: str = Field(default="", max_length=200)
    new_admin_password: str = Field(default="", max_length=200)


async def check_ai_key(key: str) -> dict:
    """Lists models with the key: free, and tells a wrong key apart from a network problem."""
    try:
        import anthropic
        client = anthropic.AsyncAnthropic(api_key=key, timeout=20, max_retries=0)
        await client.models.list(limit=1)
    except Exception as exc:  # noqa: BLE001
        name = exc.__class__.__name__
        if name in ("AuthenticationError", "PermissionDeniedError"):
            return {"ok": False, "detail": "Anthropic 不接受这个密钥"}
        return {"ok": None, "detail": "暂时连不上 Anthropic，先保存了"}
    return {"ok": True}


@router.put("/admin/integrations/anthropic")
async def set_ai_key(body: AiKeyUpdate, store: Store):
    _verify(store, body.admin_password, body.new_admin_password)
    key = body.key.strip()
    check = await check_ai_key(key)
    if check["ok"] is False:
        raise HTTPException(status_code=400, detail="Anthropic 不接受这个密钥，没有保存")
    if body.new_admin_password:
        _set_password(store, body.new_admin_password)
    store.set_key("anthropic", key)
    return {"saved": True, "hint": mask(key), "check": check}


class Clear(BaseModel):
    admin_password: str = Field(default="", max_length=200)
    what: str = Field(pattern=r"^(whatsapp|anthropic)$")


@router.post("/admin/integrations/outreach/delete")
def clear_outreach(body: Clear, store: Store):
    _verify(store, body.admin_password)
    names = list(whatsapp.KEYS.values()) if body.what == "whatsapp" else ["anthropic"]
    return {"deleted": [n for n in names if store.delete_key(n)]}
