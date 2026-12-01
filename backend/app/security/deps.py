"""FastAPI dependencies: authentication, RBAC, CSRF, client metadata."""
from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.audit import AuditEvent, record
from app.config import get_settings
from app.db import get_db
from app.domain import Role
from app.errors import forbidden, unauthorized
from app.models import User
from app.security.cookies import CSRF_HEADER, cookie_names
from app.security.csrf import verify_csrf_token
from app.security.tokens import TokenError, decode_access_token

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


@dataclass(frozen=True)
class ClientMeta:
    ip: str | None
    user_agent: str | None


@dataclass(frozen=True)
class CurrentUser:
    id: uuid.UUID
    role: Role
    session_id: str
    email: str
    display_name: str


def client_meta(request: Request) -> ClientMeta:
    ip = request.client.host if request.client else None
    if get_settings().trust_proxy_headers:
        fwd = request.headers.get("x-forwarded-for")
        if fwd:
            ip = fwd.split(",")[0].strip()
    return ClientMeta(ip=ip, user_agent=request.headers.get("user-agent"))


def get_current_user(request: Request, db: Session = Depends(get_db),
                     meta: ClientMeta = Depends(client_meta)) -> CurrentUser:
    s = get_settings()
    names = cookie_names()
    token = request.cookies.get(names.access)
    if not token:
        raise unauthorized()
    try:
        claims = decode_access_token(token, key=s.jwt_signing_key.get_secret_value(),
                                     issuer=s.jwt_issuer, audience=s.jwt_audience)
    except TokenError as e:
        # Expiry is routine (client refreshes); only log tampering-like failures.
        if str(e) != "ExpiredSignatureError":
            record(AuditEvent.TOKEN_INVALID, ip=meta.ip, user_agent=meta.user_agent, details={"reason": str(e)})
        raise unauthorized("Session expired or invalid.") from None
    user = db.get(User, claims.user_id)
    if user is None or not user.is_active or user.role.value != claims.role:
        raise unauthorized("Session expired or invalid.")
    cu = CurrentUser(user.id, user.role, claims.session_id, user.email, user.display_name)

    if request.method in UNSAFE_METHODS:
        ok = verify_csrf_token(s.token_pepper.get_secret_value().encode(), cu.session_id,
                               request.headers.get(CSRF_HEADER), request.cookies.get(names.csrf))
        if not ok:
            record(AuditEvent.CSRF_REJECTED, actor_id=cu.id, actor_role=cu.role.value, ip=meta.ip,
                   user_agent=meta.user_agent, target_type="route", target_id=request.url.path)
            raise forbidden("CSRF validation failed.")
    return cu


def require_roles(*roles: Role) -> Callable[..., CurrentUser]:
    allowed = frozenset(roles)

    def _dep(request: Request, user: CurrentUser = Depends(get_current_user),
             meta: ClientMeta = Depends(client_meta)) -> CurrentUser:
        if user.role not in allowed:
            record(AuditEvent.ROLE_DENIED, actor_id=user.id, actor_role=user.role.value, ip=meta.ip,
                   user_agent=meta.user_agent, target_type="route",
                   target_id=f"{request.method} {request.url.path}",
                   details={"required": sorted(r.value for r in allowed)})
            raise forbidden()
        return user

    return _dep


def deny_ownership(user: CurrentUser, meta: ClientMeta, target_type: str, target_id) -> None:
    """Record a row-level ownership violation. Callers then raise 404 (not 403) so
    the existence of other tenants' rows is not revealed."""
    record(AuditEvent.OWNERSHIP_DENIED, actor_id=user.id, actor_role=user.role.value, ip=meta.ip,
           user_agent=meta.user_agent, target_type=target_type, target_id=target_id)
