"""Semantic normalization of supplier descriptions.

1. If an LLM API key + model are configured: call an OpenAI-compatible Chat Completions
   endpoint with a strict JSON schema, then validate the output (enum checks + every
   extracted field must be backed by a verbatim evidence substring of the source text).
2. Otherwise, or if the LLM fails/returns invalid output: deterministic keyword rules.

The verbatim source text is always preserved separately (listings.raw_description).
There is no mock/synthetic LLM path: ``method`` truthfully reports "llm" or "rules".
"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field

from app.domain import MaterialCategory as MC, PhysicalState

CATEGORIES = [c.value for c in MC]
FORMS = [p.value for p in PhysicalState]

LLM_JSON_SCHEMA = {
    "name": "byproduct_normalization",
    "strict": True,
    "schema": {
        "type": "object",
        "additionalProperties": False,
        "required": ["material", "category", "source", "physical_form", "evidence"],
        "properties": {
            "material": {"type": ["string", "null"], "maxLength": 120},
            "category": {"type": "string", "enum": CATEGORIES},
            "source": {"type": ["string", "null"], "maxLength": 160},
            "physical_form": {"type": ["string", "null"], "enum": FORMS + [None]},
            "evidence": {
                "type": "object", "additionalProperties": False,
                "required": ["material", "source", "physical_form"],
                "properties": {k: {"type": ["string", "null"], "maxLength": 300}
                               for k in ("material", "source", "physical_form")},
            },
        },
    },
}

SYSTEM_PROMPT = (
    "You extract structured attributes from Indian industrial by-product listings. "
    "Use ONLY information stated in the text. If an attribute is not stated, return null. "
    "Never infer specifications, compliance, or safety. For every non-null attribute, "
    "copy the exact supporting phrase from the text into evidence. Category must be one of the enum values; "
    "use 'Other industrial by-products' if none fits."
)


@dataclass
class NormalizationResult:
    material: str | None
    category: str
    source: str | None
    physical_form: str | None
    method: str                       # "llm" | "rules"
    model: str | None = None
    note: str | None = None
    evidence: dict = field(default_factory=dict)

    def as_json(self) -> dict:
        d = asdict(self)
        return {k: d[k] for k in ("material", "category", "source", "physical_form", "evidence")}


class LLMOutputInvalid(ValueError):
    pass


# ---------------------------------------------------------------- deterministic rules
_RULES: list[tuple[str, str, str | None, list[str]]] = [
    # (category, canonical material, default form, keyword regexes)
    (MC.FLY_ASH.value, "Fly ash", "powder", [r"\bfly[\s-]?ash\b", r"\bpfa\b", r"\bpulveri[sz]ed fuel ash\b", r"\besp ash\b"]),
    (MC.BOTTOM_ASH.value, "Bottom ash", "granular", [r"\bbottom[\s-]?ash\b", r"\bpond ash\b", r"\bclinker ash\b"]),
    (MC.BLAST_FURNACE_SLAG.value, "Granulated blast furnace slag", "granular", [r"\bggbs\b", r"\bgbfs\b", r"\bblast[\s-]?furnace slag\b"]),
    (MC.STEEL_SLAG.value, "Steel slag", "lumpy", [r"\bsteel slag\b", r"\bbof slag\b", r"\bladle slag\b", r"\beaf slag\b", r"\bsms slag\b"]),
    (MC.BAGASSE.value, "Bagasse", "fibrous", [r"\bbagasse\b"]),
    (MC.RICE_HUSK.value, "Rice husk", "fibrous", [r"\brice[\s-]?husk\b", r"\bpaddy husk\b"]),
    (MC.FOUNDRY_SAND.value, "Spent foundry sand", "granular", [r"\bfoundry sand\b", r"\bspent sand\b", r"\bgreen sand\b"]),
    (MC.SCRAP_METAL.value, "Scrap metal", "solid_pieces", [r"\bscrap\b", r"\bturnings\b", r"\bmelting scrap\b", r"\bhms\b"]),
    (MC.WASTE_HEAT.value, "Waste heat", "thermal", [r"\bwaste heat\b", r"\bflue gas heat\b", r"\bexhaust heat\b", r"\bsteam surplus\b"]),
]
_SOURCES = [
    (r"thermal power (plant|station)|\btpp\b|\btps\b|coal[- ]fired", "Thermal power plant"),
    (r"steel (plant|mill)|integrated steel|sponge iron|\bdri\b", "Steel plant"),
    (r"sugar (mill|factory)", "Sugar mill"),
    (r"rice mill|paddy mill", "Rice mill"),
    (r"\bfoundry\b|casting", "Foundry"),
    (r"cement (plant|kiln)", "Cement plant"),
    (r"paper mill|pulp", "Paper mill"),
    (r"co-?gen|captive power|boiler", "Captive power / boiler"),
]
_FORMS = [
    (r"\b(dry|fine) (powder|ash)\b|\bpowder(ed)?\b", "powder"),
    (r"\bslurry\b|\bsludge\b|\bwet\b", "sludge"),
    (r"\bgranul(ar|ated)\b|\bsand\b", "granular"),
    (r"\blump(s|y)?\b|\bboulders?\b", "lumpy"),
    (r"\bbales?\b|\bfibrous\b|\bloose husk\b", "fibrous"),
]


def _first(text: str, pairs) -> tuple[str | None, str | None]:
    for pat, val in pairs:
        m = re.search(pat, text, re.I)
        if m:
            return val, m.group(0)
    return None, None


def rule_based_normalize(raw_text: str, declared_category: str | None = None, note: str | None = None) -> NormalizationResult:
    text = raw_text or ""
    for cat, material, _default_form, pats in _RULES:
        for p in pats:
            m = re.search(p, text, re.I)
            if m:
                source, src_ev = _first(text, _SOURCES)
                form, form_ev = _first(text, _FORMS)
                return NormalizationResult(material, cat, source, form, "rules", None, note,
                                           {"material": m.group(0), "source": src_ev, "physical_form": form_ev})
    source, src_ev = _first(text, _SOURCES)
    form, form_ev = _first(text, _FORMS)
    return NormalizationResult(None, declared_category or MC.OTHER.value, source, form, "rules", None,
                               (note + "; " if note else "") + "no material keyword matched; category taken from declaration",
                               {"material": None, "source": src_ev, "physical_form": form_ev})


# ---------------------------------------------------------------- LLM output validation
def validate_llm_payload(payload: dict, raw_text: str) -> dict:
    """Strict validation; drops any attribute whose evidence is not verbatim in the source."""
    if not isinstance(payload, dict):
        raise LLMOutputInvalid("not an object")
    required = {"material", "category", "source", "physical_form", "evidence"}
    if set(payload) != required:
        raise LLMOutputInvalid(f"keys {sorted(payload)} != {sorted(required)}")
    if payload["category"] not in CATEGORIES:
        raise LLMOutputInvalid("category outside enum")
    if payload["physical_form"] is not None and payload["physical_form"] not in FORMS:
        raise LLMOutputInvalid("physical_form outside enum")
    ev = payload["evidence"]
    if not isinstance(ev, dict) or set(ev) != {"material", "source", "physical_form"}:
        raise LLMOutputInvalid("evidence malformed")
    low = raw_text.lower()
    out = dict(payload)
    for k in ("material", "source", "physical_form"):
        val, e = out[k], ev.get(k)
        if val is not None and not (isinstance(e, str) and e.strip() and e.strip().lower() in low):
            out[k] = None                      # unsupported claim -> drop rather than trust
            out["evidence"] = {**out["evidence"], k: None}
        elif val is not None and not isinstance(val, str):
            raise LLMOutputInvalid(f"{k} not a string")
    return out


async def llm_normalize(raw_text: str, *, api_key: str, base_url: str, model: str, timeout_s: float,
                        transport=None) -> NormalizationResult:
    import httpx  # imported lazily so pure tests don't need it

    body = {
        "model": model, "temperature": 0,
        "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                     {"role": "user", "content": raw_text[:6000]}],
        "response_format": {"type": "json_schema", "json_schema": LLM_JSON_SCHEMA},
    }
    async with httpx.AsyncClient(timeout=timeout_s, transport=transport) as client:
        r = await client.post(f"{base_url.rstrip('/')}/chat/completions", json=body,
                              headers={"Authorization": f"Bearer {api_key}"})
    r.raise_for_status()
    content = r.json()["choices"][0]["message"]["content"]
    data = validate_llm_payload(json.loads(content), raw_text)
    return NormalizationResult(data["material"], data["category"], data["source"], data["physical_form"],
                               "llm", model, None, data["evidence"])


async def normalize(raw_text: str, declared_category: str | None, *, api_key: str | None, base_url: str,
                    model: str | None, timeout_s: float, transport=None) -> NormalizationResult:
    if not api_key or not model:
        return rule_based_normalize(raw_text, declared_category, note="LLM not configured")
    try:
        return await llm_normalize(raw_text, api_key=api_key, base_url=base_url, model=model,
                                   timeout_s=timeout_s, transport=transport)
    except Exception as e:  # network, HTTP, JSON or schema failure -> deterministic fallback, never fabricated
        return rule_based_normalize(raw_text, declared_category, note=f"LLM unavailable/invalid ({type(e).__name__})")
