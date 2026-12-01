# Recypher — industrial by-product exchange

> Find the right industrial resource. Discover nearby opportunities. Compare the true estimated sourcing cost.

Monorepo:

```
backend/    FastAPI · SQLAlchemy 2 · psycopg3 · PostgreSQL 16 + PostGIS 3 · OSRM client
frontend/   Next.js 15 (App Router) · TypeScript · shadcn/ui · MapLibre GL · Recharts
docker-compose.yml   db (PostGIS) · osrm (profile "routing") · api · web
```

## Quick start

```bash
cp .env.example .env          # fill POSTGRES_PASSWORD, RECYPHER_JWT_SIGNING_KEY, RECYPHER_TOKEN_PEPPER, RECYPHER_SEED_DEMO_PASSWORD
# one-time OSRM graph prep: see comments in docker-compose.yml
docker compose --profile routing up -d --build
docker compose exec api python -m app.cli seed            # 18 [SAMPLE] listings + demo users
open http://localhost:3000
```

Demo users are `receiver@ / sender.tumakuru@ / sender.bengaluru@ / sender.mysuru@ / reviewer@sample.recypher.test`. They all use `RECYPHER_SEED_DEMO_PASSWORD` and each gets its own Argon2id salt. Seeding is refused when `RECYPHER_APP_ENV=production`. To add real reviewers, run `python -m app.cli create-reviewer --email … --name …`; reviewers cannot self-register.

If you run without OSRM, everything works except road metrics. Matching shows **Routing service unavailable**, ranks no deals and shows no distance or landed cost for any deal.

## Tests

```bash
cd backend && pip install -r requirements-dev.txt
pytest                                           # pure tests: matching, landed cost, transport, redaction, CSRF, JWT, throttle, normalization, OSRM client
RECYPHER_TEST_DATABASE_URL=postgresql://recypher:<pw>@localhost:5432/recypher_test pytest   # + API tests (DB is WIPED)
cd ../frontend && npm i && npx playwright install && E2E_PASSWORD=<seed pw> npm run test:e2e
```

| Required coverage | Where |
|---|---|
| RBAC enforcement + audited denials, row-level ownership (404 + audit), CSRF/Origin, refresh-token reuse, brute-force backoff | `tests/test_api_integration.py`, `tests/test_security_pure.py` |
| Blind-seller redaction before vs after like (payload scan for identifiers, map masking, search oracle) | `tests/test_redaction.py`, `tests/test_api_integration.py` |
| Landed-cost math (exact Decimal, rate sensitivity, API consistency, lowest highlighted) | `tests/test_landed_cost.py`, `test_landed_cost_math_in_api` |
| OSRM fallback (timeout, refused, 5xx, NoRoute, bad JSON, not configured → no fabricated metrics, 503 `routing_unavailable`) | `tests/test_osrm.py`, `test_osrm_down_surfaces_unavailable_without_fabrication` |
| Full receiver journey with reload persistence | `frontend/e2e/journey.spec.ts` |

---

## Security design

**Credentials.** Passwords are hashed with Argon2id (m=64 MiB, t=3, p=4, 16-byte random salt per hash, stored in PHC format) and transparently rehashed on login when parameters change. Unknown emails still verify against a dummy hash, so response timing doesn't reveal which accounts exist. The password policy requires ≥12 characters, rejects common passwords and passwords containing the email name, and requires a mix of character classes.

**Sessions.**
- *Access token.* An HS256 JWT valid for 10 minutes, with `iss`, `aud`, `typ`, `sid` and `jti` claims; `alg=none` and wrong-audience tokens are rejected.
- *Refresh token.* A 256-bit opaque value stored only as `HMAC-SHA256(pepper, token)`. It rotates on every use within a session family.
- *Reuse detection.* Replaying a rotated token revokes the whole family and writes `auth.refresh_token_reuse_detected`.
- *Single-flight refresh.* The frontend sends concurrent refreshes as a single request, so legitimate tabs don't trip reuse detection.

**Cookies.** All auth cookies are `HttpOnly; Secure; SameSite=Strict`, using `__Host-`/`__Secure-` prefixes when `COOKIE_SECURE=true`. The refresh cookie is path-scoped to `/api/auth`. The browser only talks to the Next.js origin, which proxies `/api/*`, so cookies stay first-party.

**CSRF.** Three layers:
1. `SameSite=Strict` cookies.
2. An Origin/Referer allow-list on every unsafe method.
3. A signed double-submit token, `nonce.HMAC(pepper, sid|nonce)`, bound to the session id and required on every authenticated mutation, including refresh.

**Brute force.** Two throttle keys are checked on every login:
- *Per account* (`sha256(email)`): backoff doubles after 3 failures, capped at 15 min; a hard lock for 30 min after 10 failures emits `auth.account_locked`.
- *Per IP*: looser limits for shared NAT (backoff after 20 failures, lock after 100).

Responses are `429` with `Retry-After`.

**RBAC and row-level checks.** `require_roles(...)` guards every route, and denials are audited (`authz.role_denied`). Each mutation also checks that the caller owns the row (listing, facility, requirement, quote). Violations return **404**, not 403, so other tenants' rows aren't revealed, and are audited as `authz.ownership_denied`. Quote status changes follow a role-scoped state machine:
- *Pending → Accepted or Rejected:* sender only.
- *Accepted → Completed:* either party.

**Secrets.** Every secret comes from environment variables only. Server-side they are wrapped in `SecretStr`, and the database engine runs with `hide_parameters=True`. Nothing secret uses a `NEXT_PUBLIC_*` variable: the backend URL is server-only and used only in Next.js rewrites. Docker images contain no secrets. Production refuses insecure cookies and hides the OpenAPI docs.

**Audit trail.** The `audit_log` table is append-only, enforced inside Postgres:
- `BEFORE UPDATE/DELETE/TRUNCATE` triggers raise an error.
- The runtime role (`migrations/002_least_privilege.sql`) has no update or delete rights on the table.
- Each row is SHA-256 hash-chained to the previous one, with ordering serialised by an advisory lock.
- `python -m app.cli verify-audit` recomputes the chain.
- Events are written on their own transaction, so a 401 still leaves a record.

Logged events cover: auth failures, throttles and lockouts, token tampering, CSRF rejections, role and ownership denials, seller unsealing, document access, review status changes, and quote creation and status changes.

## Blind-seller privacy

| Field | Sealed viewer | After like / shortlist / quote request |
|---|---|---|
| Legal entity name, plant address, facility/consent ID, contact name/phone/email | **removed** | shown |
| Coordinates | fixed 0.1° grid-cell centroid (≈11 km, deterministic so it can't be averaged out) | exact |
| Seller handle | `SLR-XXXXXXXX` = HMAC(pepper, viewer‖facility), stable per buyer, unlinkable across buyers | real name |
| Title / description / LLM evidence | identifier-scrubbed (entity name & core words, address parts, phones, emails, URLs, GSTIN) | verbatim |
| Documents | count only (filenames can identify) | list + download (audited) |
| Road distance / duration | rounded to 5 km / 5 min; last ~6 km of route geometry removed | exact |
| Landed cost | computed on the rounded distance (so cost can't be inverted to an exact distance) | exact |

Additional rules:
- **Grants are permanent.** `disclosure_grants` is the source of truth for unsealing, and un-liking does not re-seal because disclosed information can't be taken back. Each first-time grant writes `privacy.seller_identity_unsealed`.
- **Reviewers see materials, not identities.** Technical reviewers always get the sealed view.
- **Map search only covers structured fields.** Keyword search matches category, normalized material and district. It never searches free text, which would otherwise work as a name oracle (search "Acme" and see whether a result appears).

## Matching engine

1. **Normalization.**
   - *With an LLM configured:* the LLM receives a strict JSON schema with a category enum, and every non-null field must quote a verbatim evidence substring from the source text. Fields whose evidence isn't found in the text are dropped.
   - *Without an LLM, or when it fails:* deterministic keyword rules run instead, and `normalization_method` truthfully records which path produced the result. No mock LLM output exists.
   - *Always:* the original description text is kept as written.
2. **Hard predicates.** Candidates must match on category, fall inside the radius (PostGIS `ST_DWithin` on `geography(Point,4326)`), meet the minimum lot (default 20% of the requirement) and stay under the budget ceiling. Mandatory specs exclude a candidate only when a *declared* value violates them. Unknown values are kept but flagged, never assumed compatible.
3. **Weighted score.** Material 35%, quantity 25%, specification 20%, price 10%, proximity 10%. Weights can be overridden with `RECYPHER_MATCH_WEIGHTS` or per request, and must sum to 1. Each component carries an explanation.
4. **Tiers.** `Potential Match`, `Requires Technical Verification` or `Insufficient Information`, with a disclaimer that this is a preliminary recommendation.
5. **Transport predictor.** A rule model over physical form, moisture, tonnage and road km chooses between pneumatic tanker, tipper, covered flatbed/container and rail/multimodal. Rail is only considered at ≥300 km and ≥1,500 t. Output includes trips, a relative lane-economics index, rationale and caveats.
6. **Feasible deal ranking.** Scored as 35% cost efficiency + 25% spec readiness + 25% tonnage coverage + 15% transport feasibility. **Only deals with a real OSRM road route and a declared price are ranked.**

## Landed cost

```
Freight Cost/Tonne        = Road Distance (OSRM km) × Freight Rate (₹/t-km)
Delivered Cost/Tonne      = Material Price + Freight Cost/Tonne
Total Estimated Cost      = Delivered Cost/Tonne × Required Quantity
```

Backend arithmetic uses exact `Decimal`. The client mirrors it in integer paise to drive the live freight-rate slider. The rate is labelled as a **demonstration assumption** everywhere it appears, and each quote request snapshots the route and the rate assumption used.

## Technical review

Reviewers see the raw description side by side with the normalized attributes (including method and evidence), the declared specs, missing fields, uploaded files (with sha256 hashes), annotations and status history. The only statuses are `Information complete`, `More information required`, `Laboratory verification recommended` and `Technical review pending`. No API endpoint, field or status certifies safety, chemical compatibility or regulatory compliance. When a sender edits material facts, the listing reverts to *Technical review pending*.

## Production notes / known limits

- **Map tiles.** Do not use `tile.openstreetmap.org` for production traffic, per its usage policy. Point `NEXT_PUBLIC_TILE_URL` at your own tile server or a provider.
- **CSP.** The policy currently allows `'unsafe-inline'` scripts for Next.js hydration. Move to nonce-based CSP for stricter deployments.
- **Uploads.** Files are stored on a local volume with magic-byte checks. Add malware scanning and object storage (S3 + KMS) for production.
- **Seller privacy.** Residual triangulation risk remains: a buyer could create requirements from several origins to narrow down a sealed seller's location. Rate-limit requirement creation if that matters for your market.
- **Sample data.** All seeded companies, contacts and specifications are fictional and carry `[SAMPLE]` / `is_sample=true`.
