from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from app.audit import AuditEvent, record
from app.config import get_settings
from app.db import get_db
from app.errors import ApiError, unauthorized, unprocessable
from app.models import AuthThrottle, RefreshToken, User
from app.schemas import LoginIn, RegisterIn
from app.security import throttle
from app.security.cookies import clear_session_cookies, cookie_names, set_session_cookies
from app.security.csrf import issue_csrf_token, verify_csrf_token
from app.security.deps import ClientMeta, CurrentUser, client_meta, get_current_user
from app.security.passwords import hash_password, needs_rehash, password_policy_errors, verify_password
from app.security.tokens import create_access_token, hash_refresh_token, new_refresh_token

router = APIRouter(prefix="/api/auth", tags=["auth"])
GENERIC_LOGIN_ERROR = "Invalid email or password."


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _pepper() -> bytes:
    return get_settings().token_pepper.get_secret_value().encode()


def _acct_key(email: str) -> str:
    return "acct:" + hashlib.sha256(email.lower().encode()).hexdigest()


def _load_state(db: Session, key: str) -> tuple[AuthThrottle | None, throttle.ThrottleState]:
    row = db.execute(select(AuthThrottle).where(AuthThrottle.key == key).with_for_update()).scalar_one_or_none()
    if row is None:
        return None, throttle.ThrottleState()
    return row, throttle.ThrottleState(row.failures, row.window_start, row.next_allowed_at, row.locked_until)


def _save_state(db: Session, key: str, row: AuthThrottle | None, st: throttle.ThrottleState) -> None:
    if row is None:
        row = AuthThrottle(key=key)
        db.add(row)
    row.failures, row.window_start = st.failures, st.window_start
    row.next_allowed_at, row.locked_until, row.updated_at = st.next_allowed_at, st.locked_until, _now()


def _issue_session(db: Session, resp: Response, user: User, meta: ClientMeta, family_id: uuid.UUID | None = None) -> None:
    s = get_settings()
    now = _now()
    family_id = family_id or uuid.uuid4()
    access, access_exp = create_access_token(
        key=s.jwt_signing_key.get_secret_value(), issuer=s.jwt_issuer, audience=s.jwt_audience,
        user_id=user.id, role=user.role.value, session_id=str(family_id),
        ttl=timedelta(minutes=s.access_token_ttl_minutes), now=now)
    refresh = new_refresh_token()
    refresh_exp = now + timedelta(days=s.refresh_token_ttl_days)
    db.add(RefreshToken(user_id=user.id, family_id=family_id, token_hash=hash_refresh_token(_pepper(), refresh),
                        expires_at=refresh_exp, ip=meta.ip, user_agent=(meta.user_agent or "")[:300]))
    set_session_cookies(resp, access=access, access_exp=access_exp, refresh=refresh, refresh_exp=refresh_exp,
                        csrf=issue_csrf_token(_pepper(), str(family_id)))


def _me(user: User) -> dict:
    return {"id": str(user.id), "email": user.email, "role": user.role.value,
            "display_name": user.display_name, "org_name": user.org_name}


@router.post("/register", status_code=201)
def register(body: RegisterIn, response: Response, db: Session = Depends(get_db),
             meta: ClientMeta = Depends(client_meta)):
    email = body.email.lower()
    errs = password_policy_errors(body.password, email)
    if errs:
        raise unprocessable("Password does not meet policy.", {"password": errs})
    if db.scalar(select(User.id).where(User.email == email)):
        # Do not confirm whether the address is registered.
        raise ApiError(409, "registration_failed", "Registration could not be completed. Try signing in instead.")
    user = User(email=email, password_hash=hash_password(body.password), role=body.role,
                display_name=body.display_name, org_name=body.org_name)
    db.add(user)
    db.flush()
    record(AuditEvent.REGISTERED, actor_id=user.id, actor_role=user.role.value, ip=meta.ip, user_agent=meta.user_agent)
    _issue_session(db, response, user, meta)
    return _me(user)


@router.post("/login")
def login(body: LoginIn, response: Response, db: Session = Depends(get_db), meta: ClientMeta = Depends(client_meta)):
    email = body.email.lower()
    now = _now()
    keys = [_acct_key(email)] + ([f"ip:{meta.ip}"] if meta.ip else [])
    states = {k: _load_state(db, k) for k in keys}

    for k, (_, st) in states.items():
        d = throttle.check(st, now)
        if not d.allowed:
            record(AuditEvent.LOGIN_THROTTLED, ip=meta.ip, user_agent=meta.user_agent,
                   details={"key_type": k.split(":")[0], "locked": d.locked, "retry_after_s": d.retry_after_s})
            raise ApiError(429, "too_many_attempts",
                           "Too many sign-in attempts. Please wait before trying again.",
                           {"retry_after_s": d.retry_after_s}, headers={"Retry-After": str(d.retry_after_s)})

    user = db.scalar(select(User).where(User.email == email))
    ok = verify_password(user.password_hash if user else None, body.password) and bool(user and user.is_active)

    if not ok:
        for k, (row, st) in states.items():
            new, just_locked = throttle.register_failure(st, now, throttle.policy_for(k))
            _save_state(db, k, row, new)
            if just_locked:
                record(AuditEvent.ACCOUNT_LOCKED if k.startswith("acct:") else AuditEvent.LOGIN_THROTTLED,
                       actor_id=user.id if (user and k.startswith("acct:")) else None, ip=meta.ip,
                       user_agent=meta.user_agent,
                       details={"key_type": k.split(":")[0], "failures": new.failures,
                                "locked_until": new.locked_until.isoformat() if new.locked_until else None})
        db.commit()  # persist counters even though we return an error
        record(AuditEvent.LOGIN_FAILED, actor_id=user.id if user else None, ip=meta.ip, user_agent=meta.user_agent,
               details={"known_account": user is not None,
                        "account_failures": states[keys[0]][1].failures + 1})
        raise unauthorized(GENERIC_LOGIN_ERROR)

    assert user is not None
    for k, (row, _) in states.items():
        if row is not None:
            _save_state(db, k, row, throttle.register_success())
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    user.last_login_at = now
    _issue_session(db, response, user, meta)
    record(AuditEvent.LOGIN_SUCCEEDED, actor_id=user.id, actor_role=user.role.value, ip=meta.ip, user_agent=meta.user_agent)
    return _me(user)


@router.post("/refresh")
def refresh(request: Request, response: Response, db: Session = Depends(get_db),
            meta: ClientMeta = Depends(client_meta)):
    names = cookie_names()
    raw = request.cookies.get(names.refresh)
    if not raw:
        raise unauthorized()
    now = _now()
    tok = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(_pepper(), raw))
                    .with_for_update())
    if tok is None:
        clear_session_cookies(response)
        raise unauthorized("Session expired.")
    # CSRF: the refresh endpoint mutates state, so require the session-bound token too.
    if not verify_csrf_token(_pepper(), str(tok.family_id), request.headers.get("x-csrf-token"),
                             request.cookies.get(names.csrf)):
        record(AuditEvent.CSRF_REJECTED, actor_id=tok.user_id, ip=meta.ip, user_agent=meta.user_agent,
               target_type="route", target_id="/api/auth/refresh")
        raise ApiError(403, "forbidden", "CSRF validation failed.")
    if tok.used_at is not None or tok.revoked_at is not None:
        # Reuse of a rotated token => likely theft. Kill the whole session family.
        db.execute(update(RefreshToken).where(RefreshToken.family_id == tok.family_id,
                                              RefreshToken.revoked_at.is_(None)).values(revoked_at=now))
        db.commit()
        if tok.used_at is not None:
            record(AuditEvent.REFRESH_REUSE_DETECTED, actor_id=tok.user_id, ip=meta.ip, user_agent=meta.user_agent,
                   target_type="session", target_id=tok.family_id)
        clear_session_cookies(response)
        raise unauthorized("Session expired.")
    if tok.expires_at <= now:
        clear_session_cookies(response)
        raise unauthorized("Session expired.")
    user = db.get(User, tok.user_id)
    if user is None or not user.is_active:
        raise unauthorized()
    tok.used_at = now
    _issue_session(db, response, user, meta, family_id=tok.family_id)
    return _me(user)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, db: Session = Depends(get_db),
           user: CurrentUser = Depends(get_current_user), meta: ClientMeta = Depends(client_meta)):
    db.execute(text("UPDATE refresh_tokens SET revoked_at = now() WHERE family_id = :f AND revoked_at IS NULL"),
               {"f": user.session_id})
    clear_session_cookies(response)
    record(AuditEvent.LOGOUT, actor_id=user.id, actor_role=user.role.value, ip=meta.ip, user_agent=meta.user_agent)
    response.status_code = 204
    return response


@router.get("/me")
def me(user: CurrentUser = Depends(get_current_user), db: Session = Depends(get_db)):
    return _me(db.get(User, user.id))  # type: ignore[arg-type]
