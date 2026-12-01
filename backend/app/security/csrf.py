"""Session-bound, signed double-submit CSRF tokens (pure functions).

Token = ``<nonce>.<hmac(pepper, session_id + "." + nonce)>``. It is set in a
non-HttpOnly cookie so the frontend can echo it in the ``X-CSRF-Token`` header.
The server verifies (1) header == cookie and (2) the HMAC binds the token to the
session id (``sid`` claim of the access token). An attacker who can plant a cookie
cannot mint a valid token for the victim's session. This is layered on top of
``SameSite=Strict`` cookies and an Origin check.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _sig(key: bytes, session_id: str, nonce: str) -> str:
    return _b64(hmac.new(key, f"csrf|{session_id}|{nonce}".encode(), hashlib.sha256).digest())


def issue_csrf_token(key: bytes, session_id: str) -> str:
    nonce = _b64(secrets.token_bytes(18))
    return f"{nonce}.{_sig(key, session_id, nonce)}"


def verify_csrf_token(key: bytes, session_id: str, header_token: str | None, cookie_token: str | None) -> bool:
    if not header_token or not cookie_token:
        return False
    if not hmac.compare_digest(header_token, cookie_token):
        return False
    try:
        nonce, sig = header_token.split(".", 1)
    except ValueError:
        return False
    return hmac.compare_digest(sig, _sig(key, session_id, nonce))
