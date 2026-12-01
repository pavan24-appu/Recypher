"""Spatial discovery map feed + portal KPIs."""
from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.db import get_db
from app.domain import ListingStatus, MaterialCategory, QuoteStatus, Role
from app.models import DealLike, Listing, MatchSnapshot, QuoteRequest, Requirement, ShortlistedDeal
from app.security.deps import CurrentUser, get_current_user, require_roles
from app.services.deal_context import granted_listing_ids, load_bundle, present

router = APIRouter(prefix="/api", tags=["discovery"])


@router.get("/map/listings")
def map_listings(lat: float = Query(..., ge=-90, le=90), lon: float = Query(..., ge=-180, le=180),
                 radius_km: float = Query(100, gt=0, le=500), category: MaterialCategory | None = None,
                 q: str | None = Query(None, max_length=80), user: CurrentUser = Depends(get_current_user),
                 db: Session = Depends(get_db)):
    """Active listings within radius (PostGIS ST_DWithin on geography). Coordinates are
    masked to a grid-cell centroid for every seller the viewer has not unsealed."""
    params: dict = {"lat": lat, "lon": lon, "m": radius_km * 1000}
    where = ["l.status = 'active'", "ST_DWithin(f.location, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography, :m)"]
    if category:
        where.append("l.material_category = CAST(:cat AS material_category)")
        params["cat"] = category.value
    if q:
        # Keyword search over structured material fields only. Free text (title/description) is
        # excluded: it may contain seller names, and match/no-match would act as an identity oracle.
        where.append("(l.material_category::text ILIKE :q OR coalesce(l.normalized->>'material','') ILIKE :q "
                     "OR f.district ILIKE :q)")
        params["q"] = f"%{q.replace('%', '').replace('_', '')}%"
    rows = db.execute(text(f"""
        SELECT l.id, ST_Distance(f.location, ST_SetSRID(ST_MakePoint(:lon, :lat), 4326)::geography) / 1000.0 AS km
        FROM listings l JOIN facilities f ON f.id = l.facility_id
        WHERE {' AND '.join(where)} ORDER BY km LIMIT 300"""), params).all()
    ids = [r.id for r in rows]
    grants = granted_listing_ids(db, user.id, ids) if user.role == Role.RECEIVER else set()
    items = []
    for r in rows:
        b = load_bundle(db, r.id)
        if b:
            items.append(present(user, *b, has_grant=r.id in grants))  # type: ignore[misc]
    return {"center": {"lat": lat, "lon": lon}, "radius_km": radius_km, "items": items,
            "note": "Straight-line search radius (PostGIS). Road distances are computed per deal via OSRM."}


@router.get("/kpis/sender")
def sender_kpis(user: CurrentUser = Depends(require_roles(Role.SENDER)), db: Session = Depends(get_db)):
    active = db.execute(select(func.count(), func.coalesce(func.sum(Listing.quantity_tonnes), 0))
                        .where(Listing.owner_id == user.id, Listing.status == ListingStatus.ACTIVE)).one()
    # Match volume: active buyer requirements whose hard spatial/category/budget predicates admit one of my listings.
    match_volume = db.scalar(text("""
        SELECT count(DISTINCT r.id) FROM requirements r
        JOIN listings l ON l.material_category = r.material_category AND l.status = 'active' AND l.owner_id = :u
        JOIN facilities f ON f.id = l.facility_id
        WHERE r.status = 'active' AND ST_DWithin(f.location, r.location, r.radius_km * 1000)
          AND (l.unit_price_inr IS NULL OR l.unit_price_inr <= r.max_price_inr)"""), {"u": user.id})
    pending = db.scalar(select(func.count()).select_from(QuoteRequest).where(
        QuoteRequest.sender_id == user.id, QuoteRequest.status == QuoteStatus.PENDING))
    recent = db.scalars(select(QuoteRequest).where(QuoteRequest.sender_id == user.id)
                        .order_by(QuoteRequest.created_at.desc()).limit(5)).all()
    return {
        "active_listings": active[0], "total_active_tonnage": str(Decimal(active[1])),
        "match_volume": match_volume or 0, "incoming_connection_requests": pending or 0,
        "recent_enquiries": [{"id": str(q.id), "listing_id": str(q.listing_id), "quantity_tonnes": str(q.quantity_tonnes),
                              "status": q.status.value, "created_at": q.created_at.isoformat()} for q in recent],
    }


@router.get("/kpis/receiver")
def receiver_kpis(user: CurrentUser = Depends(require_roles(Role.RECEIVER)), db: Session = Depends(get_db)):
    active_reqs = db.scalar(select(func.count()).select_from(Requirement).where(
        Requirement.receiver_id == user.id, Requirement.status == "active")) or 0
    snaps = db.execute(select(MatchSnapshot).join(Requirement, Requirement.id == MatchSnapshot.requirement_id)
                       .where(Requirement.receiver_id == user.id, Requirement.status == "active")).scalars().all()
    lowest = min((s for s in snaps if s.lowest_delivered_inr_per_t is not None),
                 key=lambda s: s.lowest_delivered_inr_per_t, default=None)
    liked = db.scalar(select(func.count()).select_from(DealLike).where(DealLike.receiver_id == user.id)) or 0
    saved = db.scalar(select(func.count()).select_from(ShortlistedDeal).where(ShortlistedDeal.receiver_id == user.id)) or 0
    pending = db.scalar(select(func.count()).select_from(QuoteRequest).where(
        QuoteRequest.receiver_id == user.id, QuoteRequest.status == QuoteStatus.PENDING)) or 0
    return {
        "active_requirements": active_reqs,
        "candidate_matches": sum(s.candidate_count for s in snaps),
        "liked_deals": liked, "saved_deals": saved,
        "lowest_estimated_landed_cost": None if lowest is None else {
            "delivered_inr_per_t": str(lowest.lowest_delivered_inr_per_t),
            "freight_rate_inr_per_tkm": str(lowest.freight_rate_inr_per_tkm),
            "as_of": lowest.computed_at.isoformat(), "requirement_id": str(lowest.requirement_id),
            "label": "Estimate using a demonstration freight-rate assumption."},
        "pending_quote_requests": pending,
    }
