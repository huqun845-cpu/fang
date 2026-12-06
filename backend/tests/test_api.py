def test_health(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"

def test_create_and_search_listing(client):
    created = client.post("/api/v1/listings", json={"title": "KLCC Family Apartment",
        "city": "Kuala Lumpur", "latitude": 3.1579, "longitude": 101.7123,
        "image_urls": ["https://example.test/photo.jpg"], "amenities": ["wifi", "washer"]})
    assert created.status_code == 201
    results = client.get("/api/v1/listings?city=Kuala Lumpur")
    assert results.status_code == 200
    assert any(item["id"] == created.json()["id"] for item in results.json())

def test_booking_intent_quote_and_explicit_approval(client):
    listing = client.post("/api/v1/listings", json={"title": "Test stay"}).json()
    intent = client.post("/api/v1/booking-intents", json={"listing_id": listing["id"],
        "check_in": "2026-12-10T15:00:00+08:00", "check_out": "2026-12-12T11:00:00+08:00",
        "guests": 2})
    assert intent.status_code == 201
    intent_id = intent.json()["id"]
    quote = client.post(f"/api/v1/booking-intents/{intent_id}/quotes", json={
        "supplier_name": "Host", "total_minor": 125000, "currency": "myr"})
    assert quote.status_code == 201
    approval = client.post(f"/api/v1/booking-intents/{intent_id}/approvals", json={
        "quote_id": quote.json()["id"], "decision": "approved", "decided_by": "user"})
    assert approval.status_code == 201
    assert approval.json()["payment_executed"] is False

def test_invalid_stay_dates_rejected(client):
    response = client.post("/api/v1/booking-intents", json={"listing_id": "missing",
        "check_in": "2026-12-12T15:00:00+08:00", "check_out": "2026-12-10T11:00:00+08:00",
        "guests": 2})
    assert response.status_code == 422
