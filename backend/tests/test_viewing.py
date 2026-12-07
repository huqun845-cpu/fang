"""Saved listings for viewings, advertiser phone numbers and the station-distance filter."""
from app.homes.detail import find_phone, normalize_phone, parse_detail
from app.homes.models import HomeListing


def _add(factory, key, **kw):
    with factory() as db:
        base = {"key": key, "source": "PropertyGuru", "city": "kl", "deal": "rent", "url": key, "price": 2000,
                "first_price": 2000, "lowest_price": 2000, "name": "Tower", "bedrooms": 2}
        db.add(HomeListing(**{**base, **kw}))
        db.commit()


def test_phone_numbers_from_listing_pages():
    assert find_phone('<a href="https://wa.me/60123456789?text=Hi">WhatsApp</a>') == "+60123456789"
    assert find_phone('<a href="https://api.whatsapp.com/send?phone=60198765432">') == "+60198765432"
    assert find_phone('<a href="tel:012-345 6789">Call</a>') == "+60123456789"
    assert find_phone('{"telephone": "+60 11-2345 6789"}') == "+601123456789"
    assert find_phone('Office 03-2345 6789') is None  # a switchboard, not someone to message
    assert normalize_phone("0312345678") is None
    assert parse_detail('<a href="https://wa.me/60123456789">x</a>').phone == "+60123456789"


def test_favorites_flow(client, session_factory):
    _add(session_factory, "https://www.propertyguru.com.my/a-1", station="Kuchai", station_m=300, lat=3.1, lon=101.6,
         photos=["https://img/1.jpg"], phone="+60123456789")
    _add(session_factory, "https://www.propertyguru.com.my/a-2", name="Far Tower", price=1800)

    near = client.get("/api/v1/homes/listings", params={"max_station_m": 500}).json()
    assert [i["name"] for i in near["items"]] == ["Tower"] and near["items"][0]["phone"] == "+60123456789"
    assert client.get("/api/v1/homes/listings", params={"photos": True}).json()["total"] == 1
    assert client.get("/api/v1/homes/listings", params={"sort": "distance"}).json()["items"][0]["name"] == "Tower"

    assert client.post("/api/v1/homes/favorites", json={"url": "https://nowhere.example/x"}).status_code == 404
    fav = client.post("/api/v1/homes/favorites", json={"url": "https://www.propertyguru.com.my/a-1?ref=x"}).json()
    assert fav["status"] == "todo" and fav["listing"]["station"] == "Kuchai"
    again = client.post("/api/v1/homes/favorites", json={"url": "https://www.propertyguru.com.my/a-1"}).json()
    assert again["id"] == fav["id"]  # saving twice keeps one entry

    upd = client.patch(f"/api/v1/homes/favorites/{fav['id']}", json={"status": "liked", "note": "采光好", "score": 4}).json()
    assert (upd["status"], upd["note"], upd["score"]) == ("liked", "采光好", 4)
    assert client.patch(f"/api/v1/homes/favorites/{fav['id']}", json={"status": "maybe"}).status_code == 422
    listed = client.get("/api/v1/homes/favorites").json()
    assert len(listed) == 1 and listed[0]["gone"] is False
    assert client.delete(f"/api/v1/homes/favorites/{fav['id']}").status_code == 204
    assert client.get("/api/v1/homes/favorites").json() == []


def test_stations_for_the_map(client):
    rows = client.get("/api/v1/homes/stations").json()
    assert len(rows) > 300 and {"line", "name", "lat", "lon"} <= set(rows[0])
