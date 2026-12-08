import asyncio
from datetime import UTC, date, datetime, timedelta

import pytest
from app.core import secrets as sec
from app.core.secrets import SecretStore
from app.db import Base
from app.main import app
from app.stays import notify, routes
from app.stays.jobs import Job, JobStore
from app.stays.models import Price, Stay, StayQuery
from app.stays.schedule import ScheduleStore
from app.stays.tracking import format_message, process_run
from app.stays.tracking_models import StayAlert, StayListingRecord, StaySnapshot, StayWatch
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

CI, CO = date(2026, 12, 8), date(2026, 12, 12)


@pytest.fixture()
def sessions():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine, expire_on_commit=False)


def stay(lid, night, platform="airbnb", beds=2, station_m=300):
    return Stay(platform=platform, listing_id=str(lid), name=f"Unit {lid}", url=f"https://x.test/{lid}",
                lat=3.15, lon=101.71, bedrooms=beds, station="Bukit Bintang", station_line="MRT",
                station_m=station_m, rating=9.0, photos=["https://x.test/p.jpg"],
                prices={CO.isoformat(): Price(check_out=CO, nights=4, total=night * 4, per_night=night)})


def job(jid, minutes, found=None):
    q = StayQuery(check_in=CI, check_outs=[CO], bedrooms=[2, 3, 4])
    t = datetime(2026, 12, 7, tzinfo=UTC) + timedelta(minutes=minutes)
    j = Job(id=jid, status="done", query=q, started_at=t, finished_at=t)
    j.progress.found = found or {"airbnb": 3, "booking": 3}
    return j


def add_watch(sessions, **kw):
    base = {"name": "KL 2房", "check_in": CI, "check_outs": [CO.isoformat()], "bedrooms": [2],
            "platforms": [], "max_station_m": 800, "notify_gone": True}
    base.update(kw)
    with sessions() as db:
        w = StayWatch(**base)
        db.add(w)
        db.commit()
        return w.id


def run(sessions, j, stays, sent=None):
    async def send(text):
        sent.append(text)
        return ""
    return asyncio.run(process_run(sessions, j, stays, send if sent is not None else None))


def test_first_run_is_baseline_then_drop_new_and_gone(sessions):
    add_watch(sessions)
    msgs: list[str] = []
    assert run(sessions, job("j1", 0), [stay(1, 300), stay(2, 250), stay(3, 200)], msgs) == []
    alerts = run(sessions, job("j2", 60), [stay(1, 270), stay(2, 249), stay(4, 220)], msgs)
    kinds = sorted((a.kind, a.key) for a in alerts)
    assert kinds == [("drop", "airbnb:1"), ("gone", "airbnb:3"), ("new", "airbnb:4")]
    assert len(msgs) == 1 and "降价" in msgs[0] and "RM 300 → <b>RM 270</b>" in msgs[0]
    with sessions() as db:
        assert db.scalars(select(StayAlert)).all() and all(a.sent for a in db.scalars(select(StayAlert)))
        assert len(db.scalars(select(StaySnapshot)).all()) == 6


def test_watch_filters_apply(sessions):
    add_watch(sessions, max_per_night=260)
    run(sessions, job("j1", 0), [stay(1, 300), stay(5, 240, beds=3)])
    alerts = run(sessions, job("j2", 60), [stay(1, 250), stay(5, 200, beds=3), stay(6, 230, station_m=2000)])
    # 1 dropped under the cap; 5 has 3 bedrooms and 6 is too far from a station
    assert [(a.kind, a.key) for a in alerts] == [("drop", "airbnb:1")]


def test_failed_platform_does_not_report_gone(sessions):
    add_watch(sessions)
    run(sessions, job("j1", 0), [stay(1, 300, platform="booking"), stay(2, 300)])
    alerts = run(sessions, job("j2", 60, found={"airbnb": 1, "booking": 0}), [stay(2, 300)])
    assert alerts == []


def test_drop_threshold(sessions):
    add_watch(sessions, drop_pct=10, notify_new=False)
    run(sessions, job("j1", 0), [stay(1, 300)])
    assert run(sessions, job("j2", 60), [stay(1, 280)]) == []
    assert [a.kind for a in run(sessions, job("j3", 120), [stay(1, 250)])] == ["drop"]


def test_message_caps_items_and_escapes():
    w = StayWatch(name="<b>x</b>", check_in=CI, check_outs=[CO.isoformat()])
    alerts = [StayAlert(watch_id="w", job_id="j", kind="new", key=f"airbnb:{i}", check_out=CO, new_per_night=100 + i)
              for i in range(13)]
    recs = {f"airbnb:{i}": StayListingRecord(key=f"airbnb:{i}", platform="airbnb", listing_id=str(i),
                                             name="A & B", url="https://x.test", bedrooms=2, station="KLCC",
                                             station_m=100) for i in range(13)}
    text = format_message(w, alerts, recs, CI)
    assert "&lt;b&gt;x&lt;/b&gt;" in text and "A &amp; B" in text and "还有 3 条" in text


def test_jobstore_runs_tracking_hook(sessions, tmp_path):
    seen = []

    async def hook(j, stays):
        seen.append((j.id, len(stays)))
        return [1, 2]

    async def go():
        store = JobStore(tmp_path, on_finish=hook)

        async def fake_call(provider, capability, options):
            return {"results": [], "next_offset": None}
        j = store.start(StayQuery(check_in=CI, check_outs=[CO], platforms=["booking"]), fake_call)
        await asyncio.gather(*store.tasks)
        return store.get(j.id)
    j = asyncio.run(go())
    assert seen and "2 alerts raised" in j.progress.log


@pytest.fixture()
def api(client, tmp_path, sessions, monkeypatch):
    from app.db import get_db
    secret = SecretStore(tmp_path / "secrets.json")
    monkeypatch.setattr(sec, "_store", secret)
    app.dependency_overrides[sec.get_secret_store] = lambda: secret
    app.dependency_overrides[routes.get_schedules] = lambda: ScheduleStore(tmp_path)

    def db():
        s = sessions()
        try:
            yield s
        finally:
            s.close()
    app.dependency_overrides[get_db] = db
    yield client, sessions, secret, tmp_path


def test_watch_api_creates_schedule_and_lists_alerts(api):
    client, sessions, _, tmp_path = api
    r = client.post("/api/v1/stays/watches", json={"name": "KL", "check_in": "2026-12-08",
                                                   "check_outs": ["2026-12-12"], "bedrooms": [2]})
    assert r.status_code == 201 and r.json()["scheduled"]
    assert len(ScheduleStore(tmp_path).items) == 1
    client.post("/api/v1/stays/watches", json={"check_in": "2026-12-08", "check_outs": ["2026-12-12"]})
    assert len(ScheduleStore(tmp_path).items) == 1   # same dates, no second schedule
    run(sessions, job("j1", 0), [stay(1, 300)])
    run(sessions, job("j2", 60), [stay(1, 200)])
    alerts = client.get("/api/v1/stays/alerts").json()
    assert alerts and alerts[0]["name"] == "Unit 1" and alerts[0]["station"] == "Bukit Bintang"
    hist = client.get("/api/v1/stays/history", params={"platform": "airbnb", "listing_id": "1",
                                                       "check_in": "2026-12-08", "check_out": "2026-12-12"}).json()
    assert [h["per_night"] for h in hist] == [300, 200]
    cal = client.get("/api/v1/stays/calendar").json()
    assert len(cal) == 1 and cal[0]["job_id"] == "j2" and cal[0]["min_per_night"] == 200 and cal[0]["nights"] == 4
    mine = client.get("/api/v1/stays/calendar", params={"platform": "airbnb", "listing_id": "1"}).json()
    assert mine[0]["min_per_night"] == 200
    assert client.get("/api/v1/stays/calendar", params={"platform": "airbnb", "listing_id": "9"}).json() == []
    wid = r.json()["id"]
    assert client.delete(f"/api/v1/stays/watches/{wid}").status_code == 204
    assert client.delete(f"/api/v1/stays/watches/{wid}").status_code == 404


def test_telegram_setup_finds_chat_and_tests(api, monkeypatch):
    client, _, _, _ = api
    calls = []

    async def fake_call(token, method, payload=None):
        calls.append(method)
        if method == "getMe":
            return {"ok": True, "result": {"username": "kl_stay_bot"}}
        if method == "getUpdates":
            return {"ok": True, "result": [{"message": {"chat": {"id": 42}}}]}
        return {"ok": True}
    monkeypatch.setattr(notify, "telegram_call", fake_call)
    r = client.put("/api/v1/admin/integrations/telegram",
                   json={"bot_token": "123456:ABCDEFGHIJKLMNOPQRSTUVWXYZ", "new_admin_password": "s3cret-pass"})
    assert r.status_code == 200 and r.json()["chat_id"] == "42"
    assert client.get("/api/v1/admin/integrations").json()["telegram"]["configured"]
    assert client.post("/api/v1/admin/integrations/telegram/test", json={"admin_password": "bad"}).status_code == 403
    assert client.post("/api/v1/admin/integrations/telegram/test", json={"admin_password": "s3cret-pass"}).json() == {"sent": True}
    assert calls[-1] == "sendMessage"


def test_telegram_needs_a_message_first(api, monkeypatch):
    client, _, _, _ = api

    async def fake_call(token, method, payload=None):
        return {"ok": True, "result": {"username": "kl_stay_bot"} if method == "getMe" else []}
    monkeypatch.setattr(notify, "telegram_call", fake_call)
    r = client.put("/api/v1/admin/integrations/telegram",
                   json={"bot_token": "123456:ABCDEFGHIJKLMNOPQRSTUVWXYZ", "new_admin_password": "s3cret-pass"})
    assert r.status_code == 400 and "@kl_stay_bot" in r.json()["detail"]


def test_saved_stays_alert_on_drop_and_gone(sessions, tmp_path, monkeypatch):
    from app.stays import favorites
    monkeypatch.setattr(favorites.settings, "stays_data_dir", str(tmp_path))
    favorites.add(stay(1, 300), CI.isoformat(), CO.isoformat())
    favorites.add(stay(2, 300), CI.isoformat(), CO.isoformat())
    sent: list[str] = []
    alerts = run(sessions, job("b", 10), [stay(1, 280)], sent)
    kinds = sorted((a.kind, a.key) for a in alerts if a.watch_id == "favorites")
    assert kinds == [("drop", "airbnb:1"), ("gone", "airbnb:2")]
    assert any("收藏的房源" in m for m in sent)
    saved = {f["id"]: f for f in favorites.load()}
    assert saved["airbnb:1"]["last_per_night"] == 280 and saved["airbnb:2"]["gone"]
    # the same price again raises nothing, and "gone" is not repeated
    assert not [a for a in run(sessions, job("c", 20), [stay(1, 280)]) if a.watch_id == "favorites"]


def test_favorites_api(api, tmp_path, monkeypatch):
    from app.stays import favorites
    client = api[0]
    monkeypatch.setattr(favorites.settings, "stays_data_dir", str(tmp_path))

    class FakeJobs:
        def get(self, jid):
            return job("j1", 0) if jid == "j1" else None

        def stays(self, jid):
            return [stay(7, 250)]
    app.dependency_overrides[routes.get_jobs] = lambda: FakeJobs()
    assert client.get("/api/v1/stays/favorites").json() == []
    body = {"job_id": "j1", "platform": "airbnb", "listing_id": "7", "check_out": CO.isoformat()}
    r = client.post("/api/v1/stays/favorites", json=body)
    assert r.status_code == 201 and r.json()["saved_per_night"] == 250
    assert client.post("/api/v1/stays/favorites", json={**body, "listing_id": "x"}).status_code == 404
    assert client.patch("/api/v1/stays/favorites/airbnb:7", json={"note": "周六看"}).json()["note"] == "周六看"
    f = client.patch("/api/v1/stays/favorites/airbnb:7", json={"status": "liked", "score": 4}).json()
    assert f["status"] == "liked" and f["score"] == 4 and f["note"] == "周六看"
    assert client.delete("/api/v1/stays/favorites/airbnb:7").status_code == 204
    assert client.get("/api/v1/stays/favorites").json() == []
