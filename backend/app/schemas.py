from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ListingCreate(BaseModel):
    title: str = Field(min_length=2, max_length=240)
    city: str = Field(default="Kuala Lumpur", min_length=2, max_length=120)
    address: str | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    property_type: str = "apartment"
    canonical_url: str | None = None
    image_urls: list[str] = Field(default_factory=list)
    amenities: list[str] = Field(default_factory=list)

class ListingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    title: str
    city: str
    address: str | None
    latitude: float | None
    longitude: float | None
    property_type: str
    status: str
    verification_status: str
    canonical_url: str | None
    image_urls: list
    amenities: list

class BookingIntentCreate(BaseModel):
    listing_id: str
    unit_id: str | None = None
    check_in: datetime
    check_out: datetime
    guests: int = Field(ge=1, le=30)
    contact_channel: str | None = None
    contact_reference: str | None = None

    @model_validator(mode="after")
    def valid_stay(self):
        if self.check_out <= self.check_in:
            raise ValueError("check_out must be after check_in")
        return self

class QuoteCreate(BaseModel):
    supplier_name: str = Field(min_length=1, max_length=180)
    total_minor: int = Field(ge=0)
    currency: str = Field(min_length=3, max_length=3)
    valid_until: datetime | None = None
    evidence_url: str | None = None
    terms: dict = Field(default_factory=dict)

class ApprovalCreate(BaseModel):
    quote_id: str
    decision: str = Field(pattern="^(approved|rejected)$")
    decided_by: str = Field(min_length=1, max_length=180)
