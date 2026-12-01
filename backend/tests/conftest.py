"""Test configuration. Pure tests need nothing. API tests need a disposable
Postgres+PostGIS database: export RECYPHER_TEST_DATABASE_URL (it will be WIPED)."""
import os
import tempfile

TEST_DB = os.environ.get("RECYPHER_TEST_DATABASE_URL")

os.environ.setdefault("RECYPHER_APP_ENV", "test")
os.environ["RECYPHER_DATABASE_URL"] = TEST_DB or "postgresql://unused:unused@localhost:1/unused"
os.environ.setdefault("RECYPHER_JWT_SIGNING_KEY", "test-signing-key-" + "x" * 40)
os.environ.setdefault("RECYPHER_TOKEN_PEPPER", "test-pepper-" + "y" * 40)
os.environ.setdefault("RECYPHER_COOKIE_SECURE", "false")
os.environ.setdefault("RECYPHER_ALLOWED_ORIGINS", "http://testserver")
os.environ.setdefault("RECYPHER_UPLOAD_DIR", tempfile.mkdtemp(prefix="recypher-test-"))
os.environ.setdefault("RECYPHER_SEED_DEMO_PASSWORD", "Sample-Demo-Passw0rd!")
os.environ.setdefault("RECYPHER_OSRM_URL", "http://osrm.test")
