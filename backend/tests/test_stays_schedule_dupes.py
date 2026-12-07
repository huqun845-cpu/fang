import json
from datetime import UTC, date, datetime

from app.stays.jobs import Job, JobStore
from app.stays.models import StayQuery
from app.stays.schedule import ScheduleCreate, ScheduleStore


def test_job_list_ignores_schedules_file(tmp_path):
    store = ScheduleStore(tmp_path)
    store.add(ScheduleCreate(check_in=date(2026, 12, 8), check_outs=[date(2026, 12, 11)]))
    q = StayQuery(check_in=date(2026, 12, 8), check_outs=[date(2026, 12, 11)])
    job = Job(id="abc123", query=q, started_at=datetime.now(UTC))
    (tmp_path / "abc123.json").write_text(json.dumps({"job": job.model_dump(mode="json"), "stays": []}))
    assert [j.id for j in JobStore(tmp_path).list()] == ["abc123"]


def test_saving_same_schedule_twice_keeps_one(tmp_path):
    store = ScheduleStore(tmp_path)
    body = ScheduleCreate(check_in=date(2026, 12, 8), check_outs=[date(2026, 12, 11), date(2026, 12, 12)])
    a, b = store.add(body), store.add(body)
    assert a.id == b.id and len(store.items) == 1
    other = store.add(ScheduleCreate(check_in=date(2026, 12, 9), check_outs=[date(2026, 12, 11)]))
    assert other.id != a.id and len(store.items) == 2


def test_existing_duplicates_are_merged_on_start(tmp_path):
    raw = {"check_in": "2026-12-08", "check_outs": ["2026-12-11"], "active": True}
    rows = [{**raw, "id": f"s{i}", "created_at": f"2026-12-07T01:42:3{i}Z"} for i in range(3)]
    (tmp_path / "schedules.json").write_text(json.dumps(rows))
    store = ScheduleStore(tmp_path)
    assert list(store.items) == ["s0"]
    assert len(json.loads((tmp_path / "schedules.json").read_text())) == 1


def test_best_sort_pushes_down_unrated_and_far_stays():
    from app.stays.merge import best_score, filter_stays
    from app.stays.models import Price as StayPrice
    from app.stays.models import Stay

    def stay(i, night, rating, reviews, m, free=False):
        return Stay(platform="booking", listing_id=str(i), name=f"s{i}", url="https://x", lat=3.1, lon=101.7,
                    rating=rating, reviews=reviews, station_m=m, free_cancellation=free,
                    prices={"2026-12-12": StayPrice(check_out="2026-12-12", nights=4, total=night * 4,
                                                    per_night=night, currency="MYR", url="https://x")})
    good = stay(1, 300, 9.0, 120, 200, free=True)
    unknown = stay(2, 280, None, 0, 200)
    far = stay(3, 280, 9.0, 100, 2500)
    assert best_score(good) < best_score(unknown) and best_score(good) < best_score(far)
    ranked = filter_stays([unknown, far, good], max_station_m=None, sort="best")
    assert ranked[0] is good
    assert filter_stays([unknown, far, good], max_station_m=None, free_cancellation=True) == [good]
