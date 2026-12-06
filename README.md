# KL Stay Finder AI

Commercial accommodation discovery and verification platform, starting with Kuala Lumpur, Malaysia.

> **Repository visibility: Public.** Do not commit credentials, private guest data, supplier secrets, or personally identifiable information.

## B01 — Foundation

B01 establishes the API/domain foundation for listings, units, locations, source provenance, inventory and price snapshots, search criteria, booking intents, quote versions, approval records, audit events, and background tasks.

### Architecture

- Python 3.12, FastAPI, SQLAlchemy 2, Alembic, PostgreSQL + PostGIS.
- Pydantic v2 request/response schemas.
- Provider-neutral source and inventory abstractions.
- Explicit approval boundary: no payment or booking confirmation is executed by this foundation.
- Docker Compose for local PostgreSQL/PostGIS development.
- Pytest for domain and API tests; GitHub Actions CI.

### Start locally

```bash
cp .env.example .env
docker compose up -d db
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
alembic -c backend/alembic.ini upgrade head
uvicorn app.main:app --app-dir backend --reload
```

API docs: http://localhost:8000/docs

Run tests: `pytest`

### Safety and data integrity

- Inventory observations are timestamped and source-attributed; discovery is not equivalent to confirmed availability.
- Supplier adapters must use authorized APIs/feeds or permitted access and respect provider terms and rate limits.
- Prices use integer minor units plus ISO currency code; no floating-point money.
- Quote revisions are immutable versions. Any material change invalidates the previous approval.
- A booking intent is not a reservation. No payment is initiated by B01.
- Approval binds to the exact quote version, total, currency, stay dates, guest count, and supplier.

See [B01 acceptance criteria](docs/B01_ACCEPTANCE.md) and [architecture decisions](docs/ARCHITECTURE.md).
