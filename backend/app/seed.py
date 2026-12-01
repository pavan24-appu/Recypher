"""Sample corpus: 18 clearly labelled, illustrative facilities/listings around
Tumakuru, Bengaluru, Kunigal, Mysuru and Mandya. All names, contacts and specs are
fictional. Every row has is_sample = true and names carry a "[SAMPLE]" prefix.

Normalization for seed rows uses the deterministic rules path (method = "rules"),
so no LLM output is ever fabricated.
"""
from __future__ import annotations

import os
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.domain import ListingStatus, MaterialCategory as MC, PhysicalState as PS, Role
from app.models import Facility, Listing, User
from app.security.passwords import hash_password, password_policy_errors
from app.services.normalization import rule_based_normalize

DEMO_USERS = [
    ("sender.tumakuru@sample.recypher.test", Role.SENDER, "Sample Supplier (Tumakuru/Kunigal)"),
    ("sender.bengaluru@sample.recypher.test", Role.SENDER, "Sample Supplier (Bengaluru)"),
    ("sender.mysuru@sample.recypher.test", Role.SENDER, "Sample Supplier (Mysuru/Mandya)"),
    ("receiver@sample.recypher.test", Role.RECEIVER, "Sample Brick Works (Kunigal)"),
    ("reviewer@sample.recypher.test", Role.TECHNICAL_REVIEWER, "Sample Technical Reviewer"),
]

# owner_idx, area, lat, lon, industry, entity, address, code, phone, category, title, description,
# qty, price, state, moisture, purity, chemistry
S = [
    (0, "Tumakuru", 13.4310, 77.0560, "Captive power", "Shreyas Thermal Power Pvt Ltd",
     "Plot 14, Vasanthanarasapura Industrial Area, Tumakuru", "KSPCB-TMK-0412", "+91 98450 12345",
     MC.FLY_ASH, "Dry ESP fly ash — Class F",
     "Dry fly ash collected from ESP hoppers at Shreyas Thermal Power's coal-fired captive power plant. "
     "Silo storage, pneumatic loading available. Suits bricks and blocks. Call 98450 12345.",
     1200, 420, PS.POWDER, 3.5, None, {"SiO2_pct": 58.2, "Al2O3_pct": 27.1, "Fe2O3_pct": 5.3, "CaO_pct": 2.1, "LOI_pct": 2.4}),
    (1, "Bengaluru", 13.0285, 77.5190, "Textile processing", "Peenya Dyeing & Processing Co",
     "No. 88, 3rd Phase, Peenya Industrial Area, Bengaluru", "KSPCB-BLR-2231", "+91 99001 22334",
     MC.FLY_ASH, "Boiler fly ash, small lots",
     "Fly ash from our coal boiler. Quantity varies month to month. Price on request.",
     350, None, None, None, None, None),
    (1, "Bengaluru", 13.0970, 77.3930, "Paper mill", "Nelamangala Kraft Papers Ltd",
     "Survey 41, Tumkur Road, Nelamangala", "KSPCB-BLR-3310", "+91 80 2772 1100",
     MC.FLY_ASH, "Fly ash from paper-mill co-gen boiler",
     "Fly ash from co-gen boiler at the paper mill. Powder, stored in covered shed.",
     800, 690, PS.POWDER, 6.0, None, {"SiO2_pct": 55.0, "LOI_pct": 4.8}),
    (2, "Mandya", 12.5840, 77.0440, "Sugar & co-gen", "Maddur Sugars & Power Ltd",
     "Maddur–Malavalli Road, Maddur, Mandya", "KSPCB-MDY-0907", "+91 94480 55661",
     MC.FLY_ASH, "Pond ash / fly ash mix (wet)",
     "Wet fly ash mixed with pond ash reclaimed from ash pond. High moisture; suitable for fills and bricks after drying.",
     2000, 280, PS.SLUDGE, 22.0, None, None),
    (0, "Kunigal", 13.0450, 77.0610, "Food processing", "Kunigal Agro Foods",
     "KIADB Industrial Area, Kunigal", "KSPCB-TMK-1150", "+91 97400 77812",
     MC.FLY_ASH, "Fly ash — local pick-up",
     "Dry fly ash from small coal boiler. Can be collected from site in Kunigal.",
     150, 500, PS.POWDER, 4.0, None, None),
    (2, "Mysuru", 12.3510, 76.6110, "Captive power", "Hebbal Metals & Power Pvt Ltd",
     "Hebbal Industrial Area, Mysuru", "KSPCB-MYS-0618", "+91 82124 01234",
     MC.FLY_ASH, "Class F fly ash, consistent quality",
     "ESP fly ash, dry powder, consistent supply from captive thermal power plant.",
     900, 380, PS.POWDER, 2.8, None, {"SiO2_pct": 60.1, "Al2O3_pct": 26.4, "LOI_pct": 1.9}),
    (1, "Bengaluru", 12.8160, 77.6960, "Engineering", "Bommasandra Forgings Ltd",
     "Bommasandra Industrial Area, Bengaluru", "KSPCB-BLR-4410", "+91 80 2783 4400",
     MC.FLY_ASH, "Premium fly ash (classified)",
     "Classified fine fly ash, dry powder, bagged in 1 t jumbo bags.",
     400, 950, PS.POWDER, 1.0, None, None),
    (0, "Tumakuru", 13.3409, 77.1010, "Captive power", "Shreyas Thermal Power Pvt Ltd",
     "Plot 14, Vasanthanarasapura Industrial Area, Tumakuru", "KSPCB-TMK-0412", "+91 98450 12345",
     MC.BOTTOM_ASH, "Bottom ash for blocks and fills",
     "Bottom ash from boiler, granular, water-quenched. Suitable for fly-ash bricks blend, road sub-base.",
     600, 250, PS.GRANULAR, 12.0, None, None),
    (1, "Bengaluru", 12.7840, 77.6380, "Steel", "Jigani Alloy Steels Ltd",
     "Jigani Industrial Area, Anekal Taluk", "KSPCB-BLR-5120", "+91 80 2782 5120",
     MC.BLAST_FURNACE_SLAG, "Granulated blast furnace slag (GGBS feed)",
     "Granulated blast furnace slag from mini blast furnace, suits cement blending.",
     1000, 1900, PS.GRANULAR, 8.0, None, {"CaO_pct": 38.0, "SiO2_pct": 34.5, "Al2O3_pct": 18.0, "MgO_pct": 7.5}),
    (2, "Mysuru", 12.1200, 76.6830, "Steel", "Nanjangud Steel Re-Rollers",
     "KIADB, Nanjangud, Mysuru", "KSPCB-MYS-1290", "+91 82212 29900",
     MC.STEEL_SLAG, "Steel slag aggregate",
     "SMS steel slag, lumps, weathered 6 months. For construction aggregate after crushing.",
     700, 600, PS.LUMPY, None, None, None),
    (2, "Mandya", 12.5240, 76.8960, "Sugar", "Mandya Sahakari Sakkare (Sample)",
     "Sugar factory road, Mandya", "KSPCB-MDY-0101", "+91 82322 20101",
     MC.BAGASSE, "Bagasse — crushing season surplus",
     "Surplus bagasse from sugar mill during crushing season. Baled on request. For biomass boilers and paper pulp.",
     3000, 1200, PS.FIBROUS, 48.0, None, None),
    (2, "Mandya", 12.5500, 76.9300, "Rice milling", "Cauvery Rice Mills",
     "Industrial suburb, Mandya", "KSPCB-MDY-0334", "+91 94481 33440",
     MC.RICE_HUSK, "Rice husk for biomass fuel",
     "Loose rice husk from parboiling rice mill. Biomass energy / boiler fuel.",
     450, 2800, PS.FIBROUS, 10.0, None, None),
    (2, "Mysuru", 12.3480, 76.6280, "Foundry", "Metagalli Castings Pvt Ltd",
     "Metagalli Industrial Area, Mysuru", "KSPCB-MYS-0777", "+91 82124 07770",
     MC.FOUNDRY_SAND, "Spent green foundry sand",
     "Spent foundry sand (green sand) from grey-iron foundry. For bricks, construction fill.",
     500, 150, PS.GRANULAR, 5.0, 85.0, None),
    (1, "Bengaluru", 13.0300, 77.5300, "Fabrication", "Peenya Fab Works",
     "2nd Stage, Peenya, Bengaluru", "KSPCB-BLR-2890", "+91 98860 28900",
     MC.SCRAP_METAL, "MS turnings and HMS scrap",
     "MS turnings and HMS melting scrap from fabrication unit.",
     120, 28000, PS.SOLID_PIECES, None, None, None),
    (0, "Kunigal", 13.0300, 77.0450, "Ceramics", "Kunigal Ceramic Tiles (Sample)",
     "NH-75, Kunigal", "KSPCB-TMK-1702", "+91 97411 17020",
     MC.WASTE_HEAT, "Kiln waste heat (on-site use only)",
     "Waste heat from tunnel kiln exhaust, ~1200 t/month low-pressure steam equivalent. Co-location only.",
     1200, None, PS.THERMAL, None, None, None),
    (0, "Tumakuru", 13.3200, 77.1200, "Paper mill", "Tumakuru Paper Boards",
     "Antharasanahalli Industrial Area, Tumakuru", "KSPCB-TMK-0921", "+91 81622 09210",
     MC.OTHER, "Lime sludge from paper mill",
     "Lime sludge from causticizing plant of paper mill, wet. Potential cement kiln raw meal.",
     400, 100, PS.SLUDGE, 35.0, None, {"CaCO3_pct": 88.0}),
    (1, "Bengaluru", 12.9900, 77.4800, "Construction", "Western Bengaluru C&D Processing",
     "Kannalli, Bengaluru West", "KSPCB-BLR-6600", "+91 90080 66000",
     MC.OTHER, "Processed C&D aggregate",
     "Processed construction & demolition waste aggregate, 10–40 mm. For non-structural construction.",
     2500, 80, PS.GRANULAR, None, None, None),
    (2, "Mandya", 12.5700, 76.8500, "Biomass energy", "Mandya Bio-Energy (Sample)",
     "Hosahalli, Mandya", "KSPCB-MDY-0555", "+91 94800 05550",
     MC.BOTTOM_ASH, "Biomass boiler ash",
     "Bottom ash from bagasse/husk-fired biomass boiler. Granular with unburnt carbon. Potash-rich.",
     300, 150, PS.GRANULAR, None, None, None),
]
assert len(S) == 18


def seed(db: Session) -> dict:
    if os.environ.get("RECYPHER_APP_ENV") == "production":
        raise RuntimeError("Refusing to seed sample data in production.")
    pw = os.environ.get("RECYPHER_SEED_DEMO_PASSWORD")
    if not pw:
        raise RuntimeError("Set RECYPHER_SEED_DEMO_PASSWORD (≥12 chars) to create demo accounts.")
    if password_policy_errors(pw, "demo@sample.recypher.test"):
        raise RuntimeError("RECYPHER_SEED_DEMO_PASSWORD does not meet the password policy.")
    if db.scalar(select(User.id).where(User.email == DEMO_USERS[0][0])):
        return {"status": "already_seeded"}

    users = []
    for email, role, name in DEMO_USERS:
        u = User(email=email, password_hash=hash_password(pw), role=role,  # fresh salt per user
                 display_name=name, org_name="[SAMPLE] " + name)
        db.add(u)
        users.append(u)
    db.flush()

    facility_cache: dict[tuple, Facility] = {}
    for (oi, area, lat, lon, industry, entity, addr, code, phone, cat, title, desc,
         qty, price, state, moist, purity, chem) in S:
        key = (entity, lat, lon)
        fac = facility_cache.get(key)
        if fac is None:
            fac = Facility(owner_id=users[oi].id, legal_entity_name=f"[SAMPLE] {entity}", plant_address=addr,
                           facility_code=code, contact_name="Sample Contact", contact_phone=phone,
                           contact_email=f"plant.{len(facility_cache) + 1}@sample.recypher.test",
                           district=area, state="Karnataka", industry=industry, latitude=lat, longitude=lon,
                           is_sample=True)
            db.add(fac)
            db.flush()
            facility_cache[key] = fac
        norm = rule_based_normalize(desc, cat.value, note="seed data")
        db.add(Listing(
            owner_id=users[oi].id, facility_id=fac.id, title=f"[SAMPLE] {title}", material_category=cat,
            raw_description=desc, quantity_tonnes=Decimal(qty),
            unit_price_inr=Decimal(price) if price is not None else None, physical_state=state,
            moisture_pct=Decimal(str(moist)) if moist is not None else None,
            purity_pct=Decimal(str(purity)) if purity is not None else None,
            chemical_composition=chem, normalized=norm.as_json(), normalization_method=norm.method,
            normalization_note=norm.note, status=ListingStatus.ACTIVE, is_sample=True))
    return {"status": "seeded", "users": [u[0] for u in DEMO_USERS], "listings": len(S),
            "facilities": len(facility_cache)}
