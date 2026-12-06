# B01 Acceptance

## Source delivered
- [x] FastAPI app and versioned API prefix
- [x] SQLAlchemy entities: locations, sources, listings, units, inventory, prices, booking intents, quotes, approvals, audit events and background tasks
- [x] Initial Alembic migration
- [x] Listing create/search API
- [x] Booking intent and versioned quote API
- [x] Approval bound to latest quote version, exact amount and currency
- [x] PostGIS database service and environment template
- [x] Pytest API cases and CI workflow

## Required verification before acceptance
- [ ] Clean install on Python 3.12
- [ ] Alembic upgrade/downgrade on PostgreSQL/PostGIS
- [ ] Pytest and Ruff pass
- [ ] Quote supersession and expiry rejection verified
- [ ] Inventory freshness behavior verified
- [ ] Security review before production exposure

## Not included / not claimed
No real OTA inventory is connected, no crawler is enabled, and no authentication or RBAC is implemented yet. No real reservation or payment is executed. Tests have not yet been run by this authoring operation; CI is the verification source of truth.
