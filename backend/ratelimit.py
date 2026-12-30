"""
backend/ratelimit.py — Concept 5: rate limiting for login endpoints.

A sliding-window counter kept in memory. Enough for the single API process we
run (see ai_adapter.py: one Uvicorn process). If we ever run several processes,
this must move to Redis or the database.

Two limits per endpoint:
  * attempts per client address per minute (stops one machine hammering us)
  * FAILED attempts per client address per 15 minutes (stops token guessing
    while letting a real device that logs in often keep working)
"""
import os
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request


def _env_int(name, default):
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


class SlidingWindow:
    def __init__(self, limit: int, window_s: float):
        self.limit, self.window_s = limit, window_s
        self._hits = defaultdict(deque)
        self._lock = threading.Lock()

    def _trim(self, q, now):
        while q and now - q[0] > self.window_s:
            q.popleft()

    def blocked_for(self, key) -> float:
        """Seconds until `key` may try again, 0 if it may try now."""
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            self._trim(q, now)
            if len(q) < self.limit:
                return 0.0
            return max(0.0, self.window_s - (now - q[0]))

    def hit(self, key):
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            self._trim(q, now)
            q.append(now)
            if len(self._hits) > 10000:            # keep memory bounded
                for k in [k for k, v in self._hits.items() if not v][:5000]:
                    del self._hits[k]

    def reset(self):
        with self._lock:
            self._hits.clear()


class LoginLimiter:
    def __init__(self, name: str, per_minute: int, failures_per_15min: int):
        self.name = name
        self.attempts = SlidingWindow(per_minute, 60)
        self.failures = SlidingWindow(failures_per_15min, 15 * 60)

    @staticmethod
    def client_key(request: Request) -> str:
        # Behind Caddy the real address is in X-Forwarded-For (first entry).
        # Only trust that header when TRUST_PROXY=1 (deploy/docker-compose.yml
        # sets it). Without a proxy in front, any client can write the header,
        # and a new fake address on every request would skip every limit.
        fwd = request.headers.get("x-forwarded-for", "")
        if fwd and os.getenv("TRUST_PROXY", "0") == "1":
            return fwd.split(",")[0].strip()
        return request.client.host if request.client else "unknown"

    def check(self, request: Request) -> str:
        """Call at the start of the endpoint. Raises 429 when over a limit."""
        key = self.client_key(request)
        wait = max(self.attempts.blocked_for(key), self.failures.blocked_for(key))
        if wait > 0:
            raise HTTPException(
                status_code=429,
                detail="Too many login attempts. Try again later.",
                headers={"Retry-After": str(int(wait) + 1)},
            )
        self.attempts.hit(key)
        return key

    def failed(self, key: str):
        self.failures.hit(key)

    def reset(self):
        self.attempts.reset()
        self.failures.reset()


device_login_limiter = LoginLimiter(
    "device", _env_int("RATE_DEVICE_PER_MIN", 10), _env_int("RATE_DEVICE_FAIL_PER_15MIN", 5))
password_login_limiter = LoginLimiter(
    "password", _env_int("RATE_LOGIN_PER_MIN", 10), _env_int("RATE_LOGIN_FAIL_PER_15MIN", 8))
# Open clinician sign-up: a few accounts per address per minute is plenty.
clinician_signup_limiter = LoginLimiter(
    "clinician-signup", _env_int("RATE_SIGNUP_PER_MIN", 3), _env_int("RATE_SIGNUP_FAIL_PER_15MIN", 20))

# Open patient sign-up (POST /patient/register-secure).
patient_signup_limiter = LoginLimiter(
    "patient-signup", _env_int("RATE_PATIENT_SIGNUP_PER_MIN", 10), _env_int("RATE_PATIENT_SIGNUP_FAIL_PER_15MIN", 20))

# Patient account security (backend/patient_accounts.py).
forgot_password_limiter = LoginLimiter(
    "forgot-password", _env_int("RATE_FORGOT_PER_MIN", 5), _env_int("RATE_FORGOT_FAIL_PER_15MIN", 20))
reset_password_limiter = LoginLimiter(
    "reset-password", _env_int("RATE_RESET_PER_MIN", 10), _env_int("RATE_RESET_FAIL_PER_15MIN", 10))
link_patient_limiter = LoginLimiter(
    "link-patient", _env_int("RATE_LINK_PER_MIN", 10), _env_int("RATE_LINK_FAIL_PER_15MIN", 10))


def reset_all():
    """For tests."""
    device_login_limiter.reset()
    password_login_limiter.reset()
    clinician_signup_limiter.reset()
    patient_signup_limiter.reset()
    forgot_password_limiter.reset()
    reset_password_limiter.reset()
    link_patient_limiter.reset()
