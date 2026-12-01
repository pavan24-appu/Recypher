"""ORM mappings. migrations/*.sql is the authoritative schema; keep these in sync.

``location`` columns are GENERATED in Postgres from latitude/longitude and are only
used inside raw spatial SQL (ST_DWithin / ST_Distance), so they are not mapped here.
"""
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, LargeBinary, Numeric, String, Text, text
from sqlalchemy.dialects.postgresql import ENUM, INET, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.domain import ListingStatus, MaterialCategory, PhysicalState, QuoteStatus, ReviewStatus, Role


def _pg_enum(enum_cls, name: str) -> ENUM:
    return ENUM(enum_cls, name=name, create_type=False, values_callable=lambda e: [m.value for m in e])


RoleT = _pg_enum(Role, "user_role")
CategoryT = _pg_enum(MaterialCategory, "material_category")
StateT = _pg_enum(PhysicalState, "physical_state")
ListingStatusT = _pg_enum(ListingStatus, "listing_status")
ReviewStatusT = _pg_enum(ReviewStatus, "review_status")
QuoteStatusT = _pg_enum(QuoteStatus, "quote_status")
_uuid_pk = dict(primary_key=True, server_default=text("gen_random_uuid()"))


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), **_uuid_pk)
    email: Mapped[str] = mapped_column(Text)
    password_hash: Mapped[str] = mapped_column(Text)
    role: Mapped[Role] = mapped_column(RoleT)
    display_name: Mapped[str] = mapped_column(Text)
    org_name: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), **_uuid_pk)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    family_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True))
    token_hash: Mapped[bytes] = mapped_column(LargeBinary)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ip: Mapped[str | None] = mapped_column(INET)
    user_agent: Mapped[str | None] = mapped_column(Text)


class AuthThrottle(Base):
    __tablename__ = "auth_throttle"
    key: Mapped[str] = mapped_column(Text, primary_key=True)
    failures: Mapped[int] = mapped_column(Integer, default=0)
    window_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_allowed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class Facility(Base):
    __tablename__ = "facilities"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), **_uuid_pk)
    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    legal_entity_name: Mapped[str] = mapped_column(Text)
    plant_address: Mapped[str | None] = mapped_column(Text)
    facility_code: Mapped[str | None] = mapped_column(Text)
    contact_name: Mapped[str | None] = mapped_column(Text)
    contact_phone: Mapped[str | None] = mapped_column(Text)
    contact_email: Mapped[str | None] = mapped_column(Text)
    district: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text, server_default=text("'Karnataka'"))
    industry: Mapped[str | None] = mapped_column(Text)
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    is_sample: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class Listing(Base):
    __tablename__ = "listings"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), **_uuid_pk)
    owner_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    facility_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("facilities.id"))
    title: Mapped[str] = mapped_column(Text)
    material_category: Mapped[MaterialCategory] = mapped_column(CategoryT)
    raw_description: Mapped[str] = mapped_column(Text)
    quantity_tonnes: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    unit_price_inr: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    physical_state: Mapped[PhysicalState | None] = mapped_column(StateT)
    moisture_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    purity_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    chemical_composition: Mapped[dict | None] = mapped_column(JSONB)
    available_from: Mapped[date | None] = mapped_column(Date)
    normalized: Mapped[dict | None] = mapped_column(JSONB)
    normalization_method: Mapped[str | None] = mapped_column(String)
    normalization_model: Mapped[str | None] = mapped_column(Text)
    normalization_note: Mapped[str | None] = mapped_column(Text)
    status: Mapped[ListingStatus] = mapped_column(ListingStatusT, server_default=text("'active'"))
    review_status: Mapped[ReviewStatus] = mapped_column(ReviewStatusT, server_default=text("'Technical review pending'"))
    is_sample: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class ListingDocument(Base):
    __tablename__ = "listing_documents"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), **_uuid_pk)
    listing_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("listings.id"))
    filename: Mapped[str] = mapped_column(Text)
    content_type: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(Text)
    storage_key: Mapped[str] = mapped_column(Text)
    uploaded_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class Requirement(Base):
    __tablename__ = "requirements"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), **_uuid_pk)
    receiver_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    title: Mapped[str] = mapped_column(Text)
    material_category: Mapped[MaterialCategory] = mapped_column(CategoryT)
    quantity_tonnes: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    min_lot_tonnes: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    max_price_inr: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    origin_label: Mapped[str] = mapped_column(Text)
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    radius_km: Mapped[Decimal] = mapped_column(Numeric(7, 2))
    end_use: Mapped[str | None] = mapped_column(Text)
    required_specs: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    status: Mapped[str] = mapped_column(Text, server_default=text("'active'"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class DealLike(Base):
    __tablename__ = "deal_likes"
    receiver_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), primary_key=True)
    listing_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("listings.id"), primary_key=True)
    requirement_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("requirements.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class ShortlistedDeal(Base):
    __tablename__ = "shortlisted_deals"
    receiver_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), primary_key=True)
    listing_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("listings.id"), primary_key=True)
    requirement_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("requirements.id"))
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class DisclosureGrant(Base):
    __tablename__ = "disclosure_grants"
    receiver_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), primary_key=True)
    listing_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("listings.id"), primary_key=True)
    reason: Mapped[str] = mapped_column(Text)
    granted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class QuoteRequest(Base):
    __tablename__ = "quote_requests"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), **_uuid_pk)
    requirement_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("requirements.id"))
    listing_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("listings.id"))
    receiver_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    sender_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    quantity_tonnes: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    proposed_price_inr: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    delivery_window: Mapped[str | None] = mapped_column(Text)
    message: Mapped[str | None] = mapped_column(Text)
    cost_snapshot: Mapped[dict | None] = mapped_column(JSONB)
    status: Mapped[QuoteStatus] = mapped_column(QuoteStatusT, server_default=text("'Pending'"))
    sender_response: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class MatchSnapshot(Base):
    __tablename__ = "match_snapshots"
    requirement_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("requirements.id"), primary_key=True)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))
    candidate_count: Mapped[int] = mapped_column(Integer)
    routed_count: Mapped[int] = mapped_column(Integer)
    lowest_delivered_inr_per_t: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    freight_rate_inr_per_tkm: Mapped[Decimal] = mapped_column(Numeric(8, 3))


class ReviewAnnotation(Base):
    __tablename__ = "review_annotations"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), **_uuid_pk)
    listing_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("listings.id"))
    reviewer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    field: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class ReviewStatusHistory(Base):
    __tablename__ = "review_status_history"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    listing_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("listings.id"))
    reviewer_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    from_status: Mapped[ReviewStatus] = mapped_column(ReviewStatusT)
    to_status: Mapped[ReviewStatus] = mapped_column(ReviewStatusT)
    note: Mapped[str | None] = mapped_column(Text)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))
