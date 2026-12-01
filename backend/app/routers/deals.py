"""Buyer engagement (like / shortlist -> unseal) and quote / connection requests."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy import or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit import AuditEvent, record
from app.config import get_settings
from app.db import get_db
from app.domain import FREIGHT_RATE_DISCLAIMER, QUOTE_TRANSITIONS, QuoteStatus, Role
from app.errors import ApiError, conflict, forbidden, not_found, unprocessable
from app.models import DealLike, Listing, QuoteRequest, Requirement, ShortlistedDeal
from app.schemas import EngageIn, QuoteIn, QuoteStatusIn
from app.security.deps import (ClientMeta, CurrentUser, client_meta, deny_ownership, get_current_user,
                               require_roles)
from app.services.deal_context import grant_disclosure, load_bundle, parse_uuid, present
from app.services.landed_cost import compute_landed_cost
from app.services.osrm import OSRMClient, RoutingUnavailable
from app.routers.requirements import get_osrm

router = APIRouter(prefix="/api", tags=["deals"])
receiver_only = require_roles(Role.RECEIVER)


def _active_listing(db: Session, listing_id: str) -> Listing:
    lid = parse_uuid(listing_id)
    l = db.get(Listing, lid) if lid else None
    if l is None or l.status.value != "active":
        raise not_found("Listing")
    return l


def _own_requirement(db: Session, user: CurrentUser, meta: ClientMeta, rid_raw: str | None) -> Requirement | None:
    if rid_raw is None:
        return None
    rid = parse_uuid(rid_raw)
    r = db.get(Requirement, rid) if rid else None
    if r is None or r.receiver_id != user.id:
        if r is not None:
            deny_ownership(user, meta, "requirement", rid)
        raise not_found("Requirement")
    return r


def _unsealed_payload(db: Session, user: CurrentUser, listing: Listing, unsealed_now: bool) -> dict:
    b = load_bundle(db, listing.id)
    return {"listing": present(user, *b, has_grant=True), "unsealed_now": unsealed_now}  # type: ignore[misc]


@router.post("/deals/{listing_id}/like")
def like(listing_id: str, body: EngageIn, user: CurrentUser = Depends(receiver_only), db: Session = Depends(get_db),
         meta: ClientMeta = Depends(client_meta)):
    l = _active_listing(db, listing_id)
    req = _own_requirement(db, user, meta, body.requirement_id)
    db.execute(text("""INSERT INTO deal_likes (receiver_id, listing_id, requirement_id) VALUES (:r, :l, :q)
                       ON CONFLICT (receiver_id, listing_id) DO NOTHING"""),
               {"r": user.id, "l": l.id, "q": req.id if req else None})
    unsealed = grant_disclosure(db, user, meta, l, "like", req.id if req else None)
    return _unsealed_payload(db, user, l, unsealed)


@router.delete("/deals/{listing_id}/like", status_code=204)
def unlike(listing_id: str, user: CurrentUser = Depends(receiver_only), db: Session = Depends(get_db)):
    lid = parse_uuid(listing_id)
    if lid:
        db.execute(text("DELETE FROM deal_likes WHERE receiver_id = :r AND listing_id = :l"), {"r": user.id, "l": lid})
    # Disclosure grant intentionally remains: already-disclosed information cannot be un-disclosed.


@router.post("/deals/{listing_id}/shortlist")
def shortlist(listing_id: str, body: EngageIn, user: CurrentUser = Depends(receiver_only),
              db: Session = Depends(get_db), meta: ClientMeta = Depends(client_meta)):
    l = _active_listing(db, listing_id)
    req = _own_requirement(db, user, meta, body.requirement_id)
    db.execute(text("""INSERT INTO shortlisted_deals (receiver_id, listing_id, requirement_id, note)
                       VALUES (:r, :l, :q, :n)
                       ON CONFLICT (receiver_id, listing_id) DO UPDATE SET note = EXCLUDED.note"""),
               {"r": user.id, "l": l.id, "q": req.id if req else None, "n": body.note})
    unsealed = grant_disclosure(db, user, meta, l, "shortlist", req.id if req else None)
    return _unsealed_payload(db, user, l, unsealed)


@router.delete("/deals/{listing_id}/shortlist", status_code=204)
def unshortlist(listing_id: str, user: CurrentUser = Depends(receiver_only), db: Session = Depends(get_db)):
    lid = parse_uuid(listing_id)
    if lid:
        db.execute(text("DELETE FROM shortlisted_deals WHERE receiver_id = :r AND listing_id = :l"), {"r": user.id, "l": lid})


@router.get("/deals/saved")
def saved(user: CurrentUser = Depends(receiver_only), db: Session = Depends(get_db)):
    likes = {r.listing_id: r for r in db.scalars(select(DealLike).where(DealLike.receiver_id == user.id))}
    shorts = {r.listing_id: r for r in db.scalars(select(ShortlistedDeal).where(ShortlistedDeal.receiver_id == user.id))}
    out = []
    for lid in likes.keys() | shorts.keys():
        b = load_bundle(db, lid)
        if b:
            out.append({"listing": present(user, *b, has_grant=True), "liked": lid in likes,
                        "shortlisted": lid in shorts, "note": shorts[lid].note if lid in shorts else None})
    return out


# ---------------------------------------------------------------- quotes
def _ser_quote(q: QuoteRequest) -> dict:
    return {"id": str(q.id), "requirement_id": str(q.requirement_id), "listing_id": str(q.listing_id),
            "quantity_tonnes": str(q.quantity_tonnes),
            "proposed_price_inr": str(q.proposed_price_inr) if q.proposed_price_inr is not None else None,
            "delivery_window": q.delivery_window, "message": q.message, "cost_snapshot": q.cost_snapshot,
            "status": q.status.value, "sender_response": q.sender_response,
            "created_at": q.created_at.isoformat() if q.created_at else None,
            "updated_at": q.updated_at.isoformat() if q.updated_at else None}


@router.post("/quotes", status_code=201)
async def create_quote(body: QuoteIn, user: CurrentUser = Depends(receiver_only), db: Session = Depends(get_db),
                       meta: ClientMeta = Depends(client_meta), osrm: OSRMClient = Depends(get_osrm)):
    req = _own_requirement(db, user, meta, body.requirement_id)
    assert req is not None
    l = _active_listing(db, body.listing_id)
    if body.quantity_tonnes > l.quantity_tonnes:
        raise unprocessable("Requested quantity exceeds the supplier's declared availability.")
    s = get_settings()
    rate = body.freight_rate_inr_per_tkm if body.freight_rate_inr_per_tkm is not None else s.default_freight_rate_inr_per_tkm
    _, fac, _ = load_bundle(db, l.id)  # type: ignore[misc]
    snapshot: dict = {"freight_rate_inr_per_tkm": str(rate), "freight_rate_label": FREIGHT_RATE_DISCLAIMER,
                      "captured_at": datetime.now(timezone.utc).isoformat()}
    try:
        rt = await osrm.route((req.latitude, req.longitude), (fac.latitude, fac.longitude))
        snapshot["route"] = {"distance_km": round(rt.distance_km, 2), "duration_min": round(rt.duration_min, 1), "source": "osrm"}
        if l.unit_price_inr is not None:
            snapshot["landed_cost"] = compute_landed_cost(
                road_distance_km=Decimal(str(round(rt.distance_km, 2))), freight_rate_inr_per_tkm=rate,
                material_price_inr_per_t=body.proposed_price_inr if body.proposed_price_inr is not None else l.unit_price_inr,
                required_quantity_t=body.quantity_tonnes).as_json()
    except RoutingUnavailable as e:
        snapshot["route"] = None
        snapshot["routing_status"] = {"status": "unavailable", "message": "Routing service unavailable", "reason": e.reason}

    q = QuoteRequest(requirement_id=req.id, listing_id=l.id, receiver_id=user.id, sender_id=l.owner_id,
                     quantity_tonnes=body.quantity_tonnes, proposed_price_inr=body.proposed_price_inr,
                     delivery_window=body.delivery_window, message=body.message, cost_snapshot=snapshot)
    db.add(q)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise conflict("An open quote request already exists for this deal.") from None
    record(AuditEvent.QUOTE_CREATED, actor_id=user.id, actor_role=user.role.value, ip=meta.ip,
           user_agent=meta.user_agent, target_type="quote_request", target_id=q.id,
           details={"listing_id": str(l.id), "requirement_id": str(req.id)})
    # An authorized connection request unseals the seller for this buyer.
    grant_disclosure(db, user, meta, l, "quote_request", req.id)
    db.refresh(q)
    return _ser_quote(q) | _unsealed_payload(db, user, l, False)


@router.get("/quotes")
def list_quotes(user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    if user.role == Role.RECEIVER:
        cond = QuoteRequest.receiver_id == user.id
    elif user.role == Role.SENDER:
        cond = QuoteRequest.sender_id == user.id
    else:
        raise forbidden()
    out = []
    for q in db.scalars(select(QuoteRequest).where(cond).order_by(QuoteRequest.created_at.desc())):
        b = load_bundle(db, q.listing_id)
        item = _ser_quote(q)
        if b:
            item["listing"] = present(user, *b, has_grant=True)   # receivers with a quote hold a grant
        if user.role == Role.SENDER:
            r = db.get(Requirement, q.requirement_id)
            item["requirement"] = {"title": r.title, "origin_label": r.origin_label, "end_use": r.end_use,
                                   "quantity_tonnes": str(r.quantity_tonnes)} if r else None
        out.append(item)
    return out


@router.patch("/quotes/{quote_id}/status")
def change_quote_status(quote_id: str, body: QuoteStatusIn, user: CurrentUser = Depends(get_current_user),
                        db: Session = Depends(get_db), meta: ClientMeta = Depends(client_meta)):
    qid = parse_uuid(quote_id)
    q = db.get(QuoteRequest, qid, with_for_update=True) if qid else None
    party = q is not None and ((user.role == Role.SENDER and q.sender_id == user.id) or
                               (user.role == Role.RECEIVER and q.receiver_id == user.id))
    if not party:
        if q is not None:
            deny_ownership(user, meta, "quote_request", qid)
        raise not_found("Quote request")
    allowed_roles = QUOTE_TRANSITIONS[q.status].get(body.status)
    if allowed_roles is None:
        raise ApiError(409, "invalid_transition", f"Cannot move a quote from {q.status.value} to {body.status.value}.")
    if user.role not in allowed_roles:
        raise forbidden(f"Only {', '.join(sorted(r.value for r in allowed_roles))} may set {body.status.value}.")
    old = q.status
    q.status = body.status
    if user.role == Role.SENDER and body.response is not None:
        q.sender_response = body.response
    q.updated_at = datetime.now(timezone.utc)
    record(AuditEvent.QUOTE_STATUS_CHANGED, actor_id=user.id, actor_role=user.role.value, ip=meta.ip,
           user_agent=meta.user_agent, target_type="quote_request", target_id=q.id,
           details={"from": old.value, "to": body.status.value})
    return _ser_quote(q)
