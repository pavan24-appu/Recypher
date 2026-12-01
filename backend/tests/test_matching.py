from decimal import Decimal as D

import pytest

from app.domain import MatchTier
from app.services.matching import (DEFAULT_WEIGHTS, CandidateInput, DealCandidate, RequirementInput,
                                   hard_filter, rank_feasible_deals, score_candidate, validate_weights)

REQ = RequirementInput("Fly ash", D(500), D(800), D(100))


def cand(**kw) -> CandidateInput:
    base = dict(listing_id="L1", category="Fly ash", quantity_tonnes=D(1200), unit_price_inr=D(420),
                physical_state="powder", moisture_pct=D("3.5"), purity_pct=D(90), chemical_composition={"SiO2_pct": 58},
                distance_km=40.0, distance_basis="osrm_road", normalized_category="Fly ash", normalized_material="Fly ash")
    return CandidateInput(**(base | kw))


def test_default_weights_match_spec():
    assert DEFAULT_WEIGHTS == {"material": .35, "quantity": .25, "specification": .20, "price": .10, "proximity": .10}


@pytest.mark.parametrize("w", [{"material": 1}, {**DEFAULT_WEIGHTS, "price": .5}, {**DEFAULT_WEIGHTS, "price": -.1, "material": .45}])
def test_weights_validated(w):
    with pytest.raises(ValueError):
        validate_weights(w)


def test_hard_filters_declared_violations():
    assert hard_filter(REQ, cand())[0]
    assert not hard_filter(REQ, cand(category="Bottom ash"))[0]
    assert not hard_filter(REQ, cand(unit_price_inr=D(950)))[0]
    assert not hard_filter(REQ, cand(quantity_tonnes=D(50)))[0]            # < 20% min lot
    assert not hard_filter(REQ, cand(distance_km=120.0, prefilter_km=120.0))[0]
    strict = RequirementInput("Fly ash", D(500), D(800), D(100), required_specs={"max_moisture_pct": 10})
    assert not hard_filter(strict, cand(moisture_pct=D(22)))[0]


def test_unknown_values_are_not_violations_but_not_compatible():
    strict = RequirementInput("Fly ash", D(500), D(800), D(100), required_specs={"max_moisture_pct": 10})
    c = cand(moisture_pct=None)
    assert hard_filter(strict, c)[0]                     # unknown is not excluded...
    r = score_candidate(strict, c)
    assert r.tier == MatchTier.VERIFY                    # ...but flagged for verification
    assert any("not assumed compatible" in f for f in r.flags)
    assert r.components["specification"].score < score_candidate(strict, cand(moisture_pct=D(5))).components["specification"].score


def test_full_spec_scores_potential_match_and_composite_is_weighted_sum():
    r = score_candidate(REQ, cand())
    assert r.tier == MatchTier.POTENTIAL
    assert r.composite == pytest.approx(sum(c.score * c.weight for c in r.components.values()))
    assert 0 < r.composite <= 1
    assert "Preliminary recommendation" in r.disclaimer


def test_missing_price_is_insufficient_information():
    r = score_candidate(REQ, cand(unit_price_inr=None, physical_state=None, moisture_pct=None, purity_pct=None,
                                  chemical_composition=None))
    assert r.tier == MatchTier.INSUFFICIENT
    assert r.components["price"].score == 0
    assert set(r.missing_fields) == {"physical_state", "moisture_pct", "purity_pct", "chemical_composition"}


def test_category_conflict_with_normalized_description():
    r = score_candidate(REQ, cand(normalized_category="Bottom ash"))
    assert r.components["material"].score == 0.5 and r.tier == MatchTier.VERIFY


def test_quantity_partial_coverage():
    r = score_candidate(REQ, cand(quantity_tonnes=D(150)))
    assert r.components["quantity"].score == pytest.approx(0.3)


def test_ranking_excludes_unrouted_and_prefers_cheap_ready_full_coverage():
    good = score_candidate(REQ, cand(listing_id="A"))
    weak = score_candidate(REQ, cand(listing_id="B", quantity_tonnes=D(150), chemical_composition=None, purity_pct=None))
    unrouted = score_candidate(REQ, cand(listing_id="C"))
    ranked, excluded = rank_feasible_deals([
        DealCandidate(good, D("560"), 1.0, 1.0),
        DealCandidate(weak, D("540"), 0.3, 1.0),
        DealCandidate(unrouted, None, 1.0, 1.0),
    ])
    assert [r["listing_id"] for r in ranked] == ["A", "B"]
    assert ranked[0]["rank"] == 1
    assert excluded == [{"listing_id": "C", "reason": "No road-routed landed cost (routing unavailable or price undeclared)."}]
