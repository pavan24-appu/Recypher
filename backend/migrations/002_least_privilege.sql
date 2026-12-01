-- Least-privilege runtime role. The API connects as recypher_app; migrations run as the owner.
-- Create the login role once, outside migrations, with a secret password:
--   CREATE ROLE recypher_app LOGIN PASSWORD '<from your secret manager>';
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'recypher_app') THEN
    GRANT USAGE ON SCHEMA public TO recypher_app;
    GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO recypher_app;
    GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO recypher_app;
    -- Audit log: append + read only (triggers also block mutation for the owner).
    REVOKE UPDATE, DELETE, TRUNCATE ON audit_log FROM recypher_app;
    REVOKE TRUNCATE ON ALL TABLES IN SCHEMA public FROM recypher_app;
  END IF;
END $$;
