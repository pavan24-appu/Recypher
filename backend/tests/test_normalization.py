import asyncio

import pytest

from app.services.normalization import LLMOutputInvalid, normalize, rule_based_normalize, validate_llm_payload

TEXT = "Dry fly ash from ESP hoppers at our coal-fired thermal power plant, silo stored."


def test_rules_extract_without_llm():
    r = rule_based_normalize(TEXT, "Fly ash")
    assert (r.category, r.material, r.source, r.method) == ("Fly ash", "Fly ash", "Thermal power plant", "rules")
    assert r.evidence["material"].lower() == "fly ash"


def test_no_key_uses_rules_and_says_so():
    r = asyncio.run(normalize(TEXT, "Fly ash", api_key=None, base_url="x", model=None, timeout_s=1))
    assert r.method == "rules" and "not configured" in r.note


def test_unmatched_text_keeps_declared_category_without_inventing_material():
    r = rule_based_normalize("Assorted residue, contact us", "Other industrial by-products")
    assert r.material is None and r.category == "Other industrial by-products"


def test_validator_drops_unsupported_claims():
    out = validate_llm_payload({"material": "Fly ash", "category": "Fly ash", "source": "NTPC Kudgi",
                                "physical_form": "powder",
                                "evidence": {"material": "fly ash", "source": "NTPC Kudgi", "physical_form": "Dry"}}, TEXT)
    assert out["material"] == "Fly ash"
    assert out["source"] is None                     # hallucinated source: evidence not in text
    assert out["physical_form"] == "powder"


@pytest.mark.parametrize("bad", [
    {"material": "x"},
    {"material": "x", "category": "Plutonium", "source": None, "physical_form": None, "evidence": {"material": "x", "source": None, "physical_form": None}},
    {"material": None, "category": "Fly ash", "source": None, "physical_form": "gas", "evidence": {"material": None, "source": None, "physical_form": None}},
])
def test_validator_rejects_schema_violations(bad):
    with pytest.raises(LLMOutputInvalid):
        validate_llm_payload(bad, TEXT)


def test_llm_failure_falls_back_to_rules():
    httpx = pytest.importorskip("httpx")
    transport = httpx.MockTransport(lambda req: httpx.Response(500, json={"error": "boom"}))
    r = asyncio.run(normalize(TEXT, "Fly ash", api_key="k", base_url="https://llm.test/v1", model="m",
                              timeout_s=1, transport=transport))
    assert r.method == "rules" and "LLM unavailable" in r.note
