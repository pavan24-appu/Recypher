"""Hybrid neuro-symbolic matching (pure).

Symbolic layer: hard predicates (category, minimum lot, budget ceiling, radius,
mandatory specs) remove candidates that *declare* a violation.
Neural layer: the LLM-normalized attributes (if any) feed material similarity.
Scoring: configurable weighted sum with a per-component explanation.

Unknown values are never treated as compatible: they score zero for the affected
component and are surfaced as flags / missing fields.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from app.domain import MATCH_DISCLAIMER, MatchTier

DEFAULT_WEIGHTS: dict[str, float] = {
    "material": 0.35,        # Material / category similarity
    "quantity": 0.25,        # Quantity suitability
    "specification": 0.20,   # Specification completeness & alignment
    "price": 0.10,           # Price suitability
    "proximity": 0.10,       # Spatial proximity
}
SPEC_FIELDS = ("physical_state", "moisture_pct", "purity_pct", "chemical_composition")


def validate_weights(w: dict) -> dict[str, float]:
    if set(w) != set(DEFAULT_WEIGHTS):
        raise ValueError(f"weights must have exactly the keys {sorted(DEFAULT_WEIGHTS)}")
    out = {k: float(v) for k, v in w.items()}
    if any(v < 0 for v in out.values()):
        raise ValueError("weights must be non-negative")
    if abs(sum(out.values()) - 1.0) > 1e-6:
        raise ValueError("weights must sum to 1.0")
    return out


@dataclass(frozen=True)
class RequirementInput:
    category: str
    quantity_tonnes: Decimal
    max_price_inr: Decimal
    radius_km: Decimal
    min_lot_tonnes: Decimal | None = None
    required_specs: dict = field(default_factory=dict)   # max_moisture_pct, min_purity_pct, physical_states

    @property
    def effective_min_lot(self) -> Decimal:
        # Default: a lot must cover at least 20% of the requirement to be worth a truck plan.
        return self.min_lot_tonnes if self.min_lot_tonnes is not None else (self.quantity_tonnes * Decimal("0.2"))


@dataclass(frozen=True)
class CandidateInput:
    listing_id: str
    category: str
    quantity_tonnes: Decimal
    unit_price_inr: Decimal | None
    physical_state: str | None
    moisture_pct: Decimal | None
    purity_pct: Decimal | None
    chemical_composition: dict | None
    distance_km: float                 # road km if routed, else PostGIS geodesic (prefilter only)
    distance_basis: str                # "osrm_road" | "geodesic_prefilter"
    normalized_category: str | None = None
    normalized_material: str | None = None
    prefilter_km: float | None = None  # PostGIS geodesic distance used for the radius predicate


@dataclass
class Component:
    score: float
    weight: float
    explanation: str

    @property
    def contribution(self) -> float:
        return round(self.score * self.weight, 4)

    def as_json(self) -> dict:
        return {"score": round(self.score, 4), "weight": self.weight,
                "contribution": self.contribution, "explanation": self.explanation}


@dataclass
class MatchResult:
    listing_id: str
    composite: float
    tier: MatchTier
    components: dict[str, Component]
    flags: list[str]
    missing_fields: list[str]
    disclaimer: str = MATCH_DISCLAIMER

    def as_json(self) -> dict:
        return {"listing_id": self.listing_id, "composite_score": round(self.composite, 4),
                "tier": self.tier.value, "components": {k: c.as_json() for k, c in self.components.items()},
                "flags": self.flags, "missing_fields": self.missing_fields, "disclaimer": self.disclaimer}


def hard_filter(req: RequirementInput, c: CandidateInput) -> tuple[bool, list[str]]:
    """Exclude only on *declared* violations. Unknown ≠ violation (but ≠ compatible either)."""
    reasons: list[str] = []
    if c.category != req.category:
        reasons.append(f"category {c.category!r} ≠ required {req.category!r}")
    if c.quantity_tonnes < req.effective_min_lot:
        reasons.append(f"available {c.quantity_tonnes} t < minimum lot {req.effective_min_lot} t")
    if c.unit_price_inr is not None and c.unit_price_inr > req.max_price_inr:
        reasons.append(f"price ₹{c.unit_price_inr}/t exceeds ceiling ₹{req.max_price_inr}/t")
    radius_km = c.prefilter_km if c.prefilter_km is not None else c.distance_km
    if Decimal(str(radius_km)) > req.radius_km:
        reasons.append(f"{radius_km:.1f} km beyond {req.radius_km} km search radius")
    rs = req.required_specs or {}
    if rs.get("max_moisture_pct") is not None and c.moisture_pct is not None \
            and c.moisture_pct > Decimal(str(rs["max_moisture_pct"])):
        reasons.append(f"declared moisture {c.moisture_pct}% > max {rs['max_moisture_pct']}%")
    if rs.get("min_purity_pct") is not None and c.purity_pct is not None \
            and c.purity_pct < Decimal(str(rs["min_purity_pct"])):
        reasons.append(f"declared purity {c.purity_pct}% < min {rs['min_purity_pct']}%")
    if rs.get("physical_states") and c.physical_state is not None and c.physical_state not in rs["physical_states"]:
        reasons.append(f"physical state {c.physical_state!r} not in {rs['physical_states']}")
    return (not reasons), reasons


def _required_spec_status(req: RequirementInput, c: CandidateInput) -> tuple[int, int, list[str]]:
    """(satisfied, total_required, missing_required_field_names)."""
    rs = req.required_specs or {}
    checks = [("max_moisture_pct", "moisture_pct", c.moisture_pct),
              ("min_purity_pct", "purity_pct", c.purity_pct),
              ("physical_states", "physical_state", c.physical_state)]
    total = sat = 0
    missing: list[str] = []
    for req_key, field_name, value in checks:
        if not rs.get(req_key):
            continue
        total += 1
        if value is None:
            missing.append(field_name)
        else:
            sat += 1  # hard_filter already removed declared violations
    return sat, total, missing


def score_candidate(req: RequirementInput, c: CandidateInput, weights: dict[str, float] | None = None) -> MatchResult:
    w = validate_weights(weights or DEFAULT_WEIGHTS)
    flags: list[str] = []

    # 1. Material / category similarity
    if c.normalized_category is None:
        mat = Component(0.85, w["material"], "Declared category matches; description not semantically normalized.")
        flags.append("Material identity not confirmed by description normalization.")
    elif c.normalized_category == req.category:
        mat = Component(1.0, w["material"], f"Declared and normalized category both {req.category!r}"
                        + (f" (material: {c.normalized_material})." if c.normalized_material else "."))
    else:
        mat = Component(0.5, w["material"], f"Declared {c.category!r} but description normalizes to {c.normalized_category!r}.")
        flags.append("Declared category conflicts with the supplier's own description.")

    # 2. Quantity suitability
    cov = float(min(Decimal(1), c.quantity_tonnes / req.quantity_tonnes))
    qty = Component(cov, w["quantity"], f"{c.quantity_tonnes} t available vs {req.quantity_tonnes} t required "
                    f"({cov:.0%} coverage).")
    if cov < 1:
        flags.append(f"Partial supply: covers {cov:.0%} of required tonnage.")

    # 3. Specification completeness & alignment
    missing = [f for f in SPEC_FIELDS if getattr(c, f) in (None, {}, [])]
    completeness = (len(SPEC_FIELDS) - len(missing)) / len(SPEC_FIELDS)
    sat, total, missing_req = _required_spec_status(req, c)
    alignment = (sat / total) if total else completeness
    spec = Component(0.5 * completeness + 0.5 * alignment, w["specification"],
                     f"{len(SPEC_FIELDS) - len(missing)}/{len(SPEC_FIELDS)} specs declared; "
                     + (f"{sat}/{total} mandatory specs confirmed." if total else "no mandatory specs set."))
    for m in missing_req:
        flags.append(f"Mandatory spec '{m}' not declared — not assumed compatible.")

    # 4. Price suitability
    if c.unit_price_inr is None:
        price = Component(0.0, w["price"], "Price not declared.")
        flags.append("Price not declared — landed cost cannot be estimated.")
    elif req.max_price_inr == 0:
        price = Component(1.0 if c.unit_price_inr == 0 else 0.0, w["price"], "Zero-budget requirement.")
    else:
        ratio = float(c.unit_price_inr / req.max_price_inr)
        price = Component(max(0.0, 1.0 - 0.5 * ratio), w["price"],
                          f"₹{c.unit_price_inr}/t is {ratio:.0%} of the ₹{req.max_price_inr}/t ceiling.")

    # 5. Spatial proximity
    prox_score = max(0.0, 1.0 - c.distance_km / float(req.radius_km))
    basis = "road distance" if c.distance_basis == "osrm_road" else "straight-line prefilter distance (road route not yet computed)"
    prox = Component(prox_score, w["proximity"], f"{c.distance_km:.1f} km {basis} (search radius {req.radius_km} km).")
    if c.distance_basis == "osrm_road" and c.distance_km > float(req.radius_km):
        flags.append("Road distance exceeds the search radius although the site lies inside it.")

    comps = {"material": mat, "quantity": qty, "specification": spec, "price": price, "proximity": prox}
    composite = sum(x.score * x.weight for x in comps.values())

    if c.unit_price_inr is None or completeness < 0.25:
        tier = MatchTier.INSUFFICIENT
    elif missing_req or (c.moisture_pct is None and c.purity_pct is None) \
            or (c.normalized_category not in (None, req.category)):
        tier = MatchTier.VERIFY
    else:
        tier = MatchTier.POTENTIAL
    return MatchResult(c.listing_id, composite, tier, comps, flags, missing)


# ---------------------------------------------------------------- feasible deal ranking
RANK_WEIGHTS = {"cost_efficiency": 0.35, "spec_readiness": 0.25, "tonnage_coverage": 0.25, "transport_feasibility": 0.15}


@dataclass
class DealCandidate:
    match: MatchResult
    delivered_cost_inr_per_t: Decimal | None
    coverage: float
    transport_feasibility: float | None


def rank_feasible_deals(items: list[DealCandidate]) -> tuple[list[dict], list[dict]]:
    """Returns (recommended_feasible, not_ranked_with_reasons). Never ranks a deal whose
    landed cost could not be computed from a real road route."""
    feasible, excluded = [], []
    for it in items:
        reason = None
        if it.delivered_cost_inr_per_t is None:
            reason = "No road-routed landed cost (routing unavailable or price undeclared)."
        elif it.match.tier == MatchTier.INSUFFICIENT:
            reason = "Insufficient information to recommend."
        elif not it.transport_feasibility:
            reason = "No feasible transport mode."
        (excluded if reason else feasible).append((it, reason))
    if not feasible:
        return [], [{"listing_id": i.match.listing_id, "reason": r} for i, r in excluded]
    best = min(i.delivered_cost_inr_per_t for i, _ in feasible)  # type: ignore[type-var]
    ranked = []
    for it, _ in feasible:
        parts = {
            "cost_efficiency": float(best / it.delivered_cost_inr_per_t) if it.delivered_cost_inr_per_t else 1.0,  # type: ignore[operator]
            "spec_readiness": it.match.components["specification"].score,
            "tonnage_coverage": it.coverage,
            "transport_feasibility": float(it.transport_feasibility or 0),
        }
        score = sum(parts[k] * RANK_WEIGHTS[k] for k in RANK_WEIGHTS)
        ranked.append({"listing_id": it.match.listing_id, "feasibility_rank_score": round(score, 4),
                       "rank_components": {k: round(v, 4) for k, v in parts.items()}, "rank_weights": RANK_WEIGHTS})
    ranked.sort(key=lambda r: r["feasibility_rank_score"], reverse=True)
    for i, r in enumerate(ranked, 1):
        r["rank"] = i
    return ranked, [{"listing_id": i.match.listing_id, "reason": r} for i, r in excluded]
