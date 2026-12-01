"""Brute-force throttling with progressive backoff and account lockout (pure policy).

Storage lives in the ``auth_throttle`` table (see routers/auth.py); this module only
decides. Two independent keys are checked on every login:

* ``acct:<sha256(email)>`` — strict: backoff after 3 failures, hard lock after 10.
  Applied whether or not the account exists, so responses don't reveal registration.
* ``ip:<addr>`` — looser (offices share NAT IPs): backoff after 20, lock after 100.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta


@dataclass(frozen=True)
class Policy:
    free_attempts: int
    base_delay: timedelta
    max_delay: timedelta
    lockout_threshold: int
    lockout_duration: timedelta
    window: timedelta


ACCOUNT = Policy(3, timedelta(seconds=2), timedelta(minutes=15), 10, timedelta(minutes=30), timedelta(hours=1))
IP = Policy(20, timedelta(seconds=1), timedelta(minutes=5), 100, timedelta(minutes=15), timedelta(hours=1))

# Back-compat names used in tests/docs (account policy).
FREE_ATTEMPTS, MAX_DELAY = ACCOUNT.free_attempts, ACCOUNT.max_delay
LOCKOUT_THRESHOLD, LOCKOUT_DURATION = ACCOUNT.lockout_threshold, ACCOUNT.lockout_duration


@dataclass(frozen=True)
class ThrottleState:
    failures: int = 0
    window_start: datetime | None = None
    next_allowed_at: datetime | None = None
    locked_until: datetime | None = None


@dataclass(frozen=True)
class Decision:
    allowed: bool
    retry_after_s: int = 0
    locked: bool = False


def policy_for(key: str) -> Policy:
    return IP if key.startswith("ip:") else ACCOUNT


def check(state: ThrottleState, now: datetime) -> Decision:
    if state.locked_until and now < state.locked_until:
        return Decision(False, _ceil_s(state.locked_until - now), locked=True)
    if state.next_allowed_at and now < state.next_allowed_at:
        return Decision(False, _ceil_s(state.next_allowed_at - now))
    return Decision(True)


def register_failure(state: ThrottleState, now: datetime, policy: Policy = ACCOUNT) -> tuple[ThrottleState, bool]:
    """Returns (new_state, just_locked)."""
    if state.window_start is None or now - state.window_start > policy.window:
        state = ThrottleState(failures=0, window_start=now)
    failures = state.failures + 1
    delay = backoff_delay(failures, policy)
    new = replace(state, failures=failures, next_allowed_at=now + delay if delay else None)
    already_locked = bool(state.locked_until and now < state.locked_until)
    if failures >= policy.lockout_threshold:
        new = replace(new, locked_until=now + policy.lockout_duration)
    return new, failures >= policy.lockout_threshold and not already_locked


def register_success() -> ThrottleState:
    return ThrottleState()


def backoff_delay(failures: int, policy: Policy = ACCOUNT) -> timedelta:
    if failures <= policy.free_attempts:
        return timedelta(0)
    exp = min(failures - policy.free_attempts - 1, 20)   # cap exponent: avoids timedelta overflow under sustained attack
    return min(policy.base_delay * (2 ** exp), policy.max_delay)


def _ceil_s(td: timedelta) -> int:
    s = td.total_seconds()
    return int(s) + (0 if s == int(s) else 1)
