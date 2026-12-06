from app.core import auth
from app.core import secrets as sec
from app.core.config import settings
from app.core.secrets import SecretStore


def test_token_signing_and_expiry():
    key = b"k" * 32
    t = auth.make_token(key, 1, now=1000)
    assert auth.valid_token(key, t, now=1001)
    assert not auth.valid_token(key, t, now=1000 + 86401)
    assert not auth.valid_token(b"x" * 32, t, now=1001)
    assert not auth.valid_token(key, t.replace(".", ".0"), now=1001)
    assert not auth.valid_token(key, "garbage", now=1001)


def test_site_login_gates_the_api(client, tmp_path, monkeypatch):
    store = SecretStore(tmp_path / "s.json", env_admin_password="right-pass-123")
    monkeypatch.setattr(sec, "_store", store)
    monkeypatch.setattr(settings, "site_login", True)

    assert client.get("/api/v1/health").status_code == 200
    assert client.get("/api/v1/homes/stats").status_code == 401
    assert client.get("/api/v1/auth/me").json() == {"required": True, "signed_in": False, "password_set": True}

    bad = client.post("/api/v1/auth/login", json={"password": "nope"})
    assert bad.status_code == 401 and bad.json()["detail"] == "密码不对"
    ok = client.post("/api/v1/auth/login", json={"password": "right-pass-123"}, headers={"x-forwarded-proto": "https"})
    assert ok.status_code == 204
    cookie = ok.headers["set-cookie"]
    assert "HttpOnly" in cookie and "Secure" in cookie and "SameSite=lax" in cookie
    client.cookies.clear()   # a Secure cookie is not sent over the test client's plain http
    plain = client.post("/api/v1/auth/login", json={"password": "right-pass-123"})
    assert "Secure" not in plain.headers["set-cookie"]
    assert client.get("/api/v1/homes/stats").status_code == 200
    assert client.get("/api/v1/auth/me").json()["signed_in"] is True

    client.post("/api/v1/auth/logout")
    client.cookies.clear()
    assert client.get("/api/v1/homes/stats").status_code == 401


def test_changing_password_signs_everyone_out(tmp_path):
    store = SecretStore(tmp_path / "s.json")
    store.set_admin_password("first-pass-1")
    token = auth.make_token(store.session_key(), 1)
    assert auth.valid_token(store.session_key(), token)
    store.set_admin_password("second-pass-2")
    assert not auth.valid_token(store.session_key(), token)


def test_login_off_by_default(client):
    assert client.get("/api/v1/auth/me").json()["required"] is False
