from app.services.transport import predict_transport


def p(**kw):
    base = dict(category="Fly ash", physical_state="powder", moisture_pct=3, tonnage=500, road_km=60.0)
    return predict_transport(**(base | kw))


def test_dry_fly_ash_pneumatic():
    r = p()
    assert r.mode_label == "Bulk Pneumatic Tanker" and r.trips == 18 and r.feasibility == 1.0


def test_wet_fly_ash_not_pneumatic():
    assert p(moisture_pct=15).mode_label == "Open Tipping Truck / Tipper"
    assert p(physical_state="sludge", moisture_pct=22).mode_label == "Open Tipping Truck / Tipper"


def test_unknown_moisture_caveat():
    r = p(moisture_pct=None)
    assert r.mode_label == "Bulk Pneumatic Tanker" and any("moisture" in c.lower() for c in r.caveats)


def test_slag_tipper_and_biomass_covered_volume_limited():
    assert p(category="Steel slag", physical_state="lumpy", moisture_pct=None).mode_label == "Open Tipping Truck / Tipper"
    r = p(category="Bagasse", physical_state="fibrous", moisture_pct=48, tonnage=400)
    assert r.mode_label == "Covered Flatbed / Container Truck" and r.payload_per_trip_t == 8.0 and r.trips == 50


def test_form_inferred_from_category_when_undeclared():
    r = p(category="Foundry sand", physical_state=None, moisture_pct=None)
    assert r.mode_label == "Open Tipping Truck / Tipper" and any("assumed" in c for c in r.caveats)


def test_rail_considered_for_long_heavy_lanes():
    r = p(category="Blast furnace slag", physical_state="granular", tonnage=3000, road_km=450.0)
    assert any(a["mode_key"] == "rail" for a in r.alternatives) or r.mode_key == "rail"


def test_waste_heat_not_transportable():
    r = p(category="Waste heat", physical_state="thermal")
    assert r.mode_key is None and r.feasibility == 0.0


def test_no_road_distance_means_no_lane_economics():
    r = p(road_km=None)
    assert r.lane_economics_index is None and any("pending" in c for c in r.caveats)
