"""Every response must carry the basic security headers."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

from fastapi.testclient import TestClient
from backend.main import app

client = TestClient(app)


def test_api_error_response_has_headers():
    # No login -> 401, but the headers must still be there
    r = client.get("/api/patients")
    assert r.status_code in (401, 403, 503)
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["Referrer-Policy"] == "no-referrer"
    assert "camera=(self)" in r.headers["Permissions-Policy"]
    assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]
    assert r.headers["Cache-Control"] == "no-store"


def test_docs_not_broken_by_csp():
    r = client.get("/openapi.json")
    assert r.status_code == 200
    assert "Content-Security-Policy" not in r.headers
    assert r.headers["X-Content-Type-Options"] == "nosniff"


def test_hsts_only_over_https():
    plain = client.get("/api/patients")
    assert "Strict-Transport-Security" not in plain.headers
    behind_proxy = client.get(
        "/api/patients", headers={"X-Forwarded-Proto": "https"}
    )
    assert "max-age=" in behind_proxy.headers["Strict-Transport-Security"]


def test_cors_preflight_still_works():
    r = client.options(
        "/api/patients",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert r.headers["X-Content-Type-Options"] == "nosniff"
