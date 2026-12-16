"""Reset the in-memory login rate limits between tests, so tests that log in
many times (sync, prescriptions) do not block each other."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
os.environ.setdefault("LIVE_LOG", "0")
# Tests make their own throw-away signing keys, so they never need (or read) a real .env.
import secrets as _secrets  # noqa: E402
os.environ.setdefault("PATIENT_JWT_SECRET", _secrets.token_urlsafe(48))
os.environ.setdefault("CLINICIAN_JWT_SECRET", _secrets.token_urlsafe(48))


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    try:
        import ratelimit
    except ImportError:
        yield
        return
    ratelimit.reset_all()
    yield
    ratelimit.reset_all()
