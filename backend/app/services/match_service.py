"""Orchestrates: PostGIS candidate query -> hard predicates -> OSRM table -> scoring ->
transport prediction -> landed cost -> feasible-deal ranking -> per-viewer redaction."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.domain import FREIGHT_RATE_DISCLAIMER, MATCH_DISCLAIMER
from app.models import DealLike, Facility, Listing, ListingDocument, MatchSnapshot, QuoteRequest, Requirement, ShortlistedDeal
from app.security.deps import CurrentUser
from app.services.deal_context import granted_listing_ids, present, row_dict
from app.services.landed_cost import compute_landed_cost, lowest_delivered_index
from app.services.matching import (CandidateInput, DealCandidate, RequirementInput, hard_filter,
                                   rank_feasible_deals, score_candidate)
from app.services.osrm import OSRMClient, Route, RoutingUnavailable
from app.services.transport import predict_transport


def requirement_input(r: Requirement) -> RequirementInput:
    return RequirementInput(r.material_category.value, r.quantity_tonnes, r.max_price_inr, r.radius_km,
                            r.min_lot_tonnes, r.required_specs or {})


def sealed_distance(km: float, step: int) -> float:
    return float(max(step, int(round(km / step)) * step))


async def compute_matches(db: Session, req: Requirement, user: CurrentUser, *, freight_rate: Decimal,
                          weights: dict[str, float], osrm: OSRMClient) -> dict:
    s = get_settings()
    rows = db.execute(text("""
        SELECT l.id, ST_Distance(f.location, r.location) / 1000.0 AS geo_km
        FROM requirements r
        JOIN listings l   ON l.material_category = r.material_category AND l.status = 'active'
        JOIN facilities f ON f.id = l.facility_id
        WHERE r.id = :rid
          AND l.owner_id <> :uid
          AND ST_DWithin(f.location, r.location, r.radius_km * 1000)
        ORDER BY geo_km
        LIMIT 60"""), {"rid": req.id, "uid": user.id}).all()

    ids = [r.id for r in rows]
    geo = {r.id: float(r.geo_km) for r in rows}
    listings = {l.id: l for l in db.scalars(select(Listing).where(Listing.id.in_(ids)))} if ids else {}
    facilities = {f.id: f for f in db.scalars(select(Facility).where(
        Facility.id.in_({l.facility_id for l in listings.values()})))} if listings else {}
    docs: dict = {}
    for d in (db.scalars(select(ListingDocument).where(ListingDocument.listing_id.in_(ids))) if ids else []):
        docs.setdefault(d.listing_id, []).append(d)

    rin = requirement_input(req)
    passed, excluded = [], []
    for lid in ids:
        l = listings[lid]
        cand = _candidate(l, geo[lid], "geodesic_prefilter", geo[lid])
        ok, reasons = hard_filter(rin, cand)
        (passed if ok else excluded).append((lid, reasons))

    # ---- road routing (one OSRM table call); failure => no road metrics at all
    routing = {"status": "ok", "message": None}
    routes: dict = {}
    if passed:
        try:
            table = await osrm.table((req.latitude, req.longitude),
                                     [(facilities[listings[lid].facility_id].latitude,
                                       facilities[listings[lid].facility_id].longitude) for lid, _ in passed])
            routes = {lid: rt for (lid, _), rt in zip(passed, table)}
            if any(v is None for v in routes.values()):
                routing = {"status": "partial", "message": "Some suppliers have no road connection in the routing graph."}
        except RoutingUnavailable as e:
            routing = {"status": "unavailable", "message": "Routing service unavailable", "reason": e.reason}

    grants = granted_listing_ids(db, user.id, [lid for lid, _ in passed])
    liked = {r[0] for r in db.execute(select(DealLike.listing_id).where(DealLike.receiver_id == user.id))}
    shortl = {r[0] for r in db.execute(select(ShortlistedDeal.listing_id).where(ShortlistedDeal.receiver_id == user.id))}
    quotes = {q.listing_id: q.status.value for q in db.scalars(select(QuoteRequest).where(
        QuoteRequest.requirement_id == req.id, QuoteRequest.receiver_id == user.id))}

    candidates, deal_inputs, costs = [], [], []
    for lid, _ in passed:
        l, f = listings[lid], facilities[listings[lid].facility_id]
        disclosed = lid in grants
        rt: Route | None = routes.get(lid)
        route_summary, landed = None, None
        if rt is not None:
            km = rt.distance_km if disclosed else sealed_distance(rt.distance_km, s.sealed_distance_rounding_km)
            route_summary = {
                "distance_km": round(km, 2),
                "duration_min": round(rt.duration_min, 1) if disclosed else float(max(5, round(rt.duration_min / 5) * 5)),
                "precision": "exact" if disclosed else f"rounded_{s.sealed_distance_rounding_km}km_until_disclosed",
                "source": "osrm",
            }
            if l.unit_price_inr is not None:
                landed = compute_landed_cost(
                    road_distance_km=Decimal(str(round(km, 2))), freight_rate_inr_per_tkm=freight_rate,
                    material_price_inr_per_t=l.unit_price_inr, required_quantity_t=req.quantity_tonnes,
                    distance_basis="osrm_road" if disclosed else "osrm_road_rounded_until_disclosed")
        dist_for_score = route_summary["distance_km"] if route_summary else geo[lid]
        match = score_candidate(rin, _candidate(l, dist_for_score, "osrm_road" if route_summary else "geodesic_prefilter",
                                                geo[lid]), weights)
        transport = predict_transport(category=l.material_category.value,
                                      physical_state=l.physical_state.value if l.physical_state else None,
                                      moisture_pct=l.moisture_pct,
                                      tonnage=min(l.quantity_tonnes, req.quantity_tonnes),
                                      road_km=route_summary["distance_km"] if route_summary else None)
        coverage = float(min(Decimal(1), l.quantity_tonnes / req.quantity_tonnes))
        deal_inputs.append(DealCandidate(match, landed.delivered_cost_inr_per_t if landed else None,
                                         coverage, transport.feasibility))
        costs.append(landed)
        candidates.append({
            "listing": present(user, l, f, docs.get(lid, []), disclosed),
            "match": match.as_json(),
            "route": route_summary,
            "landed_cost": landed.as_json() if landed else None,
            "landed_cost_unavailable_reason": None if landed else (
                "Price not declared by supplier." if l.unit_price_inr is None and rt is not None
                else "Routing service unavailable — no road distance, so no freight estimate."),
            "transport": transport.as_json(),
            "engagement": {"liked": lid in liked, "shortlisted": lid in shortl, "quote_status": quotes.get(lid),
                           "disclosed": disclosed},
            "is_lowest_delivered": False,
        })

    low = lowest_delivered_index(costs)
    if low is not None:
        candidates[low]["is_lowest_delivered"] = True
    ranked, not_ranked = rank_feasible_deals(deal_inputs)

    snap = db.get(MatchSnapshot, req.id)
    if snap is None:
        snap = MatchSnapshot(requirement_id=req.id)
        db.add(snap)
    snap.candidate_count = len(candidates)
    snap.routed_count = sum(1 for c in candidates if c["route"])
    snap.lowest_delivered_inr_per_t = costs[low].delivered_cost_inr_per_t if low is not None else None  # type: ignore[union-attr]
    snap.freight_rate_inr_per_tkm = freight_rate
    snap.computed_at = datetime.now(timezone.utc)

    return {
        "requirement": {k: (str(v) if isinstance(v, Decimal) else v) for k, v in row_dict(req).items()
                        if k not in ("receiver_id",)},
        "weights": weights,
        "disclaimer": MATCH_DISCLAIMER,
        "freight_rate": {"value_inr_per_tkm": str(freight_rate), "label": FREIGHT_RATE_DISCLAIMER},
        "routing": routing,
        "recommended_feasible_deals": ranked,
        "not_ranked": not_ranked,
        "candidates": candidates,
        "excluded_by_hard_constraints": {"count": len(excluded), "reasons": [r for _, rs in excluded for r in rs]},
    }


def _candidate(l: Listing, distance_km: float, basis: str, prefilter_km: float) -> CandidateInput:
    norm = l.normalized or {}
    return CandidateInput(
        listing_id=str(l.id), category=l.material_category.value, quantity_tonnes=l.quantity_tonnes,
        unit_price_inr=l.unit_price_inr, physical_state=l.physical_state.value if l.physical_state else None,
        moisture_pct=l.moisture_pct, purity_pct=l.purity_pct, chemical_composition=l.chemical_composition,
        distance_km=float(distance_km), distance_basis=basis, prefilter_km=prefilter_km,
        normalized_category=norm.get("category"), normalized_material=norm.get("material"))
