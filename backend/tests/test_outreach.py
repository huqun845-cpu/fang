"""WhatsApp landlord inquiries: confirmation, sending through a fake sender, webhook replies, AI/rules."""
import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta

import pytest
from app.core import secrets as sec
from app.core.secrets import SecretStore
from app.homes.models import HomeListing
from app.main import app
from app.outreach import parse, routes, whatsapp
from app.outreach.models import OutreachThread

SECRET = "app-secret-123"


class FakeSender:
    def __init__(self, params=2):
        self.cfg = whatsapp.WaConfig("tok", "123", "verify-me", SECRET, "fang_inquiry", "zh_CN", params)
        self.sent: list[tuple] = []
        self.fail: whatsapp.WaError | None = None

    async def template(self, to, params):
        if self.fail:
            raise self.fail
        self.sent.append(("template", to, params))
        return f"wamid.T{len(self.sent)}"

    async def text(self, to, body):
        self.sent.append(("text", to, body))
        return f"wamid.X{len(self.sent)}"


@pytest.fixture()
def wa(client, session_factory, tmp_path, monkeypatch):
    store = SecretStore(tmp_path / "secrets.json")
    store.set_admin_password("admin-pass-1")
    for name, value in {"wa_token": "tok", "wa_phone_number_id": "123", "wa_verify_token": "verify-me",
                        "wa_app_secret": SECRET, "wa_template": "fang_inquiry"}.items():
        store.set_key(name, value)
    monkeypatch.setattr(sec, "_store", store)
    app.dependency_overrides[sec.get_secret_store] = lambda: store
    sender = FakeSender()
    app.dependency_overrides[routes.get_sender] = lambda: sender
    notes: list[str] = []

    async def notify(text):
        notes.append(text)
        return ""
    app.dependency_overrides[routes.get_notifier] = lambda: notify
    ai_answer: dict = {}

    async def fake_ai(listing, questions, replies):
        return ai_answer.get("facts")
    app.dependency_overrides[routes.get_ai_parser] = lambda: fake_ai
    monkeypatch.setattr(routes, "SEND_GAP_S", 0)
    with session_factory() as db:
        base = {"source": "PropertyGuru", "city": "kl", "deal": "rent", "price": 2000, "first_price": 2000,
                "lowest_price": 2000, "bedrooms": 2}
        db.add(HomeListing(key="https://pg.my/a", url="https://pg.my/a", name="Tower A", phone="+60123456789", **base))
        db.add(HomeListing(key="https://pg.my/b", url="https://pg.my/b", name="Tower B", phone=None, **base))
        db.commit()
    yield client, sender, notes, ai_answer, session_factory


def _send(client, keys, **kw):
    body = {"confirm": True, "admin_password": "admin-pass-1",
            "items": [{"key": k, "text": "您好，还在吗？\n1. 押金多少？"} for k in keys], **kw}
    return client.post("/api/v1/outreach/send", json=body)


def _hook(client, payload, secret=SECRET):
    raw = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return client.post("/api/v1/outreach/webhook", content=raw,
                       headers={"content-type": "application/json", "x-hub-signature-256": sig})


def _reply(text, wa_id="wamid.IN1", phone="60123456789"):
    return {"entry": [{"changes": [{"value": {"messages": [
        {"from": phone, "id": wa_id, "type": "text", "text": {"body": text}}]}}]}]}


def test_nothing_goes_out_without_confirmation_and_password(wa):
    client, sender, *_ = wa
    assert _send(client, ["https://pg.my/a"], confirm=False).status_code == 400
    assert _send(client, ["https://pg.my/a"], admin_password="wrong").status_code == 403
    assert sender.sent == []


def test_send_uses_template_and_skips_listings_without_phone(wa):
    client, sender, *_ = wa
    r = _send(client, ["https://pg.my/a", "https://pg.my/b"]).json()
    assert r["sent"] == 1
    assert [x["ok"] for x in r["results"]] == [True, False]
    kind, to, params = sender.sent[0]
    assert kind == "template" and to == "60123456789"
    assert params[0] == "Tower A 2房 RM2,000/月"
    # the same listing is not asked twice in a week
    again = _send(client, ["https://pg.my/a"]).json()
    assert again["sent"] == 0 and again["results"][0]["skipped"]
    assert len(sender.sent) == 1


def test_reply_is_read_into_facts_with_next_step_and_reminder(wa):
    client, _sender, notes, ai_answer, _ = wa
    _send(client, ["https://pg.my/a"])
    assert _hook(client, _reply("Still available. Deposit 2+1. Can view tomorrow 3pm")).status_code == 200
    t = client.get("/api/v1/outreach/threads").json()[0]
    assert t["status"] == "replied" and t["parsed_by"] == "rules"
    assert t["facts"]["available"] is True and t["facts"]["deposit"].startswith("2+1")
    assert t["facts"]["viewing_ok"] is True and "tomorrow" in t["facts"]["viewing_times"]
    assert t["next_step"].startswith("约看房")
    assert [m["direction"] for m in t["messages"]] == ["out", "in"]
    assert notes and "下一步" in notes[0]
    # a repeated delivery of the same message is ignored
    _hook(client, _reply("Still available. Deposit 2+1. Can view tomorrow 3pm"))
    assert len(client.get("/api/v1/outreach/threads").json()[0]["messages"]) == 2
    # AI facts win when a key is set
    ai_answer["facts"] = {"available": False, "summary": "已经租出"}
    _hook(client, _reply("sorry already rented", wa_id="wamid.IN2"))
    t = client.get("/api/v1/outreach/threads").json()[0]
    assert t["parsed_by"] == "ai" and t["facts"]["available"] is False
    assert t["next_step"].startswith("房东说已经租出")


def test_questions_follow_the_template_once_they_reply(wa):
    client, sender, *_ = wa
    sender.cfg.template_params = 1  # template carries only the listing
    _send(client, ["https://pg.my/a"])
    assert client.get("/api/v1/outreach/threads").json()[0]["waiting_questions"]
    _hook(client, _reply("hi"))
    assert sender.sent[-1][0] == "text" and "押金" in sender.sent[-1][2]
    assert not client.get("/api/v1/outreach/threads").json()[0]["waiting_questions"]
    # inside the 24 hour window the next listing from the same advertiser goes as plain text
    _send(client, ["https://pg.my/a"], resend=True)
    assert sender.sent[-1][0] == "text"


def test_webhook_rejects_bad_signature_and_unknown_senders(wa):
    client, *_ = wa
    assert _hook(client, _reply("hi"), secret="wrong").status_code == 403
    assert _hook(client, _reply("hi", phone="60199999999")).status_code == 200
    assert client.get("/api/v1/outreach/threads").json() == []


def test_webhook_verification(wa):
    client, *_ = wa
    q = {"hub.mode": "subscribe", "hub.verify_token": "verify-me", "hub.challenge": "42"}
    r = client.get("/api/v1/outreach/webhook", params=q)
    assert r.status_code == 200 and r.text == "42"
    assert client.get("/api/v1/outreach/webhook", params={**q, "hub.verify_token": "x"}).status_code == 403


def test_failed_send_and_delivery_status(wa):
    client, sender, *_ = wa
    sender.fail = whatsapp.WaError(whatsapp.ERRORS[132001], 132001)
    r = _send(client, ["https://pg.my/a"]).json()
    assert r["sent"] == 0 and "模板" in r["results"][0]["detail"]
    t = client.get("/api/v1/outreach/threads").json()[0]
    assert t["status"] == "failed" and t["next_step"].startswith("没发出去")
    sender.fail = None
    _send(client, ["https://pg.my/a"])  # a failed attempt does not block a retry
    _hook(client, {"entry": [{"changes": [{"value": {"statuses": [{"id": "wamid.T1", "status": "read"}]}}]}]})
    latest = client.get("/api/v1/outreach/threads").json()[0]
    assert latest["messages"][0]["status"] == "read"


def test_webhook_path_is_open_when_login_is_on(wa):
    client, *_ = wa
    sec._store.set_login(enabled=True)
    assert client.get("/api/v1/outreach/threads").status_code == 401
    q = {"hub.mode": "subscribe", "hub.verify_token": "verify-me", "hub.challenge": "7"}
    assert client.get("/api/v1/outreach/webhook", params=q).status_code == 200


def test_settings_hide_secrets(wa, monkeypatch):
    client, *_ = wa

    async def ok(cfg):
        return {"ok": True, "display_phone": "+60 12-345 6789", "name": "Me", "quality": "GREEN"}
    monkeypatch.setattr(whatsapp, "check_number", ok)
    r = client.put("/api/v1/admin/integrations/whatsapp",
                   json={"token": "EAAG-secret-token-xyz", "phone_number_id": "987654", "template_params": 1,
                         "admin_password": "admin-pass-1"})
    assert r.status_code == 200 and r.json()["check"]["ok"]
    s = client.get("/api/v1/admin/integrations/outreach").json()
    assert "EAAG-secret-token-xyz" not in json.dumps(s) and s["whatsapp"]["template_params"] == 1
    assert client.put("/api/v1/admin/integrations/whatsapp",
                      json={"phone_number_id": "abc", "admin_password": "admin-pass-1"}).status_code == 400


def test_rules_and_next_steps():
    f = parse.rule_parse(["Sudah disewa, sorry"])
    assert f["available"] is False
    f = parse.rule_parse(["还在，押金2+1，周六可以看"])
    assert f["available"] is True and f["deposit"].startswith("2+1") and f["viewing_ok"]
    sent = datetime.now(UTC) - timedelta(hours=50)
    assert parse.next_step("sent", {}, sent, None).startswith("房东两天没回")
    assert parse.next_step("replied", {"available": True}, sent, sent).startswith("追问押金")
    assert whatsapp.normalize_phone("012-345 6789") == "60123456789"
    assert whatsapp.normalize_phone("03-2345 6789") is None  # landline
    assert "\n" not in whatsapp.one_line("a\nb\n\nc")


def test_threads_survive_a_listing_gone(wa):
    client, _, _, _, factory = wa
    _send(client, ["https://pg.my/a"])
    with factory() as db:
        db.delete(db.get(HomeListing, "https://pg.my/a"))
        db.commit()
        assert db.query(OutreachThread).count() == 1
    assert client.get("/api/v1/outreach/threads").status_code == 200


def test_ai_parse_request_shape(monkeypatch):
    """The real SDK call, against a fake API: checks the request and reading the JSON answer."""
    import anthropic
    import httpx2 as httpx  # the anthropic SDK 1.x uses httpx2
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        seen["beta"] = request.headers.get("anthropic-beta", "")
        facts = {k: None for k in parse.FIELDS} | {"deposit": "2+1", "summary": "还在"}
        return httpx.Response(200, json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": parse.MODEL,
            "content": [{"type": "text", "text": json.dumps(facts)}], "stop_reason": "end_turn",
            "stop_sequence": None, "usage": {"input_tokens": 10, "output_tokens": 10}})
    real = anthropic.AsyncAnthropic
    monkeypatch.setattr(anthropic, "AsyncAnthropic", lambda **kw: real(
        **kw, http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler))))
    import asyncio
    out = asyncio.run(parse.ai_parse("Tower A", "押金多少？", ["2+1 ok"], key="sk-ant-test"))
    assert out["deposit"] == "2+1"
    assert seen["body"]["model"] == "claude-opus-5-5" and seen["body"]["fallbacks"] == "default"
    assert seen["body"]["output_config"]["format"]["type"] == "json_schema"
    assert "server-side-fallback-2026-07-01" in seen["beta"]
    assert asyncio.run(parse.ai_parse("x", "", [], key="k")) is None
