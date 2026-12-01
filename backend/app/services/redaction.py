"""Blind-seller privacy: conditional disclosure of supplier identity (pure).

Sealed fields (never sent to a sealed viewer):
    legal_entity_name, plant_address, facility_code, contact_name/phone/email,
    exact latitude/longitude, document filenames/ids.
Sealed viewers get instead:
    seller_alias (per-viewer HMAC token: stable for that buyer, unlinkable across buyers),
    district + a fixed ~11 km grid-cell centroid, and free text with identifiers scrubbed.

Disclosure rule:
    owner                                  -> full
    receiver with a disclosure grant       -> full   (grant created by like / shortlist / quote request)
    anyone else (incl. technical_reviewer) -> sealed (reviewers assess material, not identity)
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
from dataclasses import dataclass
from typing import Any

from app.services.geo import geodesic_km, grid_cell_centroid

SEALED_FACILITY_FIELDS = ("legal_entity_name", "plant_address", "facility_code",
                          "contact_name", "contact_phone", "contact_email")
GRID_DEG = 0.1
ROUTE_TRIM_KM = 6.0

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")
_PHONE = re.compile(
    r"(?<!\d)(?:\+?91[\s-]?)?[6-9](?:[\s-]?\d){9}(?!\d)"          # Indian mobile, any grouping
    r"|(?<!\d)(?:\+?91[\s-]?)?0?\d{2,4}[\s-]\d{3,4}[\s-]?\d{4}(?!\d)")  # landline with STD code
_GSTIN = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b")
_URL = re.compile(r"https?://\S+|www\.\S+", re.I)


@dataclass(frozen=True)
class Viewer:
    user_id: str
    role: str


def seller_alias(key: bytes, viewer_id: str, facility_id: str) -> str:
    d = hmac.new(key, f"alias|{viewer_id}|{facility_id}".encode(), hashlib.sha256).digest()
    return "SLR-" + base64.b32encode(d[:5]).decode().rstrip("=")


def _identifier_terms(fac: dict) -> list[str]:
    terms: list[str] = []
    for f in ("legal_entity_name", "facility_code", "contact_name", "contact_email", "contact_phone"):
        v = fac.get(f)
        if v and len(v.strip()) >= 3:
            terms.append(v.strip())
    name = re.sub(r"\[[^\]]*\]", "", fac.get("legal_entity_name") or "").strip()
    # Also catch the distinctive leading word(s) of a company name ("Shreya Thermal Pvt Ltd" -> "Shreya Thermal").
    core = re.sub(r"\b(pvt|private|ltd|limited|llp|inc|co|company|industries|and|&)\b\.?", "", name, flags=re.I).strip(" .,")
    if len(core) >= 4:
        terms.append(core)
        words = core.split()
        if len(words) >= 2 and len(" ".join(words[:2])) >= 8:
            terms.append(" ".join(words[:2]))
    addr = fac.get("plant_address") or ""
    terms += [p.strip() for p in re.split(r"[,\n]", addr) if len(p.strip()) >= 6 and not p.strip().isdigit()
              and p.strip().lower() not in {(fac.get("district") or "").lower(), (fac.get("state") or "").lower()}]
    return sorted(set(terms), key=len, reverse=True)


def scrub_text(text: str | None, fac: dict) -> str | None:
    if not text:
        return text
    out = text
    for t in _identifier_terms(fac):
        out = re.sub(re.escape(t), "[redacted]", out, flags=re.I)
    for rx in (_EMAIL, _URL, _GSTIN, _PHONE):
        out = rx.sub("[redacted]", out)
    return out


def is_disclosed(viewer: Viewer, owner_id: str, has_grant: bool) -> bool:
    if viewer.user_id == owner_id:
        return True
    return viewer.role == "receiver" and has_grant


def present_listing(listing: dict, facility: dict, viewer: Viewer, *, has_grant: bool, alias_key: bytes,
                    documents: list[dict] | None = None) -> dict[str, Any]:
    """Serialise a listing for a specific viewer. ``listing``/``facility`` are plain dicts."""
    disclosed = is_disclosed(viewer, str(listing["owner_id"]), has_grant)
    docs = documents or []
    base = {k: listing.get(k) for k in (
        "id", "title", "material_category", "quantity_tonnes", "unit_price_inr", "physical_state",
        "moisture_pct", "purity_pct", "chemical_composition", "available_from", "normalized",
        "normalization_method", "status", "review_status", "is_sample", "created_at", "updated_at")}
    base["id"] = str(base["id"])
    base["district"] = facility.get("district")
    base["state"] = facility.get("state")
    base["industry"] = facility.get("industry")
    base["is_owner"] = viewer.user_id == str(listing["owner_id"])

    if disclosed:
        base.update({
            "disclosure": "disclosed",
            "raw_description": listing.get("raw_description"),
            "seller": {f: facility.get(f) for f in SEALED_FACILITY_FIELDS} | {"facility_id": str(facility["id"])},
            "location": {"lat": facility["latitude"], "lon": facility["longitude"], "precision": "exact"},
            "documents": [{k: d[k] for k in ("id", "filename", "content_type", "size_bytes", "uploaded_at")} for d in docs],
        })
        if base["normalized"]:
            base["normalized"] = listing["normalized"]
        return base

    clat, clon = grid_cell_centroid(facility["latitude"], facility["longitude"], GRID_DEG)
    norm = listing.get("normalized")
    if norm:  # evidence snippets are verbatim supplier text and may name the company
        norm = {**norm, "source": scrub_text(norm.get("source"), facility),
                "evidence": {k: scrub_text(v, facility) for k, v in (norm.get("evidence") or {}).items()}}
    base.update({
        "disclosure": "sealed",
        "title": scrub_text(listing.get("title"), facility),
        "raw_description": scrub_text(listing.get("raw_description"), facility),
        "normalized": norm,
        "seller": {"seller_alias": seller_alias(alias_key, viewer.user_id, str(facility["id"]))},
        "location": {"lat": clat, "lon": clon, "precision": f"grid_cell_{GRID_DEG}deg_centroid"},
        "documents": [],
        "document_count": len(docs),
        "sealed_notice": "Seller identity, address, contacts and exact location are revealed after you "
                         "like/shortlist this deal or send a quote request.",
    })
    return base


def mask_route_for_sealed(route: dict, seller_lat: float, seller_lon: float, rounding_km: int = 5) -> dict:
    """Coarsen a route before disclosure: round distance/duration and drop the geometry tail
    that would otherwise trace the road to the seller's gate."""
    coords = (route.get("geometry") or {}).get("coordinates") or []
    kept = [pt for pt in coords if geodesic_km(pt[1], pt[0], seller_lat, seller_lon) > ROUTE_TRIM_KM]
    dist = route["distance_km"]
    rounded = max(rounding_km, int(round(dist / rounding_km)) * rounding_km)
    return {
        "distance_km": float(rounded),
        "duration_min": float(max(5, int(round(route["duration_min"] / 5)) * 5)),
        "geometry": {"type": "LineString", "coordinates": kept} if len(kept) >= 2 else None,
        "precision": f"rounded_{rounding_km}km_until_disclosed",
        "geometry_truncated_km": ROUTE_TRIM_KM,
        "source": route.get("source", "osrm"),
    }
