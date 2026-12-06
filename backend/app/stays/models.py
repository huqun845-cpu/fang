"""Data shapes for short-stay (daily rental) collection."""
from dataclasses import dataclass
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

Platform = Literal["booking", "airbnb", "agoda"]
PLATFORMS: tuple[Platform, ...] = ("booking", "airbnb", "agoda")


@dataclass(frozen=True)
class Area:
    key: str
    label: str
    booking_dest_id: int
    agoda_city_id: int
    # north, east, south, west
    airbnb_bounds: tuple[float, float, float, float]


AREAS: dict[str, Area] = {
    "kuala-lumpur": Area("kuala-lumpur", "Kuala Lumpur", -2403010, 14524,
                         (3.245, 101.775, 3.040, 101.600)),
}


class StayQuery(BaseModel):
    area: str = "kuala-lumpur"
    check_in: date
    check_outs: list[date] = Field(min_length=1, max_length=4)
    bedrooms: list[int] = Field(default_factory=lambda: [2, 3, 4], min_length=1)
    platforms: list[Platform] = Field(default_factory=lambda: list(PLATFORMS), min_length=1)
    max_calls: int = Field(default=400, ge=1, le=3000)
    agoda_max_pages: int = Field(default=20, ge=1, le=100)

    @field_validator("bedrooms")
    @classmethod
    def _beds(cls, v: list[int]) -> list[int]:
        v = sorted({b for b in v if 1 <= b <= 8})
        if not v:
            raise ValueError("bedrooms must be between 1 and 8")
        return v

    @model_validator(mode="after")
    def _dates(self):
        if self.area not in AREAS:
            raise ValueError(f"unknown area {self.area}")
        self.check_outs = sorted(set(self.check_outs))
        if any(c <= self.check_in for c in self.check_outs):
            raise ValueError("every check-out must be after check-in")
        if any((c - self.check_in).days > 30 for c in self.check_outs):
            raise ValueError("stays longer than 30 nights are not supported")
        return self


class Price(BaseModel):
    check_out: date
    nights: int
    total: float
    per_night: float
    currency: str = "MYR"
    url: str = ""


class Stay(BaseModel):
    """One listing on one platform, with a price for every check-out date it was found for."""
    platform: Platform
    listing_id: str
    name: str
    url: str
    lat: float
    lon: float
    bedrooms: int | None = None
    bedrooms_source: Literal["listing", "unit", "filter", "unknown"] = "unknown"
    beds: int | None = None
    bathrooms: float | None = None
    unit: str = ""
    address: str = ""
    area: str = ""
    rating: float | None = None          # 0-10 on every platform
    reviews: int | None = None
    photos: list[str] = Field(default_factory=list)
    free_cancellation: bool | None = None
    no_prepayment: bool | None = None
    tags: list[str] = Field(default_factory=list)
    size_sqm: float | None = None
    prices: dict[str, Price] = Field(default_factory=dict)
    station: str = ""
    station_line: str = ""
    station_m: int | None = None
    walk_min: int | None = None
    group: str = ""
    cheapest_in_group: bool = True
    group_platforms: list[Platform] = Field(default_factory=list)

    @property
    def key(self) -> str:
        return f"{self.platform}:{self.listing_id}"
