"""Chinese titles for short stays: translated once, then read from the cache."""
import pytest
from app.core import secrets as sec
from app.core.secrets import SecretStore
from app.main import app
from app.stays import routes


@pytest.fixture()
def tr(client, tmp_path, monkeypatch):
    monkeypatch.setattr(routes.settings, "stays_data_dir", str(tmp_path))
    store = SecretStore(tmp_path / "secrets.json")
    monkeypatch.setattr(sec, "_store", store)
    calls: list[list[str]] = []

    async def asker(texts, key):
        calls.append(texts)
        return {i: f"中文{i}" for i in range(len(texts))}
    app.dependency_overrides[routes.get_title_asker] = lambda: asker
    yield client, calls, store


def test_titles_translate_once(tr):
    client, calls, _ = tr
    r = client.post("/api/v1/stays/translate", json={"texts": ["Cozy 2BR KLCC", "Rumah 3 bilik", "Cozy 2BR KLCC"]}).json()
    assert r["ai"] and r["zh"] == {"Cozy 2BR KLCC": "中文0", "Rumah 3 bilik": "中文1"}
    r = client.post("/api/v1/stays/translate", json={"texts": ["Cozy 2BR KLCC", "New One"]}).json()
    assert calls[1] == ["New One"] and r["zh"]["Cozy 2BR KLCC"] == "中文0"


def test_no_key_means_no_translation(tr):
    client, calls, _ = tr
    app.dependency_overrides.pop(routes.get_title_asker)
    r = client.post("/api/v1/stays/translate", json={"texts": ["Cozy 2BR KLCC"]}).json()
    assert r == {"ai": False, "zh": {}} and calls == []


def test_jobs_list_ignores_the_cache_folder(tr):
    client, *_ = tr
    client.post("/api/v1/stays/translate", json={"texts": ["x"]})
    assert client.get("/api/v1/stays/jobs").status_code == 200
