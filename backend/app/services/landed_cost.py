"""Landed-cost arithmetic (pure, Decimal-exact).

    Freight Cost/Tonne         = Road Distance (km) × Freight Rate (₹/tonne-km)
    Delivered (Landed) Cost/t  = Material Price (₹/t) + Freight Cost/Tonne
    Total Estimated Cost       = Delivered Cost/Tonne × Required Quantity (t)

Road distance must come from the routing service. There is deliberately no code path
that accepts a straight-line distance here.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from app.domain import FREIGHT_RATE_DISCLAIMER

CENT = Decimal("0.01")
DistanceBasis = Literal["osrm_road", "osrm_road_rounded_until_disclosed"]


def _d(x) -> Decimal:
    return x if isinstance(x, Decimal) else Decimal(str(x))


@dataclass(frozen=True)
class LandedCost:
    road_distance_km: Decimal
    distance_basis: DistanceBasis
    freight_rate_inr_per_tkm: Decimal
    material_price_inr_per_t: Decimal
    freight_cost_inr_per_t: Decimal
    delivered_cost_inr_per_t: Decimal
    required_quantity_t: Decimal
    total_estimated_cost_inr: Decimal
    freight_rate_label: str = FREIGHT_RATE_DISCLAIMER

    def as_json(self) -> dict:
        return {k: (str(v) if isinstance(v, Decimal) else v) for k, v in asdict(self).items()}


def compute_landed_cost(*, road_distance_km, freight_rate_inr_per_tkm, material_price_inr_per_t,
                        required_quantity_t, distance_basis: DistanceBasis = "osrm_road") -> LandedCost:
    if road_distance_km is None:
        raise ValueError("road distance is required (from the routing service); none available")
    if material_price_inr_per_t is None:
        raise ValueError("material price not declared; landed cost cannot be estimated")
    dist, rate, price, qty = map(_d, (road_distance_km, freight_rate_inr_per_tkm,
                                      material_price_inr_per_t, required_quantity_t))
    if dist < 0 or rate < 0 or price < 0:
        raise ValueError("distance, freight rate and price must be non-negative")
    if qty <= 0:
        raise ValueError("required quantity must be positive")
    freight = (dist * rate).quantize(CENT, ROUND_HALF_UP)
    delivered = (price + freight).quantize(CENT, ROUND_HALF_UP)
    total = (delivered * qty).quantize(CENT, ROUND_HALF_UP)
    return LandedCost(dist, distance_basis, rate, price, freight, delivered, qty, total)


def lowest_delivered_index(costs: list[LandedCost | None]) -> int | None:
    best: int | None = None
    for i, c in enumerate(costs):
        if c is not None and (best is None or c.delivered_cost_inr_per_t < costs[best].delivered_cost_inr_per_t):  # type: ignore[union-attr]
            best = i
    return best
