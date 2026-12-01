"""Append-only security audit trail.

Events are written on their own connection + transaction so they persist even when
the request's business transaction rolls back (e.g. an auth failure that returns 401).
Immutability and the hash chain are enforced by triggers in migrations/001_init.sql.
"""
from __future__ import annotations

import json
import logging
import uuid
from enum import Enum

from sqlalchemy import text

from app.db import get_engine

log = logging.getLogger("recypher.audit")


class AuditEvent(str, Enum):
    REGISTERED = "auth.registered"
    LOGIN_SUCCEEDED = "auth.login_succeeded"
    LOGIN_FAILED = "auth.login_failed"
    LOGIN_THROTTLED = "auth.login_throttled"
    ACCOUNT_LOCKED = "auth.account_locked"
    LOGOUT = "auth.logout"
    REFRESH_REUSE_DETECTED = "auth.refresh_token_reuse_detected"
    TOKEN_INVALID = "auth.token_invalid"
    CSRF_REJECTED = "auth.csrf_rejected"
    ROLE_DENIED = "authz.role_denied"
    OWNERSHIP_DENIED = "authz.ownership_denied"
    SELLER_UNSEALED = "privacy.seller_identity_unsealed"
    DOCUMENT_ACCESSED = "privacy.document_accessed"
    REVIEW_STATUS_CHANGED = "review.status_changed"
    QUOTE_CREATED = "deal.quote_created"
    QUOTE_STATUS_CHANGED = "deal.quote_status_changed"


def record(event: AuditEvent, *, actor_id: uuid.UUID | None = None, actor_role: str | None = None,
           ip: str | None = None, user_agent: str | None = None, target_type: str | None = None,
           target_id: str | uuid.UUID | None = None, details: dict | None = None) -> None:
    # details must never contain secrets, passwords, tokens or raw PII beyond identifiers.
    try:
        with get_engine().begin() as conn:
            conn.execute(
                text("""INSERT INTO audit_log (event_type, actor_user_id, actor_role, ip, user_agent,
                                               target_type, target_id, details)
                        VALUES (:e, :a, CAST(:r AS user_role), CAST(:ip AS inet), :ua, :tt, :tid, CAST(:d AS jsonb))"""),
                {"e": event.value, "a": actor_id, "r": actor_role, "ip": ip,
                 "ua": (user_agent or "")[:300] or None, "tt": target_type,
                 "tid": str(target_id) if target_id is not None else None,
                 "d": json.dumps(details or {}, sort_keys=True, default=str)},
            )
    except Exception:  # audit failure must be loud but must not leak details to the client
        log.exception("AUDIT WRITE FAILED for event %s", event.value)
        raise
