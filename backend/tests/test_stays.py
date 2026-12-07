import asyncio
from datetime import UTC, date, datetime, timedelta

import pytest
from app.main import app
from app.stays import routes
from app.stays.alexandria import AlexandriaError, CallStats, budgeted
from app.stays.jobs import JobProgress, JobStore, collect
from app.stays.merge import add_stations, filter_stays, group_same_building, merge_dates
from app.stays.models import AREAS, StayQuery
from app.stays.platforms import (
    airbnb_stay,
    bedrooms_from_text,
    booking_stay,
    collect_agoda,
    collect_airbnb,
    collect_booking,
    split_bounds,
)
from app.stays.schedule import ScheduleCreate, ScheduleStore

CI, CO = date(2026, 12, 8), date(2026, 12, 12)
KL = AREAS["kuala-lumpur"]


def booking_row(hid, unit="Two-Bedroom Apartment", total=1600.0, lat=3.1586, lon=101.7040,
                name="Platinum Suites KLCC"):
    return {"hotel_id": hid, "name": name, "latitude": lat, "longitude": lon,
            "price_including_excluded_charges": {"amount": total}, "page_name": f"p{hid}",
            "url": f"https://www.booking.com/hotel/my/p{hid}.html", "review_score": 8.8,
            "review_count": 120, "photo_url": "https://cf.bstatic.com/x/square600/1.webp",
            "recommended_units": [{"room_name": unit, "quantity": 1}], "free_cancellation": True,
            "discounts": [{"name": "Late Escape Deal"}], "address": "Jalan Sultan Ismail"}


def airbnb_row(lid, details=("3 katil", "2 bilik tidur", "1 bilik mandi"), total=1200,
               lat=3.1587, lon=101.7041, title="Cozy 2BR @ Platinum Suites"):
    return {"listing_id": str(lid), "title": title, "link": f"https://www.airbnb.com.my/rooms/{lid}?x=1",
            "rating": 4.9, "badges": ["Superhost"], "extracted_price": total, "details": list(details),
            "bedrooms": 3, "beds": 2, "gps_coordinates": {"latitude": lat, "longitude": lon},
            "images": [f"https://a0.muscache.com/{lid}/{i}.jpg" for i in range(6)]}


def agoda_row(pid, bedrooms=2, total=1500.0, available=True, lat=3.1590, lon=101.7045,
              name="Platinum Suites by Host"):
    return {"property_id": pid, "name": name, "latitude": lat, "longitude": lon, "bedrooms": bedrooms,
            "beds": 2, "bathrooms": 2, "is_available": available, "review_score": 8.4,
            "review_count": 50, "url": f"https://www.agoda.com/p{pid}/hotel/kuala-lumpur-my.html",
            "image_url": "https://pix8.agoda.net/x.jpg", "cancellation_type": "FreeCancellation",
            "price": {"total_inclusive": total} if available else None, "property_type": "NonHotel"}


def query(**kw):
    base = {"check_in": CI, "check_outs": [CO], "bedrooms": [2], "max_calls": 500, "agoda_max_pages": 3}
    base.update(kw)
    return StayQuery(**base)


class FakeProviders:
    """Pretends to be the three providers, with enough rows to force paging and tiling."""

    def __init__(self, booking_total=120, airbnb_total=40, agoda_pages=2, fail=()):
        self.calls: list[tuple[str, dict]] = []
        self.booking_total, self.airbnb_total, self.agoda_pages = booking_total, airbnb_total, agoda_pages
        self.fail = set(fail)

    async def __call__(self, provider, capability, options):
        self.calls.append((provider, options))
        await asyncio.sleep(0)
        if provider in self.fail:
            raise AlexandriaError("boom")
        if provider == "booking-com":
            off = options["offset"]
            n = max(0, min(50, self.booking_total - off))
            desc = options["sort"] != "price"
            rows = [booking_row(10_000 * desc + off + i, total=1000 + off + i) for i in range(n)]
            return {"results": rows, "next_offset": off + 50 if off + 50 < self.booking_total else None}
        if provider == "airbnb":
            n, e, s, w = map(float, options["map_bounds"].split(","))
            size = (n - s) * (e - w)
            full = (KL.airbnb_bounds[0] - KL.airbnb_bounds[2]) * (KL.airbnb_bounds[1] - KL.airbnb_bounds[3])
            total = round(self.airbnb_total * size / full)
            p = options["page"]
            start = (p - 1) * 18
            tag = f"{n:.3f}{w:.3f}"
            rows = [airbnb_row(f"{tag}-{start + i}", lat=(n + s) / 2, lon=(e + w) / 2)
                    for i in range(max(0, min(18, total - start)))]
            return {"stays": rows, "total_results": total}
        if provider == "agoda-com":
            p = options["page"]
            if p > self.agoda_pages:
                return {"properties": [], "next_page": None}
            rows = [agoda_row(p * 100 + i, bedrooms=(1 if i % 3 == 0 else 2)) for i in range(45)]
            rows.append(agoda_row(p * 100 + 99, available=False))
            return {"properties": rows, "next_page": p + 1 if p < self.agoda_pages else None}
        raise AssertionError(provider)


def test_bedrooms_from_text():
    assert bedrooms_from_text("Two-Bedroom Apartment") == 2
    assert bedrooms_from_text("Deluxe 3 Bedroom Suite") == 3
    assert bedrooms_from_text("Premium 2BR @ Bukit Bintang") == 2
    assert bedrooms_from_text("Studio with City View") == 0
    assert bedrooms_from_text("Apartment with 2 Beds") is None


def test_airbnb_reads_details_not_swapped_fields():
    s = airbnb_stay(airbnb_row(1), CI, CO)
    assert (s.bedrooms, s.beds, s.bathrooms) == (2, 3, 1)
    assert s.rating == 9.8 and len(s.photos) == 6
    assert s.prices["2026-12-12"].per_night == 300 and s.url.endswith("/rooms/1")


def test_booking_drops_units_smaller_than_asked():
    assert booking_stay(booking_row(1, unit="Studio Apartment"), CI, CO, 4, 2) is None
    s = booking_stay(booking_row(2, unit="Apartment"), CI, CO, 4, 2)
    assert s.bedrooms == 2 and s.bedrooms_source == "filter"
    assert "checkin=2026-12-08" in s.prices["2026-12-12"].url


def test_booking_pages_until_short_page():
    fake = FakeProviders(booking_total=120)
    stays = asyncio.run(collect_booking(fake, query(), KL, CO, lambda m: None))
    assert len(stays) == 120
    assert [o["offset"] for _, o in fake.calls] == [0, 50, 100]


def test_booking_sweeps_both_directions_past_offset_cap():
    fake = FakeProviders(booking_total=1500)
    stays = asyncio.run(collect_booking(fake, query(), KL, CO, lambda m: None))
    sorts = {o["sort"] for _, o in fake.calls}
    assert sorts == {"price", "price_from_high_to_low"} and len(stays) == 2000


def test_airbnb_splits_map_until_tiles_fit():
    fake = FakeProviders(airbnb_total=1000)
    stays = asyncio.run(collect_airbnb(fake, query(), KL, CO, lambda m: None))
    assert len(stays) > 270
    assert len({o["map_bounds"] for _, o in fake.calls}) > 4
    assert len(split_bounds((4, 2, 0, 0))) == 4


def test_agoda_keeps_whole_homes_with_enough_bedrooms():
    fake = FakeProviders(agoda_pages=2)
    stays = asyncio.run(collect_agoda(fake, query(), KL, CO, lambda m: None))
    assert stays and all(s.bedrooms >= 2 for s in stays)
    assert not any(s.listing_id.endswith("99") for s in stays)


def test_budget_stops_calls():
    fake = FakeProviders(booking_total=5000)
    stats = CallStats(max_calls=3)
    log: list[str] = []
    asyncio.run(collect_booking(budgeted(fake, stats), query(), KL, CO, log.append))
    assert len(fake.calls) == 3 and any("budget" in m for m in log)


def test_collect_merges_dates_groups_buildings_and_survives_a_failing_platform():
    fake = FakeProviders(booking_total=3, airbnb_total=4, fail={"agoda-com"})
    q = query(check_outs=[date(2026, 12, 11), CO])
    progress = JobProgress()
    stays = asyncio.run(collect(q, fake, progress))
    b = next(s for s in stays if s.platform == "booking")
    assert set(b.prices) == {"2026-12-11", "2026-12-12"}
    assert b.station and b.station_m is not None and b.walk_min
    assert any("agoda" in m.lower() and "failed" in m for m in progress.log)


def test_same_building_grouping_marks_cheapest():
    b = booking_stay(booking_row(1, total=2000), CI, CO, 4, 2)
    a = airbnb_stay(airbnb_row(2, total=1200), CI, CO)
    far = airbnb_stay(airbnb_row(3, lat=3.20, lon=101.60), CI, CO)
    stays = [b, a, far]
    add_stations(stays)
    group_same_building(stays, "2026-12-12")
    assert b.group and b.group == a.group and not far.group
    assert a.cheapest_in_group and not b.cheapest_in_group
    assert b.group_platforms == ["airbnb", "booking"]
    assert filter_stays(stays, cheapest_only=True, max_station_m=None) == [a, far]


def test_filter_bedrooms_four_means_four_plus():
    s = airbnb_stay(airbnb_row(1, details=("5 bedrooms",)), CI, CO)
    add_stations([s])
    assert filter_stays([s], bedrooms=[4], max_station_m=None) == [s]
    assert filter_stays([s], bedrooms=[2], max_station_m=None) == []


def test_merge_dates_keeps_one_row_per_listing():
    a = airbnb_stay(airbnb_row(1), CI, CO)
    b = airbnb_stay(airbnb_row(1, total=900), CI, date(2026, 12, 11))
    merged = merge_dates([[a], [b]])
    assert len(merged) == 1 and set(merged[0].prices) == {"2026-12-11", "2026-12-12"}


@pytest.fixture()
def stays_api(client, tmp_path):
    fake = FakeProviders(booking_total=3, airbnb_total=4, agoda_pages=1)
    store = JobStore(tmp_path)
    app.dependency_overrides[routes.get_jobs] = lambda: store
    app.dependency_overrides[routes.get_schedules] = lambda: ScheduleStore(tmp_path)
    app.dependency_overrides[routes.get_caller] = lambda: fake
    yield client, store


def test_api_collect_then_filter_and_export(stays_api):
    client, store = stays_api
    r = client.post("/api/v1/stays/jobs", json={"check_in": "2026-12-08", "check_outs": ["2026-12-12"],
                                                "bedrooms": [2, 3, 4]})
    assert r.status_code == 202
    job_id = r.json()["id"]
    for _ in range(50):
        job = client.get(f"/api/v1/stays/jobs/{job_id}").json()
        if job["status"] != "running":
            break
        asyncio.run(asyncio.sleep(0.02))
    assert job["status"] == "done" and job["total"] > 0
    r = client.get(f"/api/v1/stays/jobs/{job_id}/stays", params={"max_station_m": 5000, "sort": "value"})
    assert r.json()["total"] > 0
    x = client.get(f"/api/v1/stays/jobs/{job_id}/export.xlsx", params={"max_station_m": 5000})
    assert x.status_code == 200 and x.content[:2] == b"PK"
    h = client.get(f"/api/v1/stays/jobs/{job_id}/export.html")
    assert "<!DOCTYPE html>" in h.text
    assert (store.root / f"{job_id}.json").exists()
    reloaded = JobStore(store.root)
    assert reloaded.get(job_id).total == job["total"] and reloaded.stays(job_id)
    grouped = [st for st in reloaded.stays(job_id) if st.group]
    if grouped:
        g = client.get(f"/api/v1/stays/jobs/{job_id}/group/{grouped[0].group}").json()
        assert len(g) >= 2 and len({x["platform"] for x in g}) >= 2
    assert client.get(f"/api/v1/stays/jobs/{job_id}/group/nope").status_code == 404
    one = reloaded.stays(job_id)[0]
    got = client.get(f"/api/v1/stays/jobs/{job_id}/stay/{one.platform}/{one.listing_id}").json()
    assert got["listing_id"] == one.listing_id
    assert client.get(f"/api/v1/stays/jobs/{job_id}/stay/airbnb/none").status_code == 404


def test_api_rejects_bad_dates(stays_api):
    client, _ = stays_api
    r = client.post("/api/v1/stays/jobs", json={"check_in": "2026-12-08", "check_outs": ["2026-12-07"]})
    assert r.status_code == 422


def test_api_without_key_is_503(client):
    app.dependency_overrides.pop(routes.get_caller, None)
    r = client.post("/api/v1/stays/jobs", json={"check_in": "2026-12-08", "check_outs": ["2026-12-12"]})
    assert r.status_code == 503


def test_schedule_rolling_dates_and_due(tmp_path):
    store = ScheduleStore(tmp_path)
    s = store.add(ScheduleCreate(days_ahead=1, nights=[3, 4], every_hours=12, adaptive=False))
    q = s.query_for(date(2026, 12, 7))
    assert q.check_in == date(2026, 12, 8) and q.check_outs == [date(2026, 12, 11), date(2026, 12, 12)]
    now = datetime(2026, 12, 7, tzinfo=UTC)
    assert s.due(now)
    s.last_run_at = now
    assert not s.due(now + timedelta(hours=11)) and s.due(now + timedelta(hours=12))
    assert ScheduleStore(tmp_path).items[s.id].every_hours == 12


def test_schedule_fixed_dates_stop_after_check_in(tmp_path):
    store = ScheduleStore(tmp_path)
    s = store.add(ScheduleCreate(check_in=date(2030, 1, 10), check_outs=[date(2030, 1, 12)]))
    assert s.due(datetime(2030, 1, 9, tzinfo=UTC))
    assert not s.due(datetime(2030, 1, 11, tzinfo=UTC))
    with pytest.raises(ValueError):
        ScheduleCreate(check_in=date(2030, 1, 10), check_outs=[date(2030, 1, 12)], days_ahead=1, nights=[2])


def test_schedule_run_due_starts_jobs(tmp_path):
    async def go():
        jobs = JobStore(tmp_path / "jobs")
        store = ScheduleStore(tmp_path)
        store.add(ScheduleCreate(days_ahead=1, nights=[2], bedrooms=[2], platforms=["booking"]))
        fake = FakeProviders(booking_total=2)
        started = store.run_due(jobs, fake)
        assert len(started) == 1
        await asyncio.gather(*jobs.tasks)
        assert jobs.get(started[0]).status == "done"
        assert store.run_due(jobs, fake) == []
    asyncio.run(go())


def test_schedule_api(stays_api):
    client, _ = stays_api
    r = client.post("/api/v1/stays/schedules", json={"days_ahead": 1, "nights": [3, 4]})
    assert r.status_code == 201
    sid = r.json()["id"]
    assert [s["id"] for s in client.get("/api/v1/stays/schedules").json()] == [sid]
    assert client.delete(f"/api/v1/stays/schedules/{sid}").status_code == 204
    assert client.delete(f"/api/v1/stays/schedules/{sid}").status_code == 404


def test_adaptive_schedule_runs_more_often_near_check_in(tmp_path):
    from app.stays.schedule import ScheduleStore, adaptive_interval

    assert adaptive_interval(60) == timedelta(hours=12)
    assert adaptive_interval(14) == timedelta(hours=4)
    assert adaptive_interval(3) == timedelta(hours=1)
    assert adaptive_interval(1) == timedelta(minutes=30)
    from app.stays.schedule import today_kl

    now = datetime.now(UTC)
    t = today_kl(now)
    d = timedelta
    store = ScheduleStore(tmp_path)
    far = store.add(ScheduleCreate(check_in=t + d(days=90), check_outs=[t + d(days=93)]))
    near = store.add(ScheduleCreate(check_in=t + d(days=1), check_outs=[t + d(days=3)]))
    fixed = store.add(ScheduleCreate(check_in=t + d(days=1), check_outs=[t + d(days=3)],
                                     adaptive=False, every_hours=24))
    for s in (far, near, fixed):
        s.last_run_at = now - timedelta(minutes=45)
    assert near.due(now) and not far.due(now) and not fixed.due(now)
    assert far.interval(now) == timedelta(hours=12)
    assert "interval_minutes" in near.model_dump()
