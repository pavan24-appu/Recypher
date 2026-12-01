"""Blind-seller redaction before vs after disclosure (pure layer)."""
import json

from app.services.redaction import Viewer, is_disclosed, mask_route_for_sealed, present_listing, scrub_text, seller_alias

KEY = b"k" * 32
FAC = {"id": "fac-1", "legal_entity_name": "[SAMPLE] Shreyas Thermal Power Pvt Ltd",
       "plant_address": "Plot 14, Vasanthanarasapura Industrial Area, Tumakuru", "facility_code": "KSPCB-TMK-0412",
       "contact_name": "R. Kumar", "contact_phone": "+91 98450 12345", "contact_email": "plant@shreyas.example",
       "district": "Tumakuru", "state": "Karnataka", "industry": "Captive power", "latitude": 13.4312, "longitude": 77.0561}
LISTING = {"id": "lst-1", "owner_id": "seller-1", "title": "Shreyas Thermal dry fly ash", "material_category": "Fly ash",
           "raw_description": "Dry fly ash from Shreyas Thermal Power's plant at Vasanthanarasapura Industrial Area. "
                              "Call 98450 12345 or mail plant@shreyas.example. GSTIN 29ABCDE1234F1Z5.",
           "quantity_tonnes": "1200", "unit_price_inr": "420", "physical_state": "powder", "moisture_pct": "3.5",
           "purity_pct": None, "chemical_composition": {"SiO2_pct": 58.2}, "available_from": None,
           "normalized": {"material": "Fly ash", "category": "Fly ash", "source": "Shreyas Thermal Power plant",
                          "physical_form": "powder", "evidence": {"material": "fly ash", "source": "Shreyas Thermal Power's plant",
                                                                  "physical_form": "Dry"}},
           "normalization_method": "rules", "status": "active", "review_status": "Technical review pending",
           "is_sample": True, "created_at": None, "updated_at": None}
DOCS = [{"id": "d1", "filename": "Shreyas_test_report.pdf", "content_type": "application/pdf", "size_bytes": 10, "uploaded_at": None}]
SENSITIVE_STRINGS = ["Shreyas", "Vasanthanarasapura", "KSPCB-TMK-0412", "98450", "plant@shreyas.example",
                     "R. Kumar", "29ABCDE1234F1Z5", "13.4312", "77.0561"]


def view(viewer, grant):
    return present_listing(LISTING, FAC, viewer, has_grant=grant, alias_key=KEY, documents=DOCS)


def test_sealed_payload_contains_no_identifiers_anywhere():
    out = view(Viewer("buyer-1", "receiver"), grant=False)
    blob = json.dumps(out, default=str)
    for s in SENSITIVE_STRINGS:
        assert s not in blob, f"leaked {s!r}"
    assert out["disclosure"] == "sealed"
    assert out["seller"] == {"seller_alias": seller_alias(KEY, "buyer-1", "fac-1")}
    assert out["location"]["precision"].startswith("grid_cell") and out["location"]["lat"] == 13.45
    assert out["documents"] == [] and out["document_count"] == 1
    # material data still visible for matching
    assert out["quantity_tonnes"] == "1200" and out["moisture_pct"] == "3.5" and out["district"] == "Tumakuru"


def test_disclosed_after_like_shows_identity():
    out = view(Viewer("buyer-1", "receiver"), grant=True)
    assert out["disclosure"] == "disclosed"
    assert out["seller"]["legal_entity_name"] == FAC["legal_entity_name"]
    assert out["seller"]["contact_phone"] == FAC["contact_phone"]
    assert out["location"] == {"lat": 13.4312, "lon": 77.0561, "precision": "exact"}
    assert out["documents"][0]["filename"] == "Shreyas_test_report.pdf"


def test_owner_sees_own_listing_reviewer_and_other_roles_stay_sealed():
    assert view(Viewer("seller-1", "sender"), grant=False)["disclosure"] == "disclosed"
    assert view(Viewer("rev-1", "technical_reviewer"), grant=True)["disclosure"] == "sealed"
    assert view(Viewer("seller-2", "sender"), grant=True)["disclosure"] == "sealed"
    assert not is_disclosed(Viewer("x", "receiver"), "seller-1", False)


def test_alias_stable_per_buyer_unlinkable_across_buyers():
    assert seller_alias(KEY, "b1", "f") == seller_alias(KEY, "b1", "f")
    assert seller_alias(KEY, "b1", "f") != seller_alias(KEY, "b2", "f")


def test_scrub_landline_and_url():
    t = scrub_text("Ring 080 2772 1100 or visit www.shreyas.example/ash", FAC)
    assert "2772" not in t and "shreyas" not in t.lower()


def test_route_masking_rounds_and_trims_tail():
    coords = [[77.03, 13.02], [77.04, 13.2], [77.05, 13.40], [77.0561, 13.4312]]
    m = mask_route_for_sealed({"distance_km": 47.3, "duration_min": 61.2, "geometry": {"type": "LineString", "coordinates": coords}},
                              13.4312, 77.0561, 5)
    assert m["distance_km"] == 45.0 and m["duration_min"] == 60.0
    assert [77.0561, 13.4312] not in m["geometry"]["coordinates"]
    assert m["precision"] == "rounded_5km_until_disclosed"
