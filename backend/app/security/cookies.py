"""Cookie names and setters.

With ``cookie_secure`` on (required in production), the ``__Host-`` / ``__Secure-``
prefixes make browsers refuse cookies that are not Secure (and, for ``__Host-``, not
host-only with Path=/). All auth cookies are HttpOnly; Secure; SameSite=Strict.
The CSRF cookie is JS-readable by design (double-submit) but is useless without the
HttpOnly session cookies and is HMAC-bound to the session.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from fastapi import Response

from app.config import get_settings

CSRF_HEADER = "x-csrf-token"
REFRESH_PATH = "/api/auth"   # refresh cookie is only sent to /api/auth/* (refresh, logout)


@dataclass(frozen=True)
class CookieNames:
    access: str
    refresh: str
    csrf: str


def cookie_names() -> CookieNames:
    if get_settings().cookie_secure:
        return CookieNames("__Host-rc_at", "__Secure-rc_rt", "__Host-rc_csrf")
    # Local http development only: browsers reject prefixed cookies without Secure.
    return CookieNames("rc_at", "rc_rt", "rc_csrf")


def set_session_cookies(resp: Response, *, access: str, access_exp: datetime, refresh: str,
                        refresh_exp: datetime, csrf: str) -> None:
    n, sec = cookie_names(), get_settings().cookie_secure
    resp.set_cookie(n.access, access, expires=access_exp, path="/", secure=sec, httponly=True, samesite="strict")
    resp.set_cookie(n.refresh, refresh, expires=refresh_exp, path=REFRESH_PATH, secure=sec, httponly=True, samesite="strict")
    resp.set_cookie(n.csrf, csrf, expires=refresh_exp, path="/", secure=sec, httponly=False, samesite="strict")


def clear_session_cookies(resp: Response) -> None:
    n, sec = cookie_names(), get_settings().cookie_secure
    resp.delete_cookie(n.access, path="/", secure=sec, httponly=True, samesite="strict")
    resp.delete_cookie(n.refresh, path=REFRESH_PATH, secure=sec, httponly=True, samesite="strict")
    resp.delete_cookie(n.csrf, path="/", secure=sec, httponly=False, samesite="strict")
