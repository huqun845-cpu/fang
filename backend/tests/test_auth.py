from app.core import auth
from app.core import secrets as sec
from app.core.secrets import SecretStore
from app.main import app


def test_token_signing_and_expiry():
    key = b"k" * 32
    t = auth.make_token(key, 1, now=1000)
    assert auth.valid_token(key, t, now=1001)
    assert not auth.valid_token(key, t, now=1000 + 86401)
    assert not auth.valid_token(b"x" * 32, t, now=1001)
    assert not auth.valid_token(key, t.replace(".", ".0"), now=1001)
    assert not auth.valid_token(key, "garbage", now=1001)


def _store(tmp_path, monkeypatch):
    store = SecretStore(tmp_path / "s.json", env_admin_password="admin-pass-123")
    monkeypatch.setattr(sec, "_store", store)
    app.dependency_overrides[sec.get_secret_store] = lambda: store
    return store


def test_login_is_off_by_default_with_admin_123456(client, tmp_path, monkeypatch):
    _store(tmp_path, monkeypatch)
    assert client.get("/api/v1/auth/me").json() == {"required": False, "signed_in": True}
    assert client.get("/api/v1/homes/stats").status_code == 200
    assert client.get("/api/v1/admin/login").json() == {"enabled": False, "username": "admin",
                                                       "default_password": True}


def test_turning_login_on_gates_the_api(client, tmp_path, monkeypatch):
    _store(tmp_path, monkeypatch)
    assert client.put("/api/v1/admin/login", json={"admin_password": "wrong", "enabled": True}).status_code == 403
    assert client.put("/api/v1/admin/login", json={"admin_password": "admin-pass-123", "enabled": True}).json()["enabled"]

    assert client.get("/api/v1/health").status_code == 200
    assert client.get("/api/v1/homes/stats").status_code == 401
    assert client.get("/api/v1/admin/login").status_code == 401
    bad = client.post("/api/v1/auth/login", json={"username": "admin", "password": "nope"})
    assert bad.status_code == 401 and bad.json()["detail"] == "账号或密码不对"
    secure = client.post("/api/v1/auth/login", json={"username": "admin", "password": "123456"},
                         headers={"x-forwarded-proto": "https"})
    cookie = secure.headers["set-cookie"]
    assert secure.status_code == 204 and "HttpOnly" in cookie and "Secure" in cookie and "SameSite=lax" in cookie
    client.cookies.clear()   # a Secure cookie is not sent over the test client's plain http
    assert client.post("/api/v1/auth/login", json={"username": "admin", "password": "123456"}).status_code == 204
    assert client.get("/api/v1/homes/stats").status_code == 200

    changed = client.put("/api/v1/admin/login", json={"admin_password": "admin-pass-123", "username": "dad",
                                                      "new_password": "better-pass"}).json()
    assert changed == {"enabled": True, "username": "dad", "default_password": False}
    assert client.get("/api/v1/homes/stats").status_code == 401   # changing the login signs everyone out
    assert client.post("/api/v1/auth/login", json={"username": "admin", "password": "123456"}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"username": "dad", "password": "better-pass"}).status_code == 204
    assert client.get("/api/v1/homes/stats").status_code == 200
    client.post("/api/v1/auth/logout")
    client.cookies.clear()
    assert client.get("/api/v1/homes/stats").status_code == 401


def test_repeated_wrong_logins_lock_briefly(tmp_path):
    store = SecretStore(tmp_path / "s.json")
    for _ in range(sec.MAX_FAILURES):
        try:
            store.check_login("admin", "x")
        except sec.AdminAuthError:
            pass
    try:
        store.check_login("admin", "123456")
        raise AssertionError("should be locked")
    except sec.AdminAuthError as exc:
        assert "Too many" in str(exc)
