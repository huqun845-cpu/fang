"""One sentence → short-stay conditions (rules), filters by place and total, and 帮我挑."""
import asyncio
from datetime import date

from app.stays.merge import filter_stays
from app.stays.models import Price, Stay
from app.stays.understand import rule_picks, rule_understand, understand

CO = date(2026, 12, 12)


def stay(i, night, lat=3.158, lon=101.712, m=300, rating=9.0, reviews=80, free=True):
    return Stay(platform="booking", listing_id=str(i), name=f"s{i}", url="https://x", lat=lat, lon=lon,
                station="KLCC", station_m=m, rating=rating, reviews=reviews, free_cancellation=free,
                prices={CO.isoformat(): Price(check_out=CO, nights=4, total=night * 4, per_night=night)})


def test_sentence_rules():
    p = rule_understand("12月8到12号，KLCC附近，2房，4晚总价2000以内，近地铁，能免费取消", date(2026, 12, 7))
    assert p["check_in"] == "2026-12-08" and p["check_out"] == "2026-12-12"
    assert p["bedrooms"] == [2] and p["place"] == "KLCC" and p["near_m"] == 1500
    assert p["max_total"] == 2000 and p["max_per_night"] is None
    assert p["max_station_m"] == 800 and p["free_cancellation"] and not p["no_prepayment"]
    q = rule_understand("武吉免登 3房 每晚300以内 步行5分钟 最便宜", date(2026, 12, 7))
    assert q["place"] == "Bukit Bintang" and q["max_per_night"] == 300 and q["max_station_m"] == 308
    assert q["sort"] == "price"
    assert rule_understand("Pasar Seni 附近两房", date(2026, 12, 7))["place"] == "Pasar Seni"


def test_without_key_mode_is_rules(monkeypatch):
    from app.core import secrets as sec
    from app.core.secrets import SecretStore
    monkeypatch.setattr(sec, "_store", SecretStore(__import__("pathlib").Path("/nonexistent/secrets.json")))
    assert asyncio.run(understand("明天住2晚"))["mode"] == "rules"


def test_place_and_total_filters():
    near, far = stay(1, 400), stay(2, 300, lat=3.118, lon=101.677)
    got = filter_stays([near, far], max_station_m=None, near=(3.1579, 101.7123, 1500), check_out=CO.isoformat())
    assert got == [near]
    assert filter_stays([near, far], max_station_m=None, max_total=1500, check_out=CO.isoformat()) == [far]


def test_picks_have_reasons_and_risks():
    out = rule_picks([stay(1, 300), stay(2, 250, reviews=2, free=False), stay(3, 500, m=2000)], CO.isoformat())
    assert len(out) == 3 and out[0]["key"] == "booking:1"
    risky = next(p for p in out if p["key"] == "booking:2")
    assert "评价很少" in risky["reason"] and "不能免费取消" in risky["reason"]
