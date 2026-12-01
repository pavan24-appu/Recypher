from __future__ import annotations

from collections.abc import Iterator
from functools import lru_cache
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings


def _sqlalchemy_url(raw: str) -> str:
    # Accept plain postgres:// URLs and pin the psycopg3 driver.
    for prefix in ("postgres://", "postgresql://"):
        if raw.startswith(prefix):
            return "postgresql+psycopg://" + raw[len(prefix):]
    return raw


@lru_cache
def get_engine() -> Engine:
    s = get_settings()
    return create_engine(
        _sqlalchemy_url(s.database_url.get_secret_value()),
        pool_pre_ping=True, pool_size=10, max_overflow=10,
        hide_parameters=True,          # never echo bound values (emails, hashes) into logs/errors
    )


@lru_cache
def _session_factory() -> sessionmaker[Session]:
    return sessionmaker(get_engine(), expire_on_commit=False, autoflush=False)


def get_db() -> Iterator[Session]:
    db = _session_factory()()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"


def run_migrations(engine: Engine | None = None) -> list[str]:
    engine = engine or get_engine()
    applied: list[str] = []
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE IF NOT EXISTS schema_migrations (name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"))
        done = {r[0] for r in conn.execute(text("SELECT name FROM schema_migrations"))}
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        if path.name in done:
            continue
        with engine.begin() as conn:
            conn.exec_driver_sql(path.read_text())
            conn.execute(text("INSERT INTO schema_migrations(name) VALUES (:n)"), {"n": path.name})
        applied.append(path.name)
    return applied
