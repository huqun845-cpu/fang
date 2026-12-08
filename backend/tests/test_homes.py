"""Rent/buy sweeps, price history, alerts and the instant Chinese answer."""
import asyncio
from datetime import UTC, datetime, timedelta

import pytest
from app.homes import ask, routes
from app.homes.models import HomeAlert, HomeListing, HomePrice, HomeSweep, HomeWatch
from app.homes.sweep import canonical, chains, due_kinds, run_sweep
from sqlalchemy import select
from tests.test_collector import EDGEPROP, PROPERTYGURU


@pytest.fixture()
def db_factory(session_factory):
    return session_factory


def fake_site(pages: dict[str, str]):
    calls: list[str] = []

    async def fetch(url: str) -> str:
        calls.append(url)
        if "page=" in url or "o=" in url:
            return ""  # one page of results per query
        return next((md for k, md in pages.items() if k in url), "")
    return fetch, calls


def sweep(factory, fetch, kind="full", send=None):
    return asyncio.run(run_sweep(factory, fetch, kind=kind, cities=["kl"], deals=["rent"],
                                 max_pages=3, send=send))


@pytest.mark.parametrize(("q", "expect"), [
    ("吉隆坡两房2500以内近地铁", {"city": "kl", "deal": "rent", "bedrooms": 2, "max_price": 2500, "near_rail": True}),
    ("槟城买三房80万以内", {"city": "pen", "deal": "buy", "bedrooms": 3, "max_price": 800_000}),
    ("孟沙日租每晚300 3房", {"deal": "stay", "bedrooms": 3, "max_price": 300, "keywords": ["bangsar"]}),
    ("八打灵 2000到3000 公寓", {"city": "sel", "min_price": 2000, "max_price": 3000, "property_type": "condo"}),
    ("1500左右的单间", {"property_type": "room", "min_price": 1275, "max_price": 1725}),
    ("新山 1.2m 有地 捡漏", {"city": "jb", "deal": "buy", "max_price": 1_200_000, "property_type": "landed", "sort": "deal"}),
    ("预算50万 sunway 买房", {"city": "sel", "deal": "buy", "max_price": 500_000, "keywords": ["sunway"]}),
])
def test_parse_chinese_question(q, expect):
    p = ask.parse(q)
    for k, v in expect.items():
        assert getattr(p, k) == v, (q, k, getattr(p, k))


def test_full_sweep_cuts_price_bands_and_stops_on_empty_page():
    full = chains("kl", "rent", "full", 3)
    pg = [pages for site, pages in full if site == "PropertyGuru"]
    assert len(pg) == 4 and all(len(p) == 3 for p in pg)  # 4 price bands, 3 pages each
    assert len([1 for site, _ in full if site == "EdgeProp"]) == 1  # no price filter: read once
    fresh = chains("kl", "rent", "fresh", 3)
    assert all(len(p) == 1 for _, p in fresh)


def test_sweep_saves_tracks_price_and_alerts(db_factory):
    fetch, calls = fake_site({"propertyguru": PROPERTYGURU, "edgeprop": EDGEPROP})
    first = sweep(db_factory, fetch)
    assert first["new"] == 3 and first["price_drops"] == 0  # Sample Residence, Other Tower, KL Place
    assert not any("page=3" in u for u in calls)  # page 2 was empty, so page 3 was never read
    with db_factory() as db:
        rec = db.get(HomeListing, canonical(
            "https://www.propertyguru.com.my/property-listing/sample-residence-for-rent-1"))
        assert (rec.price, rec.bedrooms, rec.psf) == (2000, 2, round(2000 / 650, 2))
        db.add(HomeWatch(city="kl", deal="rent", bedrooms=2, max_price=2500, name="KL 两房"))
        db.commit()

    sent: list[str] = []

    async def send(text: str) -> str:
        sent.append(text)
        return ""

    cheaper = PROPERTYGURU.replace("RM 2,000 /mo", "RM 1,800 /mo")
    fetch2, _ = fake_site({"propertyguru": cheaper, "edgeprop": EDGEPROP})
    second = sweep(db_factory, fetch2, send=send)
    assert second["new"] == 0 and second["price_drops"] == 1 and second["alerts"] == 1
    assert "RM2,000 → RM1,800" in sent[0] and "Sample Residence" in sent[0]
    with db_factory() as db:
        rec = db.get(HomeListing, canonical(
            "https://www.propertyguru.com.my/property-listing/sample-residence-for-rent-1"))
        assert (rec.price, rec.first_price, rec.price_cuts) == (1800, 2000, 1)
        assert len(db.scalars(select(HomePrice).where(HomePrice.key == rec.key)).all()) == 2
        assert db.scalars(select(HomeAlert)).one().sent is True


def test_site_that_goes_silent_raises_health_alert(db_factory):
    fetch, _ = fake_site({"propertyguru": PROPERTYGURU, "edgeprop": EDGEPROP})
    sweep(db_factory, fetch)
    broken, _ = fake_site({"propertyguru": PROPERTYGURU})
    out = sweep(db_factory, broken)
    with db_factory() as db:
        health = db.scalars(select(HomeAlert).where(HomeAlert.kind == "health")).all()
    assert out["alerts"] == 1 and health[0].key == "EdgeProp"


def test_first_sweep_is_full_then_fresh_runs_between(db_factory):
    now = datetime.now(UTC)
    with db_factory() as db:
        assert due_kinds(db, 24, 60, now) == ["full"]
        db.add(HomeSweep(kind="full", started_at=now - timedelta(hours=2)))
        db.commit()
        assert due_kinds(db, 24, 60, now) == ["fresh"]
        db.add(HomeSweep(kind="fresh", started_at=now - timedelta(minutes=10)))
        db.commit()
        assert due_kinds(db, 24, 60, now) == []
        assert due_kinds(db, 1, 60, now) == ["full"]


def test_ask_answers_from_database(client, session_factory, monkeypatch):
    fetch, _ = fake_site({"propertyguru": PROPERTYGURU, "edgeprop": EDGEPROP})
    sweep(session_factory, fetch)
    r = client.get("/api/v1/ask", params={"q": "吉隆坡两房3000以内"})
    body = r.json()
    assert r.status_code == 200 and body["total"] == 1
    assert body["items"][0]["name"] == "Sample Residence" and "RM2,000" in body["answer"]
    assert body["took_ms"] < 1000
    none = client.get("/api/v1/ask", params={"q": "吉隆坡五房1000以内"}).json()
    assert none["total"] == 0 and "暂时没有" in none["answer"]

    monkeypatch.setattr(routes, "latest_stays", list)
    stay = client.get("/api/v1/ask", params={"q": "吉隆坡日租两房每晚300"}).json()
    assert stay["parsed"]["deal"] == "stay" and "日租" in stay["answer"]


def test_watch_from_sentence_and_listing_endpoints(client, session_factory):
    fetch, _ = fake_site({"propertyguru": PROPERTYGURU, "edgeprop": EDGEPROP})
    sweep(session_factory, fetch)
    w = client.post("/api/v1/homes/watches", json={"q": "吉隆坡三房5000以内"}).json()
    assert (w["city"], w["deal"], w["bedrooms"], w["max_price"]) == ("kl", "rent", 3, 5000)
    assert client.get("/api/v1/homes/watches").json()[0]["id"] == w["id"]
    assert client.delete(f"/api/v1/homes/watches/{w['id']}").status_code == 204

    listing = client.get("/api/v1/homes/listings", params={"bedrooms": 3}).json()
    assert {i["name"] for i in listing["items"]} == {"Other Tower", "KL Place"}
    stats = client.get("/api/v1/homes/stats").json()
    assert stats["last_sweep"]["new"] == 3
    hist = client.get("/api/v1/homes/history", params={
        "url": "https://www.propertyguru.com.my/property-listing/other-tower-2"}).json()
    assert [h["price"] for h in hist] == [4500]


def test_sweep_endpoint_needs_key(client, monkeypatch):
    monkeypatch.setattr(routes, "make_fetcher", lambda: None)
    assert client.post("/api/v1/homes/sweeps", json={}).status_code == 503


def test_market_percentile_in_answer(session_factory):
    from app.homes.models import HomeListing as HL
    with session_factory() as db:
        for i, price in enumerate([1500, 1800, 2000, 2200, 2500, 3000]):
            db.add(HL(key=f"k{i}", source="X", city="kl", deal="rent", url=f"https://x/{i}", price=price,
                      first_price=price, lowest_price=price, name=f"Tower {i}", bedrooms=2))
        db.commit()
        out = ask.answer(db, "吉隆坡两房")
        assert out["items"][0]["cheaper_than_pct"] == 83 and "83% 的同类房源便宜" in out["answer"]


def test_stay_answer_warns_about_tourism_tax_and_selangor_fee():
    from datetime import date

    from app.stays.fees import fees_for
    from app.stays.models import Price, Stay

    assert fees_for("Jalan PJU 7, Mutiara Damansara, Petaling Jaya").local_per_night == 5
    assert fees_for("Jalan Ampang, Kuala Lumpur").local_per_night == 0
    assert fees_for("Lebuh Chulia, George Town", rated_4_star=True).local_per_night == 3
    price = Price(check_out=date(2026, 12, 11), nights=3, total=600, per_night=200)
    pj = Stay(platform="booking", listing_id="1", name="PJ Suites", url="https://x/1", lat=3.1, lon=101.6,
              bedrooms=2, address="Jalan 14/1, Petaling Jaya", prices={"2026-12-11": price})
    items, total, answer = ask.stays_answer(ask.parse("日租两房每晚300"), [pj], 5)
    assert total == 1 and items[0]["extra_fees"]["local_fee"] == 5
    assert (items[0]["total"], items[0]["nights"], items[0]["lat"]) == (600, 3, 3.1)
    assert "旅游税 RM10/晚" in answer and "雪兰莪可持续费 RM5/晚" in answer and "约 RM45" in answer


def test_dates_wishes_and_dropping_conditions():
    from datetime import date
    today = date(2026, 12, 7)
    p = ask.parse("吉隆坡日租两房12月20号到23号", today)
    assert (p.deal, p.check_in, p.check_out, p.bedrooms, p.max_price) == ("stay", "2026-12-20", "2026-12-23", 2, None)
    assert ask.parse("明天住2晚 两房", today).check_out == "2026-12-10"
    assert ask.parse("1月3日到1月5日 KLCC 3房", today).check_in == "2027-01-03"
    p = ask.parse("预算3000以内，KLCC或孟沙，免银行押金，能养狗 步行10分钟 租一年", today)
    assert p.wants == ["pet", "nodeposit"] and p.walk_max == 10 and p.lease_months == 12 and "klcc" in p.keywords
    assert {t["key"] for t in p.tags()} >= {"price", "want:pet", "walk", "lease", "kw:klcc"}
    p.drop(["want:pet", "price", "kw:klcc"])
    assert p.wants == ["nodeposit"] and p.max_price is None and "klcc" not in p.keywords


def test_match_shows_what_fits_and_what_to_check():
    p = ask.parse("吉隆坡两房2500以内近地铁 能养狗")
    m = ask.match(p, {"price": 2300, "walk_min": 4, "station": "KLCC", "features": ["pet friendly"],
                      "photos": ["x"], "phone": None})
    assert m["pct"] == 100 and "能养宠物" in m["met"] and "没有公开电话" in m["risks"]
    m = ask.match(p, {"price": 2300, "walk_min": None, "features": [], "photos": [], "phone": "+60123"})
    assert m["pct"] < 50 and "能养宠物需问房东" in m["risks"] and "实拍未验证" in m["risks"]


def test_rooms_never_mix_with_whole_units(session_factory):
    from app.collector.parser import is_room_listing
    from app.homes.models import HomeListing as HL

    assert is_room_listing("Room rental near TRX, fully furnished", "https://x/1")
    assert is_room_listing("Master Room @ Arte Plus", "https://x/2")
    assert is_room_listing("Anything", "https://www.mudah.my/kuala-lumpur/rooms-for-rent/x", "Mudah")
    assert is_room_listing("Cheap stay", "https://x/3", "iBilik")
    assert not is_room_listing("Arte Plus 2 rooms fully furnished", "https://x/4")
    assert not is_room_listing("Vortex KLCC 2 bedroom for rent", "https://x/5")
    with session_factory() as db:
        db.add(HL(key="room", source="Mudah", city="kl", deal="rent", url="https://x/room", price=700,
                  first_price=700, lowest_price=700, name="TRX", title="Room rental near trx", bedrooms=2))
        db.add(HL(key="unit", source="PropertyGuru", city="kl", deal="rent", url="https://x/unit", price=2300,
                  first_price=2300, lowest_price=2300, name="Vortex", title="Vortex 2 bedroom", bedrooms=2))
        db.commit()
        assert [i["key"] for i in ask.answer(db, "吉隆坡两房2500以内")["items"]] == ["unit"]
        assert [i["key"] for i in ask.answer(db, "吉隆坡单间1000以内")["items"]] == ["room"]


def test_offices_markdown_and_absurd_sizes_are_cleaned(session_factory):
    from app.collector.parser import clean_title, is_commercial_listing
    from app.homes.models import HomeListing as HL

    assert is_commercial_listing("Office space for rent, Jalan Ampang", "https://x/o")
    assert is_commercial_listing("Shop lot ground floor", "https://x/s")
    assert not is_commercial_listing("Arcoris SOHO fully furnished", "https://x/h")
    assert clean_title("### **Vortex KLCC** 2 rooms") == "Vortex KLCC 2 rooms"
    with session_factory() as db:
        db.add(HL(key="o", source="Mudah", city="kl", deal="rent", url="https://x/o", price=549, first_price=549,
                  lowest_price=549, name="Office", title="Office space for rent", bedrooms=None))
        db.add(HL(key="h", source="Mudah", city="kl", deal="rent", url="https://x/h", price=300, first_price=300,
                  lowest_price=300, name="### Pangsapuri", title="### Pangsapuri", size_sqft=1200))
        db.commit()
        items = ask.answer(db, "吉隆坡租房1000以内")["items"]
        assert [i["key"] for i in items] == ["h"]
        assert items[0]["name"] == "Pangsapuri" and items[0]["size_sqft"] is None
