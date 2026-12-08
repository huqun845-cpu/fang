"""Listing pages: coordinates, photos, furnishing, borrowed coordinates and nearest station."""
import asyncio

from app.homes.ask import parse, search_homes
from app.homes.detail import parse_detail
from app.homes.models import HomeListing
from app.homes.sweep import canonical, run_sweep
from tests.test_collector import EDGEPROP, PROPERTYGURU

# Shaped like the JSON-LD PropertyGuru and EdgeProp put on listing pages (Dec 2026)
PG_PAGE = """<html><head><meta property="og:image" content="https://my1-cdn.pgimgs.com/listing/1/UPHO.11.V550.jpg">
<script type="application/ld+json">{"@context":"https://schema.org","@graph":[{"@type":"RealEstateListing",
"offers":{"price":2000},"geo":{"@type":"GeoCoordinates","latitude":3.0890,"longitude":101.6915},
"floorSize":{"@type":"QuantitativeValue","value":650,"unitCode":"FTK"},
"additionalProperty":[{"@type":"PropertyValue","name":"Furnishing","value":"Fully Furnished"}]}]}</script></head>
<body><img src="https://my1-cdn.pgimgs.com/listing/1/UPHO.11.V800/Sample.jpg">
<img src="https://my1-cdn.pgimgs.com/listing/1/UPHO.12.V800/Sample.jpg">
<img src="https://my1-cdn.pgimgs.com/agent/9/APHO.1.V120B.jpg"></body></html>"""
MUDAH_PAGE = """<meta property="og:image" content="https://cdn.rnudah.com/images/plain/aaa-1.jpg">
<script type="application/ld+json">[{"@type":"Product","name":"Sample Residence 2R2B","image":"https://cdn.rnudah.com/images/plain/aaa-1.jpg"}]</script>
<p>720 sq.ft, 2 Bedroom, Partially Furnished, Parking</p>"""


def test_parse_listing_page_json_ld():
    d = parse_detail(PG_PAGE)
    assert (d.lat, d.lon, d.size_sqft, d.furnishing) == (3.089, 101.6915, 650, "fully furnished")
    assert len(d.photos) == 2 and not any("/agent/" in u for u in d.photos)  # sizes merged, agent dropped


def test_parse_page_without_coordinates():
    d = parse_detail(MUDAH_PAGE)
    assert d.lat is None and d.furnishing == "partially furnished"
    assert d.photos == ["https://cdn.rnudah.com/images/plain/aaa-1.jpg"]


def test_sweep_reads_pages_then_finds_station(session_factory):
    async def fetch(url: str) -> str:
        if "page=" in url or "o=" in url:
            return ""
        return PROPERTYGURU if "propertyguru" in url else EDGEPROP if "edgeprop" in url else ""

    pages: list[str] = []

    async def fetch_html(url: str) -> str:
        pages.append(url)
        return PG_PAGE if "sample-residence" in url else MUDAH_PAGE

    out = asyncio.run(run_sweep(session_factory, fetch, cities=["kl"], deals=["rent"],
                                fetch_html=fetch_html, max_details=10))
    assert out["details"] == 3 and len(pages) == 3
    key = canonical("https://www.propertyguru.com.my/property-listing/sample-residence-for-rent-1")
    with session_factory() as db:
        rec = db.get(HomeListing, key)
        assert rec.lat == 3.089 and rec.furnishing == "fully furnished" and len(rec.photos) == 2
        assert rec.station == "Kuchai" and rec.station_m < 1000
        other = db.get(HomeListing, canonical("https://www.propertyguru.com.my/property-listing/other-tower-2"))
        assert other.lat is None and other.station is None  # no coordinates on its page
        near, _ = search_homes(db, parse("吉隆坡两房3000以内近地铁"))
        assert [i["name"] for i in near] == ["Sample Residence"]
        assert near[0]["photo"] and near[0]["walk_min"] is not None


def test_same_building_borrows_coordinates(session_factory):
    from app.homes.sweep import group_key, locate
    with session_factory() as db:
        for key, lat in (("a", 3.088656), ("b", None)):
            db.add(HomeListing(key=key, source="X", city="kl", deal="rent", url=key, price=2000,
                               first_price=2000, lowest_price=2000, name="Sample Residence",
                               lat=lat, lon=101.683393 if lat else None,
                               group_key=group_key("kl", "rent", "Sample Residence", 2 if key == "a" else 3, None)))
        db.flush()
        locate(db)
        b = db.get(HomeListing, "b")
        assert b.lat == 3.088656 and b.station == db.get(HomeListing, "a").station


def test_far_listing_gets_no_station(session_factory):
    from app.homes.sweep import locate
    with session_factory() as db:
        db.add(HomeListing(key="pen", source="X", city="pen", deal="rent", url="pen", price=1500,
                           first_price=1500, lowest_price=1500, name="Penang Flat", lat=5.4141, lon=100.3288))
        db.flush()
        locate(db)
        rec = db.get(HomeListing, "pen")
        assert rec.station is None and rec.station_m > 3000  # Butterworth is across the water


def test_videos_and_tours_on_listing_page():
    from app.homes.detail import find_videos
    html = ('<iframe src="https://www.youtube.com/embed/dQw4w9WgXcQ?rel=0"></iframe>'
            '<a href="https://youtu.be/dQw4w9WgXcQ">same video</a>'
            '{"virtualTour":"https:\\/\\/my.matterport.com\\/show\\/?m=AbC123xyz"}'
            '<video src="https://cdn.example.com/listing/clip-1.mp4"></video>')
    d = parse_detail(html)
    assert d.videos == [
        {"kind": "youtube", "url": "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ"},
        {"kind": "tour", "url": "https://my.matterport.com/show/?m=AbC123xyz"},
        {"kind": "mp4", "url": "https://cdn.example.com/listing/clip-1.mp4"},
    ]
    assert find_videos(PG_PAGE) == []


def test_self_hosted_firecrawl_rereads_pages_for_videos(session_factory, monkeypatch):
    from app.core import config
    from app.homes.sweep import enrich

    async def fetch(url: str) -> str:
        if "page=" in url or "o=" in url:
            return ""
        return PROPERTYGURU if "propertyguru" in url else ""

    async def fetch_html(url: str) -> str:
        return PG_PAGE + '<iframe src="https://www.youtube.com/embed/dQw4w9WgXcQ"></iframe>'

    asyncio.run(run_sweep(session_factory, fetch, cities=["kl"], deals=["rent"]))
    with session_factory() as db:  # read once before videos were collected
        for rec in db.query(HomeListing):
            rec.detail_at, rec.videos = rec.first_seen, None
        db.commit()
    paid = asyncio.run(enrich(session_factory, fetch_html, [], 10, recheck=False))
    assert paid["tried"] == 0  # with paid credits, pages already read are not read again
    monkeypatch.setattr(config.settings, "firecrawl_scrape_url", "http://firecrawl:3002/v2/scrape")
    free = asyncio.run(enrich(session_factory, fetch_html, [], 10))
    assert free["ok"] >= 1
    with session_factory() as db:
        assert any(r.videos for r in db.query(HomeListing))
