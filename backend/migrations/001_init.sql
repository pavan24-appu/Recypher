-- Recypher schema v1 — PostgreSQL 15+ with PostGIS 3.x
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- ---------------------------------------------------------------- enums
CREATE TYPE user_role AS ENUM ('sender', 'receiver', 'technical_reviewer');
CREATE TYPE material_category AS ENUM (
  'Fly ash', 'Bottom ash', 'Blast furnace slag', 'Steel slag', 'Bagasse', 'Rice husk',
  'Foundry sand', 'Scrap metal', 'Waste heat', 'Other industrial by-products');
CREATE TYPE physical_state AS ENUM ('powder','granular','lumpy','sludge','fibrous','solid_pieces','thermal','other');
CREATE TYPE listing_status AS ENUM ('active', 'paused', 'closed');
CREATE TYPE review_status AS ENUM (
  'Technical review pending', 'Information complete', 'More information required',
  'Laboratory verification recommended');
CREATE TYPE quote_status AS ENUM ('Pending', 'Accepted', 'Rejected', 'Completed');

-- ---------------------------------------------------------------- identity
CREATE TABLE users (
  id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  email          text NOT NULL CHECK (email = lower(email) AND position('@' in email) > 1),
  password_hash  text NOT NULL,                         -- Argon2id PHC string (includes per-user salt)
  role           user_role NOT NULL,
  display_name   text NOT NULL,
  org_name       text,
  is_active      boolean NOT NULL DEFAULT true,
  created_at     timestamptz NOT NULL DEFAULT now(),
  last_login_at  timestamptz
);
CREATE UNIQUE INDEX users_email_uq ON users (email);

CREATE TABLE refresh_tokens (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id      uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  family_id    uuid NOT NULL,                           -- = session id ("sid" claim)
  token_hash   bytea NOT NULL UNIQUE,                   -- HMAC-SHA256(pepper, token)
  issued_at    timestamptz NOT NULL DEFAULT now(),
  expires_at   timestamptz NOT NULL,
  used_at      timestamptz,
  revoked_at   timestamptz,
  ip           inet,
  user_agent   text
);
CREATE INDEX refresh_tokens_family_idx ON refresh_tokens (family_id);

CREATE TABLE auth_throttle (
  key              text PRIMARY KEY,                    -- 'ip:<addr>' | 'acct:<sha256(email)>'
  failures         integer NOT NULL DEFAULT 0,
  window_start     timestamptz,
  next_allowed_at  timestamptz,
  locked_until     timestamptz,
  updated_at       timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------- supply side
CREATE TABLE facilities (
  id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id           uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
  legal_entity_name  text NOT NULL,                     -- SENSITIVE (sealed until disclosure)
  plant_address      text,                              -- SENSITIVE
  facility_code      text,                              -- SENSITIVE direct identifier (e.g. CPCB/KSPCB consent no.)
  contact_name       text,                              -- SENSITIVE
  contact_phone      text,                              -- SENSITIVE
  contact_email      text,                              -- SENSITIVE
  district           text NOT NULL,                     -- coarse, always public
  state              text NOT NULL DEFAULT 'Karnataka',
  industry           text,
  latitude           double precision NOT NULL CHECK (latitude BETWEEN -90 AND 90),
  longitude          double precision NOT NULL CHECK (longitude BETWEEN -180 AND 180),
  location           geography(Point, 4326) GENERATED ALWAYS AS
                       (ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)::geography) STORED,
  is_sample          boolean NOT NULL DEFAULT false,
  created_at         timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX facilities_location_gix ON facilities USING GIST (location);
CREATE INDEX facilities_owner_idx ON facilities (owner_id);

CREATE TABLE listings (
  id                     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  owner_id               uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
  facility_id            uuid NOT NULL REFERENCES facilities(id) ON DELETE RESTRICT,
  title                  text NOT NULL,
  material_category      material_category NOT NULL,
  raw_description        text NOT NULL,                 -- verbatim supplier text, never rewritten
  quantity_tonnes        numeric(12,2) NOT NULL CHECK (quantity_tonnes > 0),
  unit_price_inr         numeric(12,2) CHECK (unit_price_inr >= 0),     -- NULL = not declared
  physical_state         physical_state,                -- NULL = not declared
  moisture_pct           numeric(5,2) CHECK (moisture_pct BETWEEN 0 AND 100),
  purity_pct             numeric(5,2) CHECK (purity_pct BETWEEN 0 AND 100),
  chemical_composition   jsonb,                         -- e.g. {"SiO2_pct": 58.1, "LOI_pct": 2.4}; NULL = not declared
  available_from         date,
  normalized             jsonb,                         -- {material, category, source, physical_form, evidence}
  normalization_method   text CHECK (normalization_method IN ('llm', 'rules')),
  normalization_model    text,
  normalization_note     text,
  status                 listing_status NOT NULL DEFAULT 'active',
  review_status          review_status NOT NULL DEFAULT 'Technical review pending',
  is_sample              boolean NOT NULL DEFAULT false,
  created_at             timestamptz NOT NULL DEFAULT now(),
  updated_at             timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX listings_owner_idx ON listings (owner_id);
CREATE INDEX listings_cat_status_idx ON listings (material_category, status);

CREATE TABLE listing_documents (
  id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  listing_id    uuid NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
  filename      text NOT NULL,
  content_type  text NOT NULL,
  size_bytes    integer NOT NULL,
  sha256        text NOT NULL,
  storage_key   text NOT NULL UNIQUE,
  uploaded_by   uuid NOT NULL REFERENCES users(id),
  uploaded_at   timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------- demand side
CREATE TABLE requirements (
  id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  receiver_id        uuid NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
  title              text NOT NULL,
  material_category  material_category NOT NULL,
  quantity_tonnes    numeric(12,2) NOT NULL CHECK (quantity_tonnes > 0),
  min_lot_tonnes     numeric(12,2) CHECK (min_lot_tonnes > 0),
  max_price_inr      numeric(12,2) NOT NULL CHECK (max_price_inr >= 0),
  origin_label       text NOT NULL,
  latitude           double precision NOT NULL CHECK (latitude BETWEEN -90 AND 90),
  longitude          double precision NOT NULL CHECK (longitude BETWEEN -180 AND 180),
  location           geography(Point, 4326) GENERATED ALWAYS AS
                       (ST_SetSRID(ST_MakePoint(longitude, latitude), 4326)::geography) STORED,
  radius_km          numeric(7,2) NOT NULL CHECK (radius_km > 0 AND radius_km <= 1500),
  end_use            text,
  required_specs     jsonb NOT NULL DEFAULT '{}'::jsonb,  -- {max_moisture_pct, min_purity_pct, physical_states[]}
  status             text NOT NULL DEFAULT 'active' CHECK (status IN ('active','fulfilled','archived')),
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX requirements_location_gix ON requirements USING GIST (location);
CREATE INDEX requirements_receiver_idx ON requirements (receiver_id);

-- Explicit buyer state transitions that unseal the seller.
CREATE TABLE deal_likes (
  receiver_id     uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  listing_id      uuid NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
  requirement_id  uuid REFERENCES requirements(id) ON DELETE SET NULL,
  created_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (receiver_id, listing_id)
);
CREATE TABLE shortlisted_deals (
  receiver_id     uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  listing_id      uuid NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
  requirement_id  uuid REFERENCES requirements(id) ON DELETE SET NULL,
  note            text,
  created_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (receiver_id, listing_id)
);
-- Source of truth for disclosure. Unliking does not re-seal: information once
-- disclosed cannot be un-disclosed, so the grant is permanent and auditable.
CREATE TABLE disclosure_grants (
  receiver_id  uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  listing_id   uuid NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
  reason       text NOT NULL CHECK (reason IN ('like', 'shortlist', 'quote_request')),
  granted_at   timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (receiver_id, listing_id)
);

CREATE TABLE quote_requests (
  id                     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  requirement_id         uuid NOT NULL REFERENCES requirements(id) ON DELETE RESTRICT,
  listing_id             uuid NOT NULL REFERENCES listings(id) ON DELETE RESTRICT,
  receiver_id            uuid NOT NULL REFERENCES users(id),
  sender_id              uuid NOT NULL REFERENCES users(id),
  quantity_tonnes        numeric(12,2) NOT NULL CHECK (quantity_tonnes > 0),
  proposed_price_inr     numeric(12,2) CHECK (proposed_price_inr >= 0),
  delivery_window        text,
  message                text CHECK (char_length(message) <= 2000),
  cost_snapshot          jsonb,      -- road distance, freight-rate assumption, landed cost at submission
  status                 quote_status NOT NULL DEFAULT 'Pending',
  sender_response        text CHECK (char_length(sender_response) <= 2000),
  created_at             timestamptz NOT NULL DEFAULT now(),
  updated_at             timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX quote_requests_receiver_idx ON quote_requests (receiver_id);
CREATE INDEX quote_requests_sender_idx ON quote_requests (sender_id);
CREATE UNIQUE INDEX quote_requests_open_uq ON quote_requests (requirement_id, listing_id)
  WHERE status IN ('Pending', 'Accepted');

CREATE TABLE match_snapshots (
  requirement_id            uuid PRIMARY KEY REFERENCES requirements(id) ON DELETE CASCADE,
  computed_at               timestamptz NOT NULL DEFAULT now(),
  candidate_count           integer NOT NULL,
  routed_count              integer NOT NULL,
  lowest_delivered_inr_per_t numeric(12,2),
  freight_rate_inr_per_tkm  numeric(8,3) NOT NULL
);

-- ---------------------------------------------------------------- technical review
CREATE TABLE review_annotations (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  listing_id   uuid NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
  reviewer_id  uuid NOT NULL REFERENCES users(id),
  field        text,                    -- e.g. 'moisture_pct' or NULL for general notes
  note         text NOT NULL CHECK (char_length(note) BETWEEN 1 AND 4000),
  created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE review_status_history (
  id           bigserial PRIMARY KEY,
  listing_id   uuid NOT NULL REFERENCES listings(id) ON DELETE CASCADE,
  reviewer_id  uuid NOT NULL REFERENCES users(id),
  from_status  review_status NOT NULL,
  to_status    review_status NOT NULL,
  note         text,
  changed_at   timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------- immutable audit trail
CREATE TABLE audit_log (
  id             bigint PRIMARY KEY,
  occurred_at    timestamptz NOT NULL,
  event_type     text NOT NULL,
  actor_user_id  uuid,
  actor_role     user_role,
  ip             inet,
  user_agent     text,
  target_type    text,
  target_id      text,
  details        jsonb NOT NULL DEFAULT '{}'::jsonb,
  prev_hash      bytea,
  entry_hash     bytea NOT NULL
);
CREATE SEQUENCE audit_log_id_seq OWNED BY audit_log.id;
CREATE INDEX audit_log_event_idx ON audit_log (event_type, occurred_at DESC);
CREATE INDEX audit_log_actor_idx ON audit_log (actor_user_id, occurred_at DESC);

-- Hash chain: each row commits to the previous one. The advisory lock serialises
-- writers so ids, timestamps and the chain are assigned in one consistent order.
CREATE FUNCTION audit_log_chain() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE prev bytea;
BEGIN
  PERFORM pg_advisory_xact_lock(7272741);
  SELECT entry_hash INTO prev FROM audit_log ORDER BY id DESC LIMIT 1;
  NEW.id          := nextval('audit_log_id_seq');
  NEW.occurred_at := clock_timestamp();
  NEW.prev_hash   := prev;
  NEW.entry_hash  := digest(
      coalesce(encode(prev, 'hex'), 'GENESIS') || '|' || NEW.id::text || '|' ||
      to_char(NEW.occurred_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US') || '|' ||
      NEW.event_type || '|' || coalesce(NEW.actor_user_id::text, '') || '|' ||
      coalesce(NEW.target_type, '') || '|' || coalesce(NEW.target_id, '') || '|' ||
      NEW.details::text, 'sha256');
  RETURN NEW;
END $$;

CREATE FUNCTION audit_log_reject_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'audit_log is append-only (% rejected)', TG_OP USING ERRCODE = 'insufficient_privilege';
END $$;

CREATE TRIGGER audit_log_chain_trg BEFORE INSERT ON audit_log FOR EACH ROW EXECUTE FUNCTION audit_log_chain();
CREATE TRIGGER audit_log_no_update BEFORE UPDATE OR DELETE ON audit_log FOR EACH ROW EXECUTE FUNCTION audit_log_reject_mutation();
CREATE TRIGGER audit_log_no_truncate BEFORE TRUNCATE ON audit_log FOR EACH STATEMENT EXECUTE FUNCTION audit_log_reject_mutation();

-- Verification helper: returns the first id whose hash does not recompute (NULL = chain intact).
CREATE FUNCTION audit_log_verify() RETURNS bigint LANGUAGE plpgsql STABLE AS $$
DECLARE r record; prev bytea := NULL; h bytea;
BEGIN
  FOR r IN SELECT * FROM audit_log ORDER BY id LOOP
    h := digest(
      coalesce(encode(prev, 'hex'), 'GENESIS') || '|' || r.id::text || '|' ||
      to_char(r.occurred_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US') || '|' ||
      r.event_type || '|' || coalesce(r.actor_user_id::text, '') || '|' ||
      coalesce(r.target_type, '') || '|' || coalesce(r.target_id, '') || '|' ||
      r.details::text, 'sha256');
    IF r.prev_hash IS DISTINCT FROM prev OR r.entry_hash <> h THEN RETURN r.id; END IF;
    prev := r.entry_hash;
  END LOOP;
  RETURN NULL;
END $$;
