"""Receiver portal: requirement intake + matching + route inspection."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.domain import FREIGHT_RATE_DISCLAIMER, Role
from app.errors import not_found, routing_unavailable, unprocessable
from app.models import Requirement
from app.schemas import RequirementIn, RequirementPatch
from app.security.deps import ClientMeta, CurrentUser, client_meta, deny_ownership, require_roles
from app.services.deal_context import granted_listing_ids, load_bundle, parse_uuid, row_dict
from app.services.landed_cost import compute_landed_cost
from app.services.match_service import compute_matches
from app.services.matching import validate_weights
from app.services.osrm import OSRMClient, RoutingUnavailable
from app.services.redaction import mask_route_for_sealed

router = APIRouter(prefix="/api", tags=["receiver"])
receiver_only = require_roles(Role.RECEIVER)

KUNIGAL_PRESET = {
    "title": "Fly ash for brick manufacturing — Kunigal",
    "material_category": "Fly ash",
    "quantity_tonnes": "500",
    "max_price_inr": "800",
    "origin_label": "Kunigal, Karnataka",
    "latitude": 13.0230, "longitude": 77.0290,
    "radius_km": "100",
    "end_use": "Brick manufacturing",
    "required_specs": {"max_moisture_pct": None, "min_purity_pct": None, "physical_states": None},
}


def get_osrm() -> OSRMClient:
    s = get_settings()
    return OSRMClient(s.osrm_url, s.osrm_timeout_s)


def _ser(r: Requirement) -> dict:
    d = row_dict(r)
    return {k: (str(v) if isinstance(v, Decimal) else v) for k, v in d.items()} | {"id": str(r.id), "receiver_id": str(r.receiver_id)}


def _owned(db: Session, user: CurrentUser, meta: ClientMeta, rid_raw: str) -> Requirement:
    rid = parse_uuid(rid_raw)
    r = db.get(Requirement, rid) if rid else None
    if r is None or r.receiver_id != user.id:
        if r is not None:
            deny_ownership(user, meta, "requirement", rid)
        raise not_found("Requirement")
    return r


@router.get("/requirements/presets")
def presets(_: CurrentUser = Depends(receiver_only)):
    return {"kunigal_fly_ash": KUNIGAL_PRESET}


@router.get("/requirements")
def list_requirements(user: CurrentUser = Depends(receiver_only), db: Session = Depends(get_db)):
    return [_ser(r) for r in db.scalars(select(Requirement).where(Requirement.receiver_id == user.id)
                                         .order_by(Requirement.created_at.desc()))]


@router.post("/requirements", status_code=201)
def create_requirement(body: RequirementIn, user: CurrentUser = Depends(receiver_only), db: Session = Depends(get_db)):
    if body.min_lot_tonnes and body.min_lot_tonnes > body.quantity_tonnes:
        raise unprocessable("Minimum lot cannot exceed required quantity.")
    data = body.model_dump(exclude={"required_specs"})
    data["material_category"] = body.material_category
    specs = body.required_specs.model_dump(mode="json")
    r = Requirement(receiver_id=user.id, **data,
                    required_specs={k: v for k, v in specs.items() if v not in (None, [])})
    db.add(r)
    db.flush()
    db.refresh(r)
    return _ser(r)


@router.get("/requirements/{rid}")
def get_requirement(rid: str, user: CurrentUser = Depends(receiver_only), db: Session = Depends(get_db),
                    meta: ClientMeta = Depends(client_meta)):
    return _ser(_owned(db, user, meta, rid))


@router.patch("/requirements/{rid}")
def update_requirement(rid: str, body: RequirementPatch, user: CurrentUser = Depends(receiver_only),
                       db: Session = Depends(get_db), meta: ClientMeta = Depends(client_meta)):
    r = _owned(db, user, meta, rid)
    for k, v in body.model_dump(exclude_unset=True).items():
        if k == "required_specs":
            specs = body.required_specs.model_dump(mode="json") if body.required_specs else {}
            v = {kk: vv for kk, vv in specs.items() if vv not in (None, [])}
        setattr(r, k, v)
    r.updated_at = datetime.now(timezone.utc)
    db.flush()
    db.refresh(r)
    return _ser(r)


@router.delete("/requirements/{rid}", status_code=204)
def archive_requirement(rid: str, user: CurrentUser = Depends(receiver_only), db: Session = Depends(get_db),
                        meta: ClientMeta = Depends(client_meta)):
    r = _owned(db, user, meta, rid)
    r.status = "archived"   # soft delete: quote history references it


@router.get("/requirements/{rid}/matches")
async def matches(rid: str, freight_rate: Decimal | None = Query(None, ge=0, le=100),
                  w_material: float | None = None, w_quantity: float | None = None,
                  w_specification: float | None = None, w_price: float | None = None,
                  w_proximity: float | None = None,
                  user: CurrentUser = Depends(receiver_only), db: Session = Depends(get_db),
                  meta: ClientMeta = Depends(client_meta), osrm: OSRMClient = Depends(get_osrm)):
    r = _owned(db, user, meta, rid)
    s = get_settings()
    custom = {"material": w_material, "quantity": w_quantity, "specification": w_specification,
              "price": w_price, "proximity": w_proximity}
    if any(v is not None for v in custom.values()):
        try:
            weights = validate_weights({k: (v if v is not None else 0.0) for k, v in custom.items()})
        except ValueError as e:
            raise unprocessable(str(e)) from None
    else:
        weights = s.match_weights
    return await compute_matches(db, r, user, freight_rate=freight_rate if freight_rate is not None
                                 else s.default_freight_rate_inr_per_tkm, weights=weights, osrm=osrm)


@router.get("/requirements/{rid}/deals/{listing_id}/route")
async def deal_route(rid: str, listing_id: str, freight_rate: Decimal | None = Query(None, ge=0, le=100),
                     user: CurrentUser = Depends(receiver_only), db: Session = Depends(get_db),
                     meta: ClientMeta = Depends(client_meta), osrm: OSRMClient = Depends(get_osrm)):
    r = _owned(db, user, meta, rid)
    lid = parse_uuid(listing_id)
    b = load_bundle(db, lid) if lid else None
    if b is None or b[0].status.value != "active":
        raise not_found("Listing")
    listing, fac, _ = b
    s = get_settings()
    try:
        rt = await osrm.route((r.latitude, r.longitude), (fac.latitude, fac.longitude))
    except RoutingUnavailable as e:
        raise routing_unavailable(e.reason) from None
    disclosed = bool(granted_listing_ids(db, user.id, [listing.id]))
    route = rt.as_json() if disclosed else mask_route_for_sealed(rt.as_json(), fac.latitude, fac.longitude,
                                                                   s.sealed_distance_rounding_km)
    rate = freight_rate if freight_rate is not None else s.default_freight_rate_inr_per_tkm
    landed = None
    if listing.unit_price_inr is not None:
        landed = compute_landed_cost(
            road_distance_km=Decimal(str(route["distance_km"])), freight_rate_inr_per_tkm=rate,
            material_price_inr_per_t=listing.unit_price_inr, required_quantity_t=r.quantity_tonnes,
            distance_basis="osrm_road" if disclosed else "osrm_road_rounded_until_disclosed").as_json()
    return {"route": route, "origin": {"lat": r.latitude, "lon": r.longitude, "label": r.origin_label},
            "landed_cost": landed, "freight_rate": {"value_inr_per_tkm": str(rate), "label": FREIGHT_RATE_DISCLAIMER},
            "disclosed": disclosed}
