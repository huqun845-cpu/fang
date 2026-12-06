# B01 Architecture

## Core domain
- Catalog: Listing, Unit, Location and Source.
- Evidence: InventorySnapshot and PriceSnapshot are source-attributed observations with observation time.
- Intent: BookingIntent captures a requested stay; it is not a reservation.
- Offer: Quote is versioned per intent; later versions supersede earlier versions.
- Approval: Approval captures exact quote ID/version, amount, currency, decision and actor.
- Governance: AuditEvent and BackgroundTask establish audit and task boundaries.

## Integrity
Money is integer minor units with ISO currency. Timestamps are timezone-aware. Inventory observations are not guarantees: availability may be unknown or stale. Any quote revision requires approval of the latest version. B01 never charges, reserves, or transmits payment credentials.

## Source policy
Use official supplier APIs, partner feeds, property-owner submissions, or explicitly permitted access. Respect provider terms, robots directives where applicable, privacy rules and rate limits. Do not bypass authentication, anti-bot controls, or access restrictions.

## Deferred
Authentication/RBAC, tenant isolation, supplier adapter contracts, ingestion workers, PostGIS radius search, entity resolution, media storage, messaging/negotiation and booking-provider integrations.
