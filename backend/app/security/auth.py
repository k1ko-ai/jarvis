"""Per-device authentication state (D-07).

* Launch codes: single use, short-lived, kept in memory only (hash), printed at start-up.
* Device tokens: long-lived, stored on the device; the DB keeps only SHA-256.
* Session tokens: short-lived, in memory on both sides; lost on restart by design.
* PIN: argon2id hash in ``app_user.pin_hash``; wrong attempts are throttled per device.

The client IP is never used as proof of trust.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

Clock = Callable[[], float]

PIN_MAX_FAILURES = 5
PIN_LOCKOUT_S = 60.0

_pin_hasher = PasswordHasher()  # argon2id with library defaults


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_pin(pin: str) -> str:
    return _pin_hasher.hash(pin)


def verify_pin(pin_hash: str, pin: str) -> bool:
    try:
        return _pin_hasher.verify(pin_hash, pin)
    except (VerificationError, InvalidHashError):
        return False


class LaunchCodes:
    def __init__(self, ttl_s: float, clock: Clock = time.monotonic) -> None:
        self._ttl_s = ttl_s
        self._clock = clock
        self._codes: dict[str, float] = {}

    def issue(self) -> str:
        code = secrets.token_urlsafe(24)
        self._purge()
        self._codes[hash_token(code)] = self._clock() + self._ttl_s
        return code

    def consume(self, code: str) -> bool:
        """True exactly once for a valid, unexpired code."""
        self._purge()
        candidate = hash_token(code)
        for stored in list(self._codes):
            if hmac.compare_digest(stored, candidate):
                del self._codes[stored]
                return True
        return False

    def _purge(self) -> None:
        now = self._clock()
        for key, expires in list(self._codes.items()):
            if expires <= now:
                del self._codes[key]


class PairingCodes(LaunchCodes):
    """Codes for "Add device" (Phase 3M): single use, short-lived, at most one live code.

    Issuing a new code cancels the previous one, so a QR left on the screen or in a photo
    stops working as soon as the owner asks for another."""

    def issue(self) -> str:
        self._codes.clear()
        return super().issue()

    def cancel(self) -> None:
        self._codes.clear()

    @property
    def ttl_s(self) -> float:
        return self._ttl_s


@dataclass
class Session:
    token_hash: str
    device_id: str
    created: float
    last_activity: float
    locked: bool = False


class SessionStore:
    def __init__(self, ttl_s: float, clock: Clock = time.monotonic) -> None:
        self._ttl_s = ttl_s
        self._clock = clock
        self._sessions: dict[str, Session] = {}

    @property
    def ttl_s(self) -> float:
        return self._ttl_s

    def create(self, device_id: str) -> str:
        token = new_token()
        now = self._clock()
        self._sessions[hash_token(token)] = Session(hash_token(token), device_id, now, now)
        return token

    def get(self, token: str) -> Session | None:
        session = self._sessions.get(hash_token(token))
        if session is None:
            return None
        if self._clock() - session.created > self._ttl_s:
            del self._sessions[session.token_hash]
            return None
        return session

    def idle_seconds(self, session: Session) -> float:
        return self._clock() - session.last_activity

    def touch(self, session: Session) -> None:
        session.last_activity = self._clock()

    def revoke_device(self, device_id: str) -> list[str]:
        revoked = [key for key, value in self._sessions.items() if value.device_id == device_id]
        for key in revoked:
            del self._sessions[key]
        return revoked

    def revoke_all(self) -> None:
        self._sessions.clear()


@dataclass
class PinThrottle:
    clock: Clock = time.monotonic
    _failures: dict[str, int] = field(default_factory=dict)
    _locked_until: dict[str, float] = field(default_factory=dict)

    def retry_after(self, key: str) -> float:
        remaining = self._locked_until.get(key, 0.0) - self.clock()
        return max(0.0, remaining)

    def failure(self, key: str) -> None:
        count = self._failures.get(key, 0) + 1
        if count >= PIN_MAX_FAILURES:
            self._locked_until[key] = self.clock() + PIN_LOCKOUT_S
            count = 0
        self._failures[key] = count

    def success(self, key: str) -> None:
        self._failures.pop(key, None)
        self._locked_until.pop(key, None)
