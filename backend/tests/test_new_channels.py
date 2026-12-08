"""Carousell and bank auction listings. Fixtures are trimmed copies of the live pages (Dec 2026)."""
from datetime import date
from pathlib import Path

from app.collector.parser import parse_auctions, parse_carousell, parse_listings
from app.collector.sites import SearchCriteria, build_queries
from app.homes.ask import parse

FIX = Path(__file__).parent / "fixtures"


def test_carousell_cards():
    items = parse_carousell((FIX / "carousell_rentals.md").read_text())
    assert [i.price for i in items] == [2300, 800]
    first = items[0]
    assert first.name == "Citizen Condominium (Old Klang Road Kuala Lumpur)"
    assert (first.bedrooms, first.bathrooms, first.listed) == ("3", "2", "4 hours ago")
    assert first.url == "https://www.carousell.com.my/p/citizen-condominium-old-klang-road-kuala-lumpur-for-rent-1477844752/"
    assert "partially furnished" in first.features
    assert parse_listings((FIX / "carousell_rentals.md").read_text(), "Carousell") == items


def test_carousell_skips_years_old_posts():
    old = (FIX / "carousell_rentals.md").read_text().replace("4 hours ago", "6 years ago")
    assert [i.price for i in parse_carousell(old)] == [800]


def test_auction_cards_skip_past_dates():
    md = (FIX / "settlers_kl.md").read_text()
    items = parse_auctions(md, today=date(2026, 12, 8))
    assert len(items) == 1  # the 7 Dec auction has passed
    a = items[0]
    assert (a.name, a.price, a.size_sqft) == ("Verve Suite KL South", 448000, 872)
    assert {"bank auction", "auction 2026-12-08", "estimate RM560,000", "20% below estimate", "freehold"} <= set(a.features)
    assert len(parse_auctions(md, today=date(2026, 12, 1))) == 2


def test_new_sources_in_queries():
    rent = {q.site: q.url for q in build_queries(SearchCriteria(city="kl", deal="rent"))}
    buy = {q.site: q.url for q in build_queries(SearchCriteria(city="sel", deal="buy"))}
    assert rent["Carousell"] == "https://www.carousell.com.my/property/rentals/kuala-lumpur/q-635/"
    assert buy["Carousell"] == "https://www.carousell.com.my/property/for-sale/selangor/q-636/"
    assert buy["Settlers"] == "https://settlers.com.my/state/selangor/" and "Settlers" not in rent
    assert "Settlers" not in {q.site for q in build_queries(SearchCriteria(city="pen", deal="buy"))}


def test_ask_understands_auctions():
    p = parse("吉隆坡拍卖房50万以内")
    assert (p.deal, p.max_price, p.auction) == ("buy", 500_000, True)
