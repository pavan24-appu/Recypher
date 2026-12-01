"""Short-lived JWT access tokens + opaque rotating refresh tokens.

* Access token: HS256 JWT, 10 min default, claims ``sub, role, sid, jti, iat, nbf, exp, iss, aud, typ``.
* Refresh token: 256-bit random opaque value. Only ``HMAC-SHA256(pepper, token)`` is stored.
  Each use rotates it (old row marked ``used_at``, new row in the same ``family_id``).
  Presenting an already-used token is treated as theft: the whole family is revoked
  and a ``refresh_token_reuse_detected`` audit event is written.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import jwt

ALGORITHM = "HS256"


@dataclass(frozen=True)
class AccessClaims:
    user_id: uuid.UUID
    role: str
    session_id: str
    jti: str
    expires_at: datetime


class TokenError(Exception):
    pass


def create_access_token(*, key: str, issuer: str, audience: str, user_id: uuid.UUID, role: str,
                        session_id: str, ttl: timedelta, now: datetime | None = None) -> tuple[str, datetime]:
    now = now or datetime.now(timezone.utc)
    exp = now + ttl
    payload = {
        "sub": str(user_id), "role": role, "sid": session_id, "jti": secrets.token_urlsafe(12),
        "iat": int(now.timestamp()), "nbf": int(now.timestamp()), "exp": int(exp.timestamp()),
        "iss": issuer, "aud": audience, "typ": "access",
    }
    return jwt.encode(payload, key, algorithm=ALGORITHM), exp


def decode_access_token(token: str, *, key: str, issuer: str, audience: str) -> AccessClaims:
    try:
        p = jwt.decode(
            token, key, algorithms=[ALGORITHM], issuer=issuer, audience=audience,
            options={"require": ["sub", "role", "sid", "exp", "iat", "iss", "aud", "jti"]},
            leeway=5,
        )
    except jwt.PyJWTError as e:  # expired, bad signature, wrong aud/iss, alg confusion...
        raise TokenError(type(e).__name__) from e
    if p.get("typ") != "access":
        raise TokenError("wrong token type")
    return AccessClaims(uuid.UUID(p["sub"]), p["role"], p["sid"], p["jti"],
                        datetime.fromtimestamp(p["exp"], timezone.utc))


def new_refresh_token() -> str:
    return secrets.token_urlsafe(32)


def hash_refresh_token(pepper: bytes, token: str) -> bytes:
    return hmac.new(pepper, f"refresh|{token}".encode(), hashlib.sha256).digest()
