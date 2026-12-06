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

## Short-stay collection (Booking.com, Airbnb, Agoda)

Collects every whole-home short stay in Kuala Lumpur from all three platforms in one run, for one
or more check-out dates, and stores every field and photo. Needs `FIRECRAWL_API_KEY` (the
platforms are read through Firecrawl's data providers); without it the endpoints return 503.

- **Whole area, not one page.** Booking is paged in both price directions past its 1,000-result
  cap, once per bedroom count; Airbnb's map is split into tiles until each tile fits in its 15
  pages; Agoda is paged up to `agoda_max_pages`.
- **One row per listing.** Prices for each check-out date sit on the same row; the nearest LRT,
  MRT or Monorail station and the walk are added (`backend/app/stays/data/rail_stations.txt`,
  from the Rapid KL GTFS feed); listings on different platforms in the same building with the
  same bedroom count are grouped and the cheapest is marked.
- **Budget.** `max_calls` caps provider calls per run (each call is billed by Firecrawl). A run
  that hits the cap keeps what it found and says so in its log.
- **Kept on disk.** Each run is saved to `STAYS_DATA_DIR` (default `./data/stays`) and can be
  filtered and exported later without collecting again.

**Key.** Open `/stays/settings`, paste the Firecrawl key and choose an admin password (first
time) — the key is checked with Firecrawl, saved to `SECRETS_FILE` (default
`./data/secrets.json`, mode 600) and never returned by the API. A saved key overrides
`FIRECRAWL_API_KEY`. Set `ADMIN_PASSWORD` on the server to fix the admin password instead.

API (all under `/api/v1/stays`):

| Method | Path | What it does |
| --- | --- | --- |
| POST | `/jobs` | Start a run: `{"check_in":"2026-12-08","check_outs":["2026-12-11","2026-12-12"],"bedrooms":[2,3,4]}` |
| GET | `/jobs`, `/jobs/{id}` | Runs and live progress |
| GET | `/jobs/{id}/stays` | Filtered results: `bedrooms`, `max_station_m`, `max_per_night`, `platform`, `check_out`, `cheapest_only`, `sort` |
| GET | `/jobs/{id}/export.xlsx`, `/export.html` | Excel with photos, or a standalone photo page, same filters |
| POST/GET/DELETE | `/schedules` | Repeating runs, fixed dates or rolling (`days_ahead` + `nights`), every N hours |

**Price history and alerts.** Every finished run stores a price snapshot per listing and date
pair (`stay_snapshots`). A watch (`POST /api/v1/stays/watches`, or “Alert me on changes” on the
page) compares each run with the previous run for the same dates and raises `new`, `drop`
(≥ `drop_pct`) and `gone` alerts; a platform that returned nothing is never reported as gone.
Alerts go to Telegram once a bot is saved on `/stays/settings` (send the bot one message first;
the chat is found automatically). `GET /alerts` and `GET /history` serve the page. Migration
`0002_stay_tracking` adds the tables.

Repeating runs are started by the API process itself (set `STAYS_SCHEDULER=false` to turn this
off). Without a server, run it from cron or Windows Task Scheduler:

```bash
cd backend && python -m app.stays.cli --check-in 2026-12-08 \
  --check-out 2026-12-11 --check-out 2026-12-12 --bedrooms 2 3 4 --max-station-m 800 --out ../out
# or rolling: --days-ahead 1 --nights 3 --nights 4
```

The frontend page is `/stays`.

## Frontend

`frontend/` is the Next.js 15 UI (UI01 to UI12). The public search page at `/search` calls the live search above through the `/api/backend/*` proxy.

```bash
cd frontend
npm ci
API_BASE_URL=http://localhost:8000 npm run dev
```

Checks: `npm run typecheck`, `npm test`, `npm run build`.

See [B01 acceptance criteria](docs/B01_ACCEPTANCE.md) and [architecture decisions](docs/ARCHITECTURE.md).
