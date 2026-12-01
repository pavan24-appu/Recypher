"""Request bodies (strict: unknown fields rejected)."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator

from app.domain import MaterialCategory, PhysicalState, QuoteStatus, ReviewStatus

Str = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
LongStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=6000)]
Lat = Annotated[float, Field(ge=-90, le=90)]
Lon = Annotated[float, Field(ge=-180, le=180)]
Pct = Annotated[Decimal, Field(ge=0, le=100)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- auth
class RegisterIn(Strict):
    email: EmailStr
    password: Annotated[str, Field(min_length=12, max_length=256)]
    role: Literal["sender", "receiver"]          # technical_reviewer is provisioned by an admin CLI
    display_name: Str
    org_name: Str | None = None


class LoginIn(Strict):
    email: EmailStr
    password: Annotated[str, Field(min_length=1, max_length=256)]


# ---------------------------------------------------------------- facilities / listings
class FacilityIn(Strict):
    legal_entity_name: Str
    plant_address: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None
    facility_code: Str | None = None
    contact_name: Str | None = None
    contact_phone: Annotated[str, StringConstraints(pattern=r"^[0-9+\-\s()]{7,20}$")] | None = None
    contact_email: EmailStr | None = None
    district: Str
    state: Str = "Karnataka"
    industry: Str | None = None
    latitude: Lat
    longitude: Lon


class ListingIn(Strict):
    facility_id: str
    title: Str
    material_category: MaterialCategory
    raw_description: LongStr
    quantity_tonnes: Annotated[Decimal, Field(gt=0, le=10_000_000)]
    # Optional specs stay NULL when not declared — never defaulted or guessed.
    unit_price_inr: Annotated[Decimal, Field(ge=0, le=10_000_000)] | None = None
    physical_state: PhysicalState | None = None
    moisture_pct: Pct | None = None
    purity_pct: Pct | None = None
    chemical_composition: dict[str, float] | None = None
    available_from: date | None = None

    @field_validator("chemical_composition")
    @classmethod
    def _chem(cls, v):
        if v is None:
            return v
        if len(v) > 40:
            raise ValueError("too many components")
        for k, x in v.items():
            if not (1 <= len(k) <= 40) or not (0 <= x <= 100):
                raise ValueError("components must be name -> percentage (0–100)")
        return v


class ListingPatch(Strict):
    title: Str | None = None
    material_category: MaterialCategory | None = None
    raw_description: LongStr | None = None
    quantity_tonnes: Annotated[Decimal, Field(gt=0, le=10_000_000)] | None = None
    unit_price_inr: Annotated[Decimal, Field(ge=0, le=10_000_000)] | None = None
    physical_state: PhysicalState | None = None
    moisture_pct: Pct | None = None
    purity_pct: Pct | None = None
    chemical_composition: dict[str, float] | None = None
    available_from: date | None = None
    status: Literal["active", "paused", "closed"] | None = None


# ---------------------------------------------------------------- requirements
class RequiredSpecs(Strict):
    max_moisture_pct: Pct | None = None
    min_purity_pct: Pct | None = None
    physical_states: list[PhysicalState] | None = None


class RequirementIn(Strict):
    title: Str
    material_category: MaterialCategory
    quantity_tonnes: Annotated[Decimal, Field(gt=0, le=10_000_000)]
    min_lot_tonnes: Annotated[Decimal, Field(gt=0)] | None = None
    max_price_inr: Annotated[Decimal, Field(ge=0, le=10_000_000)]
    origin_label: Str
    latitude: Lat
    longitude: Lon
    radius_km: Annotated[Decimal, Field(gt=0, le=1500)]
    end_use: Str | None = None
    required_specs: RequiredSpecs = RequiredSpecs()


class RequirementPatch(Strict):
    title: Str | None = None
    quantity_tonnes: Annotated[Decimal, Field(gt=0)] | None = None
    min_lot_tonnes: Annotated[Decimal, Field(gt=0)] | None = None
    max_price_inr: Annotated[Decimal, Field(ge=0)] | None = None
    radius_km: Annotated[Decimal, Field(gt=0, le=1500)] | None = None
    end_use: Str | None = None
    required_specs: RequiredSpecs | None = None
    status: Literal["active", "fulfilled", "archived"] | None = None


# ---------------------------------------------------------------- deals / quotes
class EngageIn(Strict):
    requirement_id: str | None = None
    note: Annotated[str, StringConstraints(max_length=500)] | None = None


class QuoteIn(Strict):
    requirement_id: str
    listing_id: str
    quantity_tonnes: Annotated[Decimal, Field(gt=0)]
    proposed_price_inr: Annotated[Decimal, Field(ge=0)] | None = None
    delivery_window: Annotated[str, StringConstraints(max_length=120)] | None = None
    message: Annotated[str, StringConstraints(max_length=2000)] | None = None
    freight_rate_inr_per_tkm: Annotated[Decimal, Field(ge=0, le=100)] | None = None


class QuoteStatusIn(Strict):
    status: QuoteStatus
    response: Annotated[str, StringConstraints(max_length=2000)] | None = None


# ---------------------------------------------------------------- review
class AnnotationIn(Strict):
    field: Annotated[str, StringConstraints(max_length=60)] | None = None
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class ReviewStatusIn(Strict):
    status: ReviewStatus
    note: Annotated[str, StringConstraints(max_length=2000)] | None = None
