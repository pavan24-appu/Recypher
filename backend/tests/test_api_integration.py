"""End-to-end API tests against real Postgres + PostGIS (OSRM is faked at the HTTP layer).

    docker compose up -d db
    RECYPHER_TEST_DATABASE_URL=postgresql://recypher:recypher@localhost:5432/recypher_test pytest -q
"""
from __future__ import annotations

import json
import os

import pytest

pytestmark = pytest.mark.skipif(not os.environ.get("RECYPHER_TEST_DATABASE_URL"),
                                reason="set RECYPHER_TEST_DATABASE_URL to a disposable PostGIS database")

PW = os.environ.get("RECYPHER_SEED_DEMO_PASSWORD", "Sample-Demo-Passw0rd!")
RECEIVER, REVIEWER = "receiver@sample.recypher.test", "reviewer@sample.recypher.test"
SENDER_A, SENDER_B = "sender.tumakuru@sample.recypher.test", "sender.bengaluru@sample.recypher.test"
KUNIGAL = {"title": "Fly ash for brick manufacturing — Kunigal", "material_category": "Fly ash",
           "quantity_tonnes": "500", "max_price_inr": "800", "origin_label": "Kunigal, Karnataka",
           "latitude": 13.023, "longitude": 77.029, "radius_km": "100", "end_use": "Brick manufacturing"}


class FakeOSRM:
    """Deterministic stand-in for the OSRM HTTP API (test fixture only)."""
    up = True

    def handler(self, request):
        import httpx
        from app.services.geo import geodesic_km
        if not self.up:
            raise httpx.ConnectError("osrm down")
        pts = [tuple(map(float, p.split(","))) for p in request.url.path.split("/")[-1].split(";")]
        km = [geodesic_km(pts[0][1], pts[0][0], p[1], p[0]) * 1.3 for p in pts]   # fake "road" km
        if "/table/" in request.url.path:
            return httpx.Response(200, json={"code": "Ok", "distances": [[k * 1000 for k in km]],
                                             "durations": [[k * 72 for k in km]]})
        return httpx.Response(200, json={"code": "Ok", "routes": [{"distance": km[1] * 1000, "duration": km[1] * 72,
                              "geometry": {"type": "LineString", "coordinates": [list(pts[0]), list(pts[1])]}}]})


fake_osrm = FakeOSRM()


@pytest.fixture(scope="session")
def app():
    pytest.importorskip("fastapi")
    httpx = pytest.importorskip("httpx")
    from sqlalchemy import text
    from app.db import _session_factory, get_engine, run_migrations
    from app.main import app as fastapi_app
    from app.routers.requirements import get_osrm
    from app.seed import seed
    from app.services.osrm import OSRMClient

    with get_engine().begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    run_migrations()
    with _session_factory()() as db:
        seed(db)
        db.commit()
    fake_osrm.up = True
    fastapi_app.dependency_overrides[get_osrm] = lambda: OSRMClient("http://osrm.test", 1,
                                                                    transport=httpx.MockTransport(fake_osrm.handler))
    yield fastapi_app
    fastapi_app.dependency_overrides.clear()


def login(app, email):
    from fastapi.testclient import TestClient
    c = TestClient(app, headers={"Origin": "http://testserver"})
    r = c.post("/api/auth/login", json={"email": email, "password": PW})
    assert r.status_code == 200, r.text
    c.headers["x-csrf-token"] = c.cookies.get("rc_csrf")
    return c


def audit_count(event: str) -> int:
    from sqlalchemy import text
    from app.db import get_engine
    with get_engine().connect() as c:
        return c.scalar(text("SELECT count(*) FROM audit_log WHERE event_type = :e"), {"e": event})


@pytest.fixture()
def requirement(app):
    c = login(app, RECEIVER)
    r = c.post("/api/requirements", json=KUNIGAL)
    assert r.status_code == 201, r.text
    return c, r.json()["id"]


# ---------------------------------------------------------------- authentication / RBAC
def test_unauthenticated_rejected(app):
    from fastapi.testclient import TestClient
    r = TestClient(app).get("/api/requirements")
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthenticated"


def test_cookies_are_httponly_strict(app):
    from fastapi.testclient import TestClient
    c = TestClient(app, headers={"Origin": "http://testserver"})
    r = c.post("/api/auth/login", json={"email": RECEIVER, "password": PW})
    sc = [h for k, h in r.headers.multi_items() if k == "set-cookie"]
    at = next(h for h in sc if h.startswith("rc_at="))
    rt = next(h for h in sc if h.startswith("rc_rt="))
    assert "HttpOnly" in at and "SameSite=strict" in at and "HttpOnly" in rt and "Path=/api/auth" in rt


def test_rbac_role_denials_are_audited(app, requirement):
    before = audit_count("authz.role_denied")
    rc, rid = requirement
    assert rc.post("/api/listings", json={}).status_code == 403                   # receiver can't list supply
    s = login(app, SENDER_A)
    assert s.get(f"/api/requirements/{rid}/matches").status_code == 403         # sender can't match
    rv = login(app, REVIEWER)
    assert rv.post("/api/quotes", json={"requirement_id": rid, "listing_id": rid, "quantity_tonnes": "1"}).status_code == 403
    assert rc.get("/api/review/queue").status_code == 403
    assert audit_count("authz.role_denied") >= before + 4


def test_row_level_ownership(app, requirement):
    a = login(app, SENDER_A)
    b = login(app, SENDER_B)
    lid = a.get("/api/listings/mine").json()[0]["id"]
    before = audit_count("authz.ownership_denied")
    r = b.patch(f"/api/listings/{lid}", json={"unit_price_inr": "1"})
    assert r.status_code == 404                                                   # no existence oracle
    assert audit_count("authz.ownership_denied") == before + 1
    other = login(app, RECEIVER)
    _, rid = requirement
    assert other.get(f"/api/requirements/{rid}").status_code == 200
    # a different receiver can't read it: register one
    from fastapi.testclient import TestClient
    c = TestClient(app, headers={"Origin": "http://testserver"})
    assert c.post("/api/auth/register", json={"email": "r2@example.test", "password": "Another-Receiver-77",
                                               "role": "receiver", "display_name": "R2"}).status_code == 201
    c.headers["x-csrf-token"] = c.cookies.get("rc_csrf")
    assert c.get(f"/api/requirements/{rid}").status_code == 404


def test_reviewer_cannot_self_register(app):
    from fastapi.testclient import TestClient
    r = TestClient(app, headers={"Origin": "http://testserver"}).post("/api/auth/register", json={
        "email": "evil@example.test", "password": "Some-Long-Passw0rd", "role": "technical_reviewer", "display_name": "x"})
    assert r.status_code == 422


def test_csrf_and_origin_enforced(app):
    c = login(app, RECEIVER)
    c.headers.pop("x-csrf-token")
    assert c.post("/api/requirements", json=KUNIGAL).status_code == 403
    c2 = login(app, RECEIVER)
    c2.headers["Origin"] = "https://evil.example"
    assert c2.post("/api/requirements", json=KUNIGAL).status_code == 403


def test_refresh_rotation_and_reuse_detection(app):
    c = login(app, RECEIVER)
    old = c.cookies.get("rc_rt")
    assert c.post("/api/auth/refresh").status_code == 200
    assert c.cookies.get("rc_rt") != old
    c.headers["x-csrf-token"] = c.cookies.get("rc_csrf")          # rotated with the session
    before = audit_count("auth.refresh_token_reuse_detected")
    ck = next(x for x in c.cookies.jar if x.name == "rc_rt")
    c.cookies.jar.clear(ck.domain, ck.path, ck.name)
    c.cookies.set("rc_rt", old, domain=ck.domain, path=ck.path)  # attacker replays the stolen old token
    assert c.post("/api/auth/refresh").status_code == 401
    assert audit_count("auth.refresh_token_reuse_detected") == before + 1


def test_bruteforce_backoff_then_lockout(app):
    from fastapi.testclient import TestClient
    from sqlalchemy import text
    from app.db import get_engine
    c = TestClient(app, headers={"Origin": "http://testserver"})
    try:
        codes = [c.post("/api/auth/login", json={"email": "nobody@example.test", "password": "wrong"}).status_code
                 for _ in range(5)]
        assert codes[:4] == [401, 401, 401, 401] and codes[4] == 429        # 4th failure starts backoff
        assert audit_count("auth.login_throttled") >= 1
        # the correct password for a *different* account is unaffected (per-account key)
        assert c.post("/api/auth/login", json={"email": RECEIVER, "password": PW}).status_code == 200
    finally:
        with get_engine().begin() as conn:
            conn.execute(text("DELETE FROM auth_throttle"))


# ---------------------------------------------------------------- blind-seller redaction
SECRET_MARKERS = ["[SAMPLE] Shreyas", "KSPCB-", "@sample.recypher.test", "Vasanthanarasapura", "+91"]


def test_matches_sealed_before_like_and_unsealed_after(app, requirement):
    c, rid = requirement
    m = c.get(f"/api/requirements/{rid}/matches").json()
    assert m["candidates"], m
    blob = json.dumps(m)
    for s in SECRET_MARKERS:
        assert s not in blob, f"sealed payload leaked {s}"
    assert all(x["listing"]["disclosure"] == "sealed" for x in m["candidates"])

    target = m["candidates"][0]["listing"]["id"]
    before = audit_count("privacy.seller_identity_unsealed")
    r = c.post(f"/api/deals/{target}/like", json={"requirement_id": rid})
    assert r.status_code == 200 and r.json()["unsealed_now"] is True
    seller = r.json()["listing"]["seller"]
    assert seller["legal_entity_name"].startswith("[SAMPLE]") and seller["contact_phone"]
    assert audit_count("privacy.seller_identity_unsealed") == before + 1

    m2 = c.get(f"/api/requirements/{rid}/matches").json()
    states = {x["listing"]["id"]: x["listing"]["disclosure"] for x in m2["candidates"]}
    assert states[target] == "disclosed"
    assert all(v == "sealed" for k, v in states.items() if k != target)
    # Unlike does not re-seal (cannot un-disclose)
    assert c.delete(f"/api/deals/{target}/like").status_code == 204
    assert c.get(f"/api/listings/{target}").json()["disclosure"] == "disclosed"


def test_map_masks_coordinates_and_search_is_not_identity_oracle(app):
    c = login(app, RECEIVER)
    items = c.get("/api/map/listings", params={"lat": 13.023, "lon": 77.029, "radius_km": 150}).json()["items"]
    sealed = [i for i in items if i["disclosure"] == "sealed"]
    assert sealed and all(i["location"]["precision"].startswith("grid_cell") for i in sealed)
    assert c.get("/api/map/listings", params={"lat": 13.023, "lon": 77.029, "radius_km": 150,
                                              "q": "Shreyas"}).json()["items"] == []


# ---------------------------------------------------------------- landed cost + OSRM fallback
def test_landed_cost_math_in_api(app, requirement):
    c, rid = requirement
    m = c.get(f"/api/requirements/{rid}/matches", params={"freight_rate": "4"}).json()
    priced = [x for x in m["candidates"] if x["landed_cost"]]
    assert priced
    from decimal import Decimal as D
    for x in priced:
        lc = x["landed_cost"]
        assert D(lc["freight_cost_inr_per_t"]) == (D(lc["road_distance_km"]) * D("4")).quantize(D("0.01"))
        assert D(lc["delivered_cost_inr_per_t"]) == D(lc["material_price_inr_per_t"]) + D(lc["freight_cost_inr_per_t"])
        assert D(lc["total_estimated_cost_inr"]) == D(lc["delivered_cost_inr_per_t"]) * D("500")
    lowest = [x for x in m["candidates"] if x["is_lowest_delivered"]]
    assert len(lowest) == 1
    assert D(lowest[0]["landed_cost"]["delivered_cost_inr_per_t"]) == min(D(x["landed_cost"]["delivered_cost_inr_per_t"]) for x in priced)
    assert "Demonstration assumption" in m["freight_rate"]["label"]


def test_osrm_down_surfaces_unavailable_without_fabrication(app, requirement):
    c, rid = requirement
    fake_osrm.up = False
    try:
        m = c.get(f"/api/requirements/{rid}/matches").json()
        assert m["routing"]["status"] == "unavailable" and m["routing"]["message"] == "Routing service unavailable"
        assert all(x["route"] is None and x["landed_cost"] is None for x in m["candidates"])
        assert m["recommended_feasible_deals"] == []
        lid = m["candidates"][0]["listing"]["id"]
        r = c.get(f"/api/requirements/{rid}/deals/{lid}/route")
        assert r.status_code == 503
        assert r.json()["error"] == {**r.json()["error"], "code": "routing_unavailable", "message": "Routing service unavailable"}
    finally:
        fake_osrm.up = True


# ---------------------------------------------------------------- quotes
def test_quote_persists_across_reload_and_status_rules(app, requirement):
    c, rid = requirement
    m = c.get(f"/api/requirements/{rid}/matches").json()
    lid = next(x["listing"]["id"] for x in m["candidates"] if x["landed_cost"])
    r = c.post("/api/quotes", json={"requirement_id": rid, "listing_id": lid, "quantity_tonnes": "100",
                                    "message": "Need monthly supply", "freight_rate_inr_per_tkm": "3.5"})
    assert r.status_code == 201, r.text
    qid = r.json()["id"]
    assert r.json()["listing"]["disclosure"] == "disclosed"            # connection request unseals
    assert c.post("/api/quotes", json={"requirement_id": rid, "listing_id": lid, "quantity_tonnes": "1"}).status_code == 409

    fresh = login(app, RECEIVER)                                         # "reload": brand-new session
    q = next(x for x in fresh.get("/api/quotes").json() if x["id"] == qid)
    assert q["status"] == "Pending" and q["cost_snapshot"]["route"]["source"] == "osrm"

    assert fresh.patch(f"/api/quotes/{qid}/status", json={"status": "Accepted"}).status_code == 403
    owner_email = {SENDER_A, SENDER_B, "sender.mysuru@sample.recypher.test"}
    for e in owner_email:
        s = login(app, e)
        if any(x["id"] == qid for x in s.get("/api/quotes").json()):
            assert s.patch(f"/api/quotes/{qid}/status", json={"status": "Accepted"}).json()["status"] == "Accepted"
            assert s.patch(f"/api/quotes/{qid}/status", json={"status": "Rejected"}).status_code == 409
            break
    assert fresh.patch(f"/api/quotes/{qid}/status", json={"status": "Completed"}).json()["status"] == "Completed"


# ---------------------------------------------------------------- review + audit
def test_review_status_change_audited_and_identity_sealed(app):
    rv = login(app, REVIEWER)
    item = rv.get("/api/review/queue").json()["items"][0]
    wb = rv.get(f"/api/review/listings/{item['id']}").json()
    assert wb["listing"]["disclosure"] == "sealed" and "not a certification" in wb["disclaimer"]
    before = audit_count("review.status_changed")
    r = rv.post(f"/api/review/listings/{item['id']}/status", json={"status": "Laboratory verification recommended"})
    assert r.status_code == 200
    assert audit_count("review.status_changed") == before + 1
    assert rv.post(f"/api/review/listings/{item['id']}/status", json={"status": "Certified safe"}).status_code == 422


def test_audit_log_is_append_only_and_chain_verifies(app):
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError
    from app.db import get_engine
    with pytest.raises(DBAPIError):
        with get_engine().begin() as c:
            c.execute(text("UPDATE audit_log SET event_type = 'x'"))
    with pytest.raises(DBAPIError):
        with get_engine().begin() as c:
            c.execute(text("DELETE FROM audit_log"))
    with get_engine().connect() as c:
        assert c.scalar(text("SELECT audit_log_verify()")) is None
