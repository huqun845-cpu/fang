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

## Live listing search (Malaysia)

`GET /api/v1/search` reads public listing pages from Malaysian property portals (PropertyGuru, iProperty, Mudah, EdgeProp, Speedhome, iBilik), parses them into one list, filters by your criteria and returns where every result came from. Facebook Marketplace needs a login, so it is returned as a link only.

- Parameters: `city` (kl, sel, cyb, pen, jb, srb, mlk, kk, kch), `deal` (rent or buy), `property_type` (any, condo, landed, room), `min_price`, `max_price`, `bedrooms`, `keyword`, `deep` (also read page 2).
- Pages are fetched through Firecrawl. Set `FIRECRAWL_API_KEY` in `.env`; without it the endpoint answers 503.
- Speed: all sites (and page 2 in deep mode) are read at the same time. A site that does not answer within 45 seconds is skipped, not retried, and the same search repeated within 10 minutes is served from memory.
- Each response has a `sources` table: the URL read, how many cards were read and kept, which filters the site applied itself, and any error.
- Results are discovered listings, not verified availability. Prices are as shown on the portal (monthly rent or asking price in RM).
- Source policy: this reads public pages. Before commercial use, confirm each portal's terms or move to an authorized feed, as ARCHITECTURE.md requires for supplier adapters.

## Frontend

`frontend/` is the Next.js 15 UI (UI01 to UI12). The public search page at `/search` calls the live search above through the `/api/backend/*` proxy.

```bash
cd frontend
npm ci
API_BASE_URL=http://localhost:8000 npm run dev
```

Checks: `npm run typecheck`, `npm test`, `npm run build`.

See [B01 acceptance criteria](docs/B01_ACCEPTANCE.md) and [architecture decisions](docs/ARCHITECTURE.md).
