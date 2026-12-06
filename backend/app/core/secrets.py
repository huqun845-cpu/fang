"""API keys set from the admin page, kept on the server and never sent back out.

The admin password protects changes. It comes from ADMIN_PASSWORD, or is chosen on first use
when that is not set. Saved keys take priority over the FIRECRAWL_API_KEY environment variable.
"""
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from pathlib import Path

from app.core.config import settings

PBKDF2_ROUNDS = 240_000
MAX_FAILURES = 5
LOCK_SECONDS = 60


class AdminAuthError(PermissionError):
    pass


def _hash(password: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ROUNDS).hex()


class SecretStore:
    def __init__(self, path: Path, env_admin_password: str = ""):
        self.path = path
        self.env_admin_password = env_admin_password
        self._lock = threading.Lock()
        self._failures = 0
        self._locked_until = 0.0

    def _read(self) -> dict:
        if not self.path.exists():
            return {}
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except ValueError:
            return {}

    def _write(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f)
        tmp.replace(self.path)

    # ---- admin password

    def admin_password_set(self) -> bool:
        return bool(self.env_admin_password) or "admin" in self._read()

    def check_admin(self, password: str) -> None:
        """Raise AdminAuthError unless the password is right. Locks briefly after repeated misses."""
        if time.monotonic() < self._locked_until:
            raise AdminAuthError("Too many wrong passwords. Try again in a minute.")
        ok = False
        if self.env_admin_password:
            ok = hmac.compare_digest(password.encode(), self.env_admin_password.encode())
        else:
            stored = self._read().get("admin")
            if stored:
                ok = hmac.compare_digest(_hash(password, bytes.fromhex(stored["salt"])), stored["hash"])
        if not ok:
            self._failures += 1
            if self._failures >= MAX_FAILURES:
                self._failures, self._locked_until = 0, time.monotonic() + LOCK_SECONDS
            raise AdminAuthError("Wrong admin password")
        self._failures = 0

    def set_admin_password(self, new_password: str) -> None:
        if self.env_admin_password:
            raise AdminAuthError("The admin password is set by ADMIN_PASSWORD on the server")
        if len(new_password) < 8:
            raise ValueError("The admin password needs at least 8 characters")
        salt = secrets.token_bytes(16)
        with self._lock:
            data = self._read()
            data["admin"] = {"salt": salt.hex(), "hash": _hash(new_password, salt)}
            self._write(data)

    def session_key(self) -> bytes:
        """Signs login cookies. Random per server, and tied to the current admin password, so
        changing the password signs everyone out."""
        with self._lock:
            data = self._read()
            if "session_secret" not in data:
                data["session_secret"] = secrets.token_hex(32)
                self._write(data)
        stored = (data.get("admin") or {}).get("hash", "")
        pw = hashlib.sha256((self.env_admin_password or stored).encode()).hexdigest()
        return hashlib.sha256(f"{data['session_secret']}:{pw}".encode()).digest()

    # ---- keys

    def get_key(self, name: str) -> str:
        return (self._read().get("keys") or {}).get(name, "")

    def set_key(self, name: str, value: str) -> None:
        with self._lock:
            data = self._read()
            data.setdefault("keys", {})[name] = value
            self._write(data)

    def delete_key(self, name: str) -> bool:
        with self._lock:
            data = self._read()
            if name not in (data.get("keys") or {}):
                return False
            del data["keys"][name]
            self._write(data)
            return True


_store: SecretStore | None = None


def get_secret_store() -> SecretStore:
    global _store
    if _store is None:
        _store = SecretStore(Path(settings.secrets_file), settings.admin_password)
    return _store


def firecrawl_key() -> str:
    """The key the collectors use: the one saved from the admin page, else the environment."""
    return get_secret_store().get_key("firecrawl") or settings.firecrawl_api_key


def key_source() -> str:
    if get_secret_store().get_key("firecrawl"):
        return "saved"
    return "env" if settings.firecrawl_api_key else "none"


def mask(key: str) -> str:
    return f"{key[:3]}…{key[-4:]}" if len(key) > 10 else "set"
