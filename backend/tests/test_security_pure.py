import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.security import throttle
from app.security.csrf import issue_csrf_token, verify_csrf_token
from app.security.tokens import TokenError, create_access_token, decode_access_token, hash_refresh_token

K = "x" * 40
T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_progressive_backoff_then_lockout():
    st = throttle.ThrottleState()
    delays, locked_at = [], None
    for i in range(1, 11):
        st, just_locked = throttle.register_failure(st, T0)
        delays.append(throttle.backoff_delay(i).total_seconds())
        if just_locked:
            locked_at = i
    assert delays[:3] == [0, 0, 0] and delays[3:6] == [2, 4, 8]        # doubling after free attempts
    assert locked_at == throttle.LOCKOUT_THRESHOLD
    d = throttle.check(st, T0 + timedelta(minutes=5))
    assert not d.allowed and d.locked and d.retry_after_s > 0
    assert throttle.check(st, T0 + throttle.LOCKOUT_DURATION + timedelta(seconds=1)).allowed


def test_backoff_caps_and_window_resets():
    assert throttle.backoff_delay(50) == throttle.MAX_DELAY
    st, _ = throttle.register_failure(throttle.ThrottleState(failures=5, window_start=T0), T0 + timedelta(hours=2))
    assert st.failures == 1


def test_csrf_bound_to_session():
    key = b"p" * 32
    tok = issue_csrf_token(key, "sid-1")
    assert verify_csrf_token(key, "sid-1", tok, tok)
    assert not verify_csrf_token(key, "sid-2", tok, tok)            # other session
    assert not verify_csrf_token(key, "sid-1", tok, tok + "x")      # header != cookie
    assert not verify_csrf_token(key, "sid-1", None, tok)
    forged = tok.split(".")[0] + ".AAAA"
    assert not verify_csrf_token(key, "sid-1", forged, forged)


def test_access_token_roundtrip_and_rejections():
    uid = uuid.uuid4()
    tok, _ = create_access_token(key=K, issuer="i", audience="a", user_id=uid, role="receiver", session_id="s",
                                 ttl=timedelta(minutes=10))
    c = decode_access_token(tok, key=K, issuer="i", audience="a")
    assert c.user_id == uid and c.role == "receiver" and c.session_id == "s"
    with pytest.raises(TokenError):
        decode_access_token(tok, key="y" * 40, issuer="i", audience="a")
    with pytest.raises(TokenError):
        decode_access_token(tok, key=K, issuer="i", audience="other")
    old, _ = create_access_token(key=K, issuer="i", audience="a", user_id=uid, role="receiver", session_id="s",
                                 ttl=timedelta(minutes=10), now=datetime.now(timezone.utc) - timedelta(hours=1))
    with pytest.raises(TokenError):
        decode_access_token(old, key=K, issuer="i", audience="a")


def test_alg_none_rejected():
    import jwt
    forged = jwt.encode({"sub": str(uuid.uuid4()), "role": "technical_reviewer", "sid": "s", "jti": "j",
                         "iat": 0, "exp": 9999999999, "iss": "i", "aud": "a", "typ": "access"}, key=None, algorithm="none")
    with pytest.raises(TokenError):
        decode_access_token(forged, key=K, issuer="i", audience="a")


def test_refresh_hash_is_keyed():
    assert hash_refresh_token(b"a" * 32, "t") != hash_refresh_token(b"b" * 32, "t")


def test_argon2id_per_user_salt():
    pytest.importorskip("argon2")
    from app.security.passwords import hash_password, verify_password
    h1, h2 = hash_password("Correct-horse-42"), hash_password("Correct-horse-42")
    assert h1.startswith("$argon2id$") and h1 != h2                     # unique salt per hash
    assert verify_password(h1, "Correct-horse-42") and not verify_password(h1, "wrong")
    assert not verify_password(None, "anything")                         # unknown user path
