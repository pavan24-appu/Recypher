"""Transport mode predictor (pure, explainable rule model).

Inputs: payload tonnage, road distance (OSRM), material physical form, moisture.
Output: recommended mode + per-mode suitability, trips, a relative lane-economics index,
rationale and caveats. Payloads and cost factors are indicative planning figures, not
carrier commitments.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from app.domain import MaterialCategory as MC


@dataclass(frozen=True)
class Mode:
    key: str
    label: str
    payload_t: float           # indicative payload per trip / rake
    rel_cost_per_tkm: float    # relative to tipper = 1.0
    fixed_index_per_t: float   # handling / transshipment overhead, in "tipper-km" equivalents


MODES = {
    "pneumatic": Mode("pneumatic", "Bulk Pneumatic Tanker", 28.0, 1.10, 0.0),
    "tipper": Mode("tipper", "Open Tipping Truck / Tipper", 25.0, 1.00, 0.0),
    "covered": Mode("covered", "Covered Flatbed / Container Truck", 18.0, 1.15, 8.0),
    "rail": Mode("rail", "Rail / Multimodal", 3000.0, 0.55, 90.0),
}
RAIL_MIN_KM, RAIL_MIN_T = 300.0, 1500.0
FIBROUS_EFFECTIVE_PAYLOAD_T = 8.0   # low bulk density (~0.1–0.15 t/m³): volume-limited

CATEGORY_DEFAULT_FORM = {
    MC.FLY_ASH.value: "powder", MC.BOTTOM_ASH.value: "granular", MC.BLAST_FURNACE_SLAG.value: "granular",
    MC.STEEL_SLAG.value: "lumpy", MC.BAGASSE.value: "fibrous", MC.RICE_HUSK.value: "fibrous",
    MC.FOUNDRY_SAND.value: "granular", MC.SCRAP_METAL.value: "solid_pieces", MC.WASTE_HEAT.value: "thermal",
    MC.OTHER.value: "other",
}


@dataclass
class TransportPrediction:
    mode_key: str | None
    mode_label: str
    feasibility: float
    payload_per_trip_t: float | None
    trips: int | None
    lane_economics_index: float | None
    rationale: list[str] = field(default_factory=list)
    caveats: list[str] = field(default_factory=list)
    alternatives: list[dict] = field(default_factory=list)

    def as_json(self) -> dict:
        return self.__dict__.copy()


def _suitability(form: str, moisture: float | None, inferred: bool) -> tuple[dict[str, float], list[str], list[str]]:
    why: list[str] = []
    cav: list[str] = []
    if inferred:
        cav.append(f"Physical form not declared; assumed '{form}' from material category.")
    if form == "powder":
        if moisture is None:
            why.append("Dry powder assumed; pneumatic discharge needs low moisture.")
            cav.append("Confirm moisture (≲8%) before booking pneumatic tankers.")
            return {"pneumatic": 0.75, "tipper": 0.5, "covered": 0.55}, why, cav
        if moisture <= 8:
            why.append(f"Dry powder ({moisture}% moisture) suits sealed pneumatic tankers (no fugitive dust).")
            return {"pneumatic": 1.0, "tipper": 0.35, "covered": 0.6}, why, cav
        if moisture <= 20:
            why.append(f"Conditioned/moist powder ({moisture}%) will not fluidise; use covered tipper.")
            cav.append("Tarpaulin cover required to limit dust and moisture loss.")
            return {"pneumatic": 0.1, "tipper": 0.85, "covered": 0.6}, why, cav
        form = "sludge"
    if form == "sludge":
        why.append("High-moisture material: leak-tight tipper body required.")
        cav.append("Check for free water/leachate; may need sealed tailgate.")
        return {"pneumatic": 0.0, "tipper": 0.6, "covered": 0.3}, why, cav
    if form in ("granular", "lumpy", "solid_pieces"):
        why.append(f"{form.replace('_', ' ').capitalize()} bulk solid: gravity tipping is the standard, lowest-cost handling.")
        return {"pneumatic": 0.0, "tipper": 1.0, "covered": 0.5}, why, cav
    if form == "fibrous":
        why.append("Low-density fibrous biomass is volume-limited and must be covered (fire, wind loss, moisture).")
        return {"pneumatic": 0.0, "tipper": 0.45, "covered": 1.0}, why, cav
    cav.append("Unclassified physical form; mode is a generic default pending technical review.")
    return {"pneumatic": 0.0, "tipper": 0.6, "covered": 0.6}, why, cav


def predict_transport(*, category: str, physical_state: str | None, moisture_pct, tonnage,
                      road_km: float | None) -> TransportPrediction:
    tonnage = float(tonnage)
    moisture = float(moisture_pct) if moisture_pct is not None else None
    form = physical_state or CATEGORY_DEFAULT_FORM.get(category, "other")
    if form == "thermal" or category == MC.WASTE_HEAT.value:
        return TransportPrediction(None, "Not road-transportable (co-location / heat-exchange pipeline)", 0.0,
                                   None, None, None, ["Waste heat must be used on-site or via a short pipeline."],
                                   ["Requires engineering feasibility study."])

    suit, why, cav = _suitability(form, moisture, physical_state is None)
    if road_km is not None and road_km >= RAIL_MIN_KM and tonnage >= RAIL_MIN_T:
        suit["rail"] = 0.8 if form != "fibrous" else 0.4
        why.append(f"{road_km:.0f} km × {tonnage:.0f} t is in the range where rail rakes can beat road on cost.")
        cav.append("Rail needs siding access at both ends or first/last-mile trucking.")

    options = []
    for key, s in suit.items():
        if s <= 0:
            continue
        m = MODES[key]
        payload = FIBROUS_EFFECTIVE_PAYLOAD_T if (form == "fibrous" and key in ("covered", "tipper")) else m.payload_t
        trips = max(1, math.ceil(tonnage / payload))
        econ = None
        if road_km is not None:
            # relative ₹/t index: per-tonne line-haul (scaled for under-filled volume loads) + handling overhead
            fill_penalty = m.payload_t / payload
            econ = round(m.rel_cost_per_tkm * road_km * fill_penalty + m.fixed_index_per_t, 2)
        options.append({"mode_key": key, "mode_label": m.label, "suitability": s, "payload_per_trip_t": payload,
                        "trips": trips, "lane_economics_index": econ})

    # Primary: suitability; tie-break: cheaper lane economics.
    options.sort(key=lambda o: (-o["suitability"], o["lane_economics_index"] if o["lane_economics_index"] is not None else 0))
    best = options[0]
    feas = best["suitability"]
    if road_km is None:
        cav.append("Road distance pending — lane economics not computed.")
    elif road_km > 600 and best["mode_key"] != "rail":
        feas *= 0.7
        cav.append("Long road haul: verify return-load availability and driver-hour limits.")
    why.append(f"{best['trips']} trip(s) at ~{best['payload_per_trip_t']:.0f} t/trip (indicative).")
    return TransportPrediction(best["mode_key"], best["mode_label"], round(feas, 3), best["payload_per_trip_t"],
                               best["trips"], best["lane_economics_index"], why, cav, options[1:])
