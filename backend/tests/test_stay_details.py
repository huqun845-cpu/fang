"""Fuller details through the official providers: planned within a budget, cached, never fetched twice."""
import asyncio
from datetime import UTC, date, datetime

import pytest
from app.main import app
from app.stays import details, favorites, routes
from app.stays.jobs import Job
from app.stays.models import Price, Stay, StayQuery

CI, CO = date(2026, 12, 8), date(2026, 12, 12)


def stay(lid, platform="booking", m=200, rating=9.0, night=300):
    return Stay(platform=platform, listing_id=lid, name=f"Unit {lid}", url=f"https://www.booking.com/hotel/my/u{lid}.html",
                lat=3.1, lon=101.7, station_m=m, rating=rating, reviews=50,
                prices={CO.isoformat(): Price(check_out=CO, nights=4, total=night * 4, per_night=night)})


STAYS = [stay("1:2"), stay("1:3"), stay("22", "agoda"), stay("9", "airbnb"), stay("5:2", m=2000), stay("6:2", rating=6)]


class FakeJobs:
    def get(self, jid):
        j = Job(id="j1", status="done", query=StayQuery(check_in=CI, check_outs=[CO]),
                started_at=datetime(2026, 12, 7, tzinfo=UTC))
        return j if jid == "j1" else None

    def stays(self, jid):
        return STAYS


@pytest.fixture()
def det(client, tmp_path, monkeypatch):
    monkeypatch.setattr(details.settings, "stays_data_dir", str(tmp_path))
    calls = []

    async def call(provider, capability, options):
        calls.append((provider, capability, options))
        if provider == "booking-com":
            return {"description": "Nice flat", "facilities": [{"name": "Free WiFi"}, {"name": "Pool"}],
                    "policies": {"checkin": "From 15:00", "checkout": "Until 12:00"}}
        return {"room_types": [{"name": "2BR", "bed_summary": "2 queen beds", "max_occupancy": 4,
                                "offers": [{"per_night_inclusive": 250, "total_inclusive": 1000, "currency": "MYR",
                                            "free_cancellation": True, "cancellation_title": "Free before Dec 1"}]}]}

    async def no_credits_check(key):
        return None
    monkeypatch.setattr("app.core.credits.remaining_credits", no_credits_check)
    app.dependency_overrides[routes.get_jobs] = lambda: FakeJobs()
    app.dependency_overrides[routes.get_caller] = lambda: call
    yield client, calls


def test_plan_puts_saved_first_and_skips_far_low_rated_and_airbnb(det, tmp_path):
    favorites.add(stay("22", "agoda"), CI.isoformat(), CO.isoformat())
    picked = details.plan(STAYS, ["agoda:22"], budget=300)
    assert [s.key for s in picked] == ["agoda:22", "booking:1:2"]  # one record per Booking property
    assert len(details.plan(STAYS, [], budget=5)) == 1


def test_run_needs_confirm_then_caches(det):
    client, calls = det
    body = {"job_id": "j1", "budget": 300}
    assert client.post("/api/v1/stays/details/plan", json=body).json()["credits"] == 10
    assert client.post("/api/v1/stays/details/run", json=body).status_code == 400
    r = client.post("/api/v1/stays/details/run", json={**body, "confirm": True})
    assert r.status_code == 202 and r.json()["count"] == 2
    asyncio.run(asyncio.sleep(0))  # TestClient runs the task on its own loop; wait for it below
    for _ in range(50):
        if client.get("/api/v1/stays/details/status").json()["status"] == "done":
            break
        asyncio.run(asyncio.sleep(0.02))
    st = client.get("/api/v1/stays/details/status").json()
    assert st["status"] == "done" and st["credits"] == 10
    got = client.get("/api/v1/stays/jobs/j1/details").json()
    assert got["booking:1:2"]["facilities"] == ["Free WiFi", "Pool"] and got["booking:1:3"]["checkin"] == "From 15:00"
    assert got["agoda:22"]["rooms"][0]["free_cancellation"] is True
    # nothing left to fetch: no second spend
    assert client.post("/api/v1/stays/details/plan", json=body).json()["count"] == 0
    assert len(calls) == 2
