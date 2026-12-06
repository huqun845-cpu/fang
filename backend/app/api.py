from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.collector.service import CollectorNotConfigured, Fetcher, firecrawl_fetcher, run_search
from app.collector.sites import SearchCriteria
from app.core.config import settings
from app.db import get_db
from app.models import Approval, AuditEvent, BookingIntent, Listing, Quote, Unit
from app.schemas import ApprovalCreate, BookingIntentCreate, ListingCreate, ListingRead, QuoteCreate

router = APIRouter()
DbSession = Annotated[Session, Depends(get_db)]

@router.get("/health")
def health():
    return {"status": "ok", "service": "kl-stay-finder-ai"}

def get_fetcher() -> Fetcher:
    try:
        return firecrawl_fetcher(settings.firecrawl_api_key)
    except CollectorNotConfigured as exc:
        raise HTTPException(status_code=503, detail="Live search is not configured: set FIRECRAWL_API_KEY") from exc

@router.get("/search")
async def live_search(criteria: Annotated[SearchCriteria, Depends()],
                      fetch: Annotated[Fetcher, Depends(get_fetcher)]):
    """Search Malaysian property portals live. Results are discovered listings, not verified availability."""
    return await run_search(criteria, fetch)

@router.get("/listings", response_model=list[ListingRead])
def search_listings(db: DbSession, city: str | None = None,
                    guests: Annotated[int | None, Query(ge=1, le=30)] = None,
                    limit: Annotated[int, Query(ge=1, le=100)] = 50):
    stmt = select(Listing).where(Listing.status != "archived")
    if city:
        stmt = stmt.where(Listing.city.ilike(f"%{city}%"))
    if guests:
        stmt = stmt.join(Unit).where(Unit.max_guests >= guests, Unit.is_active.is_(True))
    return db.scalars(stmt.order_by(Listing.created_at.desc()).limit(limit)).unique().all()

@router.post("/listings", response_model=ListingRead, status_code=status.HTTP_201_CREATED)
def create_listing(payload: ListingCreate, db: DbSession):
    listing = Listing(**payload.model_dump())
    db.add(listing)
    db.flush()
    db.add(AuditEvent(actor="system", action="listing.created", entity_type="listing",
                      entity_id=listing.id, details={"title": listing.title}))
    db.commit()
    db.refresh(listing)
    return listing

@router.post("/booking-intents", status_code=status.HTTP_201_CREATED)
def create_booking_intent(payload: BookingIntentCreate, db: DbSession):
    if not db.get(Listing, payload.listing_id):
        raise HTTPException(status_code=404, detail="Listing not found")
    intent = BookingIntent(**payload.model_dump(), status="draft")
    db.add(intent)
    db.flush()
    db.add(AuditEvent(actor="system", action="booking_intent.created", entity_type="booking_intent",
                      entity_id=intent.id, details={"guests": intent.guests}))
    db.commit()
    return {"id": intent.id, "status": intent.status,
            "message": "Intent created; no reservation or payment was made."}

@router.post("/booking-intents/{intent_id}/quotes", status_code=status.HTTP_201_CREATED)
def create_quote(intent_id: str, payload: QuoteCreate, db: DbSession):
    if not db.get(BookingIntent, intent_id):
        raise HTTPException(status_code=404, detail="Booking intent not found")
    latest = db.scalar(select(Quote).where(Quote.booking_intent_id == intent_id).order_by(Quote.version.desc()))
    quote = Quote(booking_intent_id=intent_id, version=(latest.version + 1 if latest else 1),
                  **payload.model_dump(exclude={"currency"}), currency=payload.currency.upper())
    db.add(quote)
    db.flush()
    db.add(AuditEvent(actor="system", action="quote.created", entity_type="quote",
                      entity_id=quote.id, details={"version": quote.version, "total_minor": quote.total_minor}))
    db.commit()
    return {"id": quote.id, "version": quote.version, "status": quote.quote_status,
            "total_minor": quote.total_minor, "currency": quote.currency}

@router.post("/booking-intents/{intent_id}/approvals", status_code=status.HTTP_201_CREATED)
def record_approval(intent_id: str, payload: ApprovalCreate, db: DbSession):
    if not db.get(BookingIntent, intent_id):
        raise HTTPException(status_code=404, detail="Booking intent not found")
    quote = db.get(Quote, payload.quote_id)
    if not quote or quote.booking_intent_id != intent_id:
        raise HTTPException(status_code=404, detail="Quote not found for this intent")
    latest = db.scalar(select(Quote).where(Quote.booking_intent_id == intent_id).order_by(Quote.version.desc()))
    if latest.id != quote.id:
        raise HTTPException(status_code=409, detail="Quote superseded; approval must target latest version")
    if quote.valid_until and quote.valid_until < datetime.now(UTC):
        raise HTTPException(status_code=409, detail="Quote has expired")
    approval = Approval(booking_intent_id=intent_id, quote_id=quote.id, quote_version=quote.version,
                        total_minor=quote.total_minor, currency=quote.currency,
                        decision=payload.decision, decided_by=payload.decided_by)
    db.add(approval)
    db.add(AuditEvent(actor=payload.decided_by, action=f"quote.{payload.decision}",
                      entity_type="quote", entity_id=quote.id,
                      details={"version": quote.version, "total_minor": quote.total_minor, "currency": quote.currency}))
    db.commit()
    return {"approval_id": approval.id, "decision": approval.decision,
            "quote_version": approval.quote_version, "payment_executed": False}
