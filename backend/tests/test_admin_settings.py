import pytest
from app import admin_settings
from app.core import secrets as sec
from app.core.secrets import SecretStore
from app.main import app


@pytest.fixture()
def admin(client, tmp_path, monkeypatch):
    store = SecretStore(tmp_path / "secrets.json")
    monkeypatch.setattr(sec, "_store", store)
    monkeypatch.setattr(sec.settings, "firecrawl_api_key", "")
    app.dependency_overrides[sec.get_secret_store] = lambda: store
    results = {"ok": True, "remaining_credits": 1234}

    async def fake_check(key):
        return {"ok": False, "detail": "rejected"} if key.startswith("fc-bad") else results
    monkeypatch.setattr(admin_settings, "check_firecrawl_key", fake_check)
    yield client, store


def test_first_save_sets_admin_password_and_hides_key(admin):
    client, store = admin
    r = client.get("/api/v1/admin/integrations").json()
    assert r["admin_password_set"] is False
    assert r["firecrawl"] == {"configured": False, "source": "none", "hint": ""}
    assert r["telegram"]["configured"] is False
    r = client.put("/api/v1/admin/integrations/firecrawl", json={"key": "fc-1234567890abcdef"})
    assert r.status_code == 400  # must choose a password first
    r = client.put("/api/v1/admin/integrations/firecrawl",
                   json={"key": "fc-1234567890abcdef", "new_admin_password": "s3cret-pass"})
    assert r.status_code == 200 and r.json()["check"]["remaining_credits"] == 1234
    status = client.get("/api/v1/admin/integrations").json()
    assert status["admin_password_set"] and status["firecrawl"]["source"] == "saved"
    assert "1234567890" not in str(status) and status["firecrawl"]["hint"] == "fc-…cdef"
    assert sec.firecrawl_key() == "fc-1234567890abcdef"
    assert (store.path.stat().st_mode & 0o777) == 0o600
    assert "s3cret-pass" not in store.path.read_text()


def test_changes_need_the_admin_password(admin):
    client, _ = admin
    client.put("/api/v1/admin/integrations/firecrawl", json={"key": "fc-1234567890abcdef", "new_admin_password": "s3cret-pass"})
    r = client.put("/api/v1/admin/integrations/firecrawl", json={"key": "fc-another-key-000", "admin_password": "wrong"})
    assert r.status_code == 403
    r = client.put("/api/v1/admin/integrations/firecrawl", json={"key": "fc-another-key-000", "admin_password": "s3cret-pass"})
    assert r.status_code == 200 and sec.firecrawl_key() == "fc-another-key-000"
    assert client.post("/api/v1/admin/integrations/firecrawl/delete", json={"admin_password": "nope"}).status_code == 403
    r = client.post("/api/v1/admin/integrations/firecrawl/delete", json={"admin_password": "s3cret-pass"})
    assert r.json() == {"deleted": True, "source": "none"}


def test_rejected_key_is_not_saved(admin):
    client, store = admin
    r = client.put("/api/v1/admin/integrations/firecrawl", json={"key": "fc-bad-key-0000000", "new_admin_password": "s3cret-pass"})
    assert r.status_code == 400 and store.get_key("firecrawl") == "" and not store.admin_password_set()


def test_short_password_refused(admin):
    client, _ = admin
    r = client.put("/api/v1/admin/integrations/firecrawl", json={"key": "fc-1234567890abcdef", "new_admin_password": "short"})
    assert r.status_code == 400


def test_lockout_after_repeated_misses(tmp_path):
    store = SecretStore(tmp_path / "s.json")
    store.set_admin_password("right-password")
    for _ in range(5):
        with pytest.raises(sec.AdminAuthError):
            store.check_admin("wrong")
    with pytest.raises(sec.AdminAuthError, match="太多次"):
        store.check_admin("right-password")


def test_env_password_wins_and_cannot_be_changed(tmp_path):
    store = SecretStore(tmp_path / "s.json", env_admin_password="from-env-123")
    assert store.admin_password_set()
    store.check_admin("from-env-123")
    with pytest.raises(sec.AdminAuthError):
        store.set_admin_password("another-pass")


def test_saved_key_used_by_stay_collection(admin):
    _, store = admin
    from app.stays import routes
    assert routes.make_caller() is None
    store.set_key("firecrawl", "fc-1234567890abcdef")
    assert routes.make_caller() is not None


def test_monthly_rent_hidden_by_default_and_switchable(admin):
    client, store = admin
    store.set_admin_password("correct-horse")
    assert client.get("/api/v1/admin/features").json() == {"rent": False}
    assert client.put("/api/v1/admin/features", json={"rent": True, "admin_password": "wrong"}).status_code == 403
    r = client.put("/api/v1/admin/features", json={"rent": True, "admin_password": "correct-horse"})
    assert r.json() == {"rent": True} and client.get("/api/v1/admin/features").json() == {"rent": True}
