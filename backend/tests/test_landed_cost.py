from decimal import Decimal

import pytest

from app.services.landed_cost import compute_landed_cost, lowest_delivered_index


def test_formula_exact():
    c = compute_landed_cost(road_distance_km=Decimal("62.4"), freight_rate_inr_per_tkm=Decimal("3.5"),
                            material_price_inr_per_t=Decimal("420"), required_quantity_t=Decimal("500"))
    assert c.freight_cost_inr_per_t == Decimal("218.40")          # 62.4 × 3.5
    assert c.delivered_cost_inr_per_t == Decimal("638.40")        # 420 + 218.40
    assert c.total_estimated_cost_inr == Decimal("319200.00")     # 638.40 × 500
    assert "Demonstration assumption" in c.freight_rate_label


def test_rounding_half_up_on_paise():
    c = compute_landed_cost(road_distance_km="10.005", freight_rate_inr_per_tkm="1",
                            material_price_inr_per_t="0", required_quantity_t="1")
    assert c.freight_cost_inr_per_t == Decimal("10.01")


def test_zero_rate_means_material_price_only():
    c = compute_landed_cost(road_distance_km=100, freight_rate_inr_per_tkm=0, material_price_inr_per_t=500,
                            required_quantity_t=2)
    assert c.delivered_cost_inr_per_t == Decimal("500.00") and c.total_estimated_cost_inr == Decimal("1000.00")


@pytest.mark.parametrize("kw", [
    {"road_distance_km": None},                 # never estimate without a road route
    {"material_price_inr_per_t": None},
    {"road_distance_km": -1},
    {"freight_rate_inr_per_tkm": -0.5},
    {"required_quantity_t": 0},
])
def test_rejects_invalid(kw):
    base = dict(road_distance_km=10, freight_rate_inr_per_tkm=3, material_price_inr_per_t=100, required_quantity_t=5)
    with pytest.raises(ValueError):
        compute_landed_cost(**(base | kw))


def test_lowest_delivered_skips_unrouted():
    a = compute_landed_cost(road_distance_km=80, freight_rate_inr_per_tkm=3.5, material_price_inr_per_t=380, required_quantity_t=500)
    b = compute_landed_cost(road_distance_km=40, freight_rate_inr_per_tkm=3.5, material_price_inr_per_t=420, required_quantity_t=500)
    assert lowest_delivered_index([None, a, b]) == 2   # 560 vs 660
    assert lowest_delivered_index([None, None]) is None


def test_sensitivity_monotonic_in_rate():
    costs = [compute_landed_cost(road_distance_km=50, freight_rate_inr_per_tkm=r, material_price_inr_per_t=400,
                                 required_quantity_t=500).delivered_cost_inr_per_t for r in (2, 3.5, 5, 8)]
    assert costs == sorted(costs) and costs[0] == Decimal("500.00") and costs[-1] == Decimal("800.00")
