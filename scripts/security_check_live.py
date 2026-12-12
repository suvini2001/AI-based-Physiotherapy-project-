"""
scripts/security_check_live.py — E5: eight security checks against a RUNNING server.

scripts/security_check.py checks the code and the .env before deploying.
This one attacks the deployed server from outside, the way a stranger would.

  Person A
  1. Login required     every data route answers 401 without a token
  2. Fake tokens        a token signed with the wrong key, one with no
                        signature, and a patient token used on a clinician
                        route are all refused (expiry is unit-tested: it
                        needs the server's key to forge)
  3. Patient isolation  patient A cannot read patient B's data
  4. Legacy routes gone /api/seed, /api/live_frame, /api/launch-session,
                        /patient/register, /patient/login do not work
  Person B
  5. Live channel       an unassigned clinician gets no ticket; a patient's
                        ticket does not open another patient's room; a ticket
                        works once only
  6. Headers + HTTPS    security headers on API answers; on https, HSTS is set
                        and plain http is redirected
  7. CORS               another website's origin is not allowed; ours is
  8. Rate limiting      repeated bad device logins get 429

Run against a local server (started for you, temporary database, fictional data):
  python scripts/security_check_live.py --local
Run against the deployed server (makes two fictional test patients):
  python scripts/security_check_live.py --url https://your.server --origin https://your.site \\
      --clinician DR001 --clinician-password '...'
Writes results_network/n10_security.md and n10_security.json (paper: N10; plan: E5). Exit code 1 if any check fails.
"""
import argparse
import asyncio
import json
import os
import secrets
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "results_network"

results = []


def check(number, owner, name, passed, detail=""):
    results.append({"check": number, "owner": owner, "name": name, "passed": bool(passed), "detail": detail})
    print(f"  [{'PASS' if passed else 'FAIL'}] {number}. {name}{(' — ' + detail) if detail and not passed else ''}")


def forge(payload, key):
    from jose import jwt
    return jwt.encode(payload, key, algorithm="HS256")


async def ws_close_code(url):
    """Open a WebSocket, send nothing, return the close code (or 'open')."""
    import websockets
    try:
        async with websockets.connect(url, open_timeout=10) as ws:
            await ws.send(json.dumps({"type": "hello", "contract_version": 1, "role": "publisher", "client": "e5"}))
            msg = await asyncio.wait_for(ws.recv(), timeout=5)
            return "open" if '"welcome"' in msg else "other"
    except websockets.exceptions.InvalidStatus as e:        # closed before accept -> HTTP 403
        return e.response.status_code
    except websockets.exceptions.ConnectionClosed as e:
        return e.rcvd.code if e.rcvd else "closed"
    except Exception as e:
        return type(e).__name__


def run(base, origin, clinician, clinician_password):
    s = requests.Session()
    ws_base = base.replace("http", "ws", 1)
    H = lambda tok: {"Authorization": f"Bearer {tok}"}  # noqa: E731

    # two fictional patients
    pw = secrets.token_urlsafe(16)
    pa = s.post(f"{base}/patient/register-secure", json={"name": "E5 Fictional A", "password": pw}, timeout=10).json()
    pb = s.post(f"{base}/patient/register-secure", json={"name": "E5 Fictional B", "password": pw}, timeout=10).json()
    a_tok, a_id, b_id = pa["access_token"], pa["patient"]["id"], pb["patient"]["id"]
    doc = s.post(f"{base}/auth/login", data={"username": clinician, "password": clinician_password}, timeout=10)
    doc_tok = doc.json().get("access_token") if doc.ok else None

    print("\n[Person A]")
    # 1
    routes = [("GET", "/api/patients"), ("GET", f"/api/patients/{a_id}/sessions"), ("GET", "/patient/me"),
              ("POST", "/api/sync"), ("POST", "/api/ws-ticket"), ("POST", "/patient/me/ws-ticket"),
              ("GET", f"/api/patients/{a_id}/ai-live"), ("GET", "/api/audit-log")]
    bad = [f"{m} {p} -> {r.status_code}" for m, p in routes
           for r in [s.request(m, base + p, json={}, timeout=10)] if r.status_code != 401]
    check(1, "A", "Every data route needs a login", not bad, "; ".join(bad))

    # 2
    now = datetime.now(timezone.utc)
    fakes = {
        "wrong key": forge({"sub": str(a_id), "role": "patient", "exp": now + timedelta(minutes=5)}, "x" * 40),
        "patient as clinician": a_tok,
        "no signature": ".".join(a_tok.split(".")[:2]) + ".",
    }
    bad = []
    for label, tok in fakes.items():
        url = "/api/patients" if label == "patient as clinician" else "/patient/me"
        r = s.get(base + url, headers=H(tok), timeout=10)
        if r.status_code != 401:
            bad.append(f"{label} -> {r.status_code}")
    check(2, "A", "Forged and misused tokens are refused", not bad, "; ".join(bad))

    # 3
    r1 = s.get(f"{base}/patient/{b_id}/last-session", headers=H(a_tok), timeout=10)
    r2 = s.get(f"{base}/api/session-status/{b_id}", headers=H(a_tok), timeout=10)
    check(3, "A", "A patient cannot read another patient's data",
          r1.status_code in (403, 404) and r2.status_code in (403, 404), f"{r1.status_code}, {r2.status_code}")

    # 4
    legacy = [("POST", "/api/seed"), ("POST", "/api/live_frame"), ("POST", "/api/launch-session"),
              ("POST", "/patient/register"), ("POST", "/patient/login")]
    bad = [f"{p} -> {r.status_code}" for m, p in legacy
           for r in [s.request(m, base + p, json={}, timeout=10)] if r.status_code < 400 or r.status_code in (401, 422)]
    check(4, "A", "Old unauthenticated routes are gone", not bad, "; ".join(bad))

    print("\n[Person B]")
    # 5
    problems = []
    if doc_tok:
        r = s.post(f"{base}/api/ws-ticket", json={"patient_id": b_id}, headers=H(doc_tok), timeout=10)
        if r.status_code != 403:
            problems.append(f"unassigned clinician ticket -> {r.status_code}")
        r = s.get(f"{base}/api/patients/{b_id}/ai-live", headers=H(doc_tok), timeout=10)
        if r.status_code != 403:
            problems.append(f"unassigned clinician ai-live -> {r.status_code}")
    else:
        problems.append("clinician login failed: cannot test")
    t = s.post(f"{base}/patient/me/ws-ticket", headers=H(a_tok), timeout=10).json()["ticket"]
    other_room = asyncio.run(ws_close_code(f"{ws_base}/ws/live/{b_id}?ticket={t}"))
    if other_room == "open":
        problems.append("patient ticket opened another patient's room")
    t2 = s.post(f"{base}/patient/me/ws-ticket", headers=H(a_tok), timeout=10).json()["ticket"]
    first = asyncio.run(ws_close_code(f"{ws_base}/ws/live/{a_id}?ticket={t2}"))
    again = asyncio.run(ws_close_code(f"{ws_base}/ws/live/{a_id}?ticket={t2}"))
    if first != "open":
        problems.append(f"own room did not open ({first})")
    if again == "open":
        problems.append("ticket worked twice")
    check(5, "B", "Live channel: only the right people get in", not problems, "; ".join(problems))

    # 6
    r = s.get(f"{base}/api/patients", timeout=10)
    h = r.headers
    want = {"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
            "Cache-Control": "no-store"}
    missing = [k for k, v in want.items() if h.get(k) != v]
    if "frame-ancestors 'none'" not in h.get("Content-Security-Policy", ""):
        missing.append("Content-Security-Policy")
    if base.startswith("https://"):
        if "max-age" not in h.get("Strict-Transport-Security", ""):
            missing.append("Strict-Transport-Security")
        try:
            plain = requests.get(base.replace("https://", "http://", 1) + "/api/patients", allow_redirects=False, timeout=10)
            if plain.status_code not in (301, 302, 307, 308):
                missing.append(f"http not redirected ({plain.status_code})")
        except requests.RequestException:
            pass                                    # port 80 closed is also fine
    check(6, "B", "Security headers (and HTTPS when deployed)", not missing, ", ".join(missing))

    # 7
    evil = s.options(f"{base}/api/patients", headers={"Origin": "https://evil.example",
                                                       "Access-Control-Request-Method": "GET"}, timeout=10)
    ok = s.options(f"{base}/api/patients", headers={"Origin": origin, "Access-Control-Request-Method": "GET"}, timeout=10)
    leaked = evil.headers.get("access-control-allow-origin") in ("*", "https://evil.example")
    allowed = ok.headers.get("access-control-allow-origin") == origin
    check(7, "B", "CORS allows our site and no other", not leaked and allowed,
          f"evil allowed={leaked}, ours allowed={allowed}")

    # 8
    codes = [s.post(f"{base}/api/device/login", json={"device_token": secrets.token_hex(16)}, timeout=10).status_code
             for _ in range(12)]
    check(8, "B", "Repeated bad device logins are slowed down (429)", 429 in codes, f"codes {codes}")

    return results


def write(base):
    OUT.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    (OUT / "n10_security.json").write_text(json.dumps({"run_at": stamp, "server": base, "checks": results}, indent=2), encoding="utf-8")
    lines = [f"# N10 security checks (plan: E5)\n", f"Run {stamp} against `{base}` with scripts/security_check_live.py.\n",
             "| # | Owner | Check | Result | Detail |", "|---|---|---|---|---|"]
    for r in results:
        lines.append(f"| {r['check']} | {r['owner']} | {r['name']} | {'PASS' if r['passed'] else 'FAIL'} | {r['detail'] or ''} |")
    lines.append(f"\n{sum(r['passed'] for r in results)} of {len(results)} passed.\n")
    (OUT / "n10_security.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description="E5: security checks against a running server")
    ap.add_argument("--url")
    ap.add_argument("--local", action="store_true", help="start a temporary local server and test it")
    ap.add_argument("--origin", default=os.getenv("E5_ORIGIN", "http://localhost:5173"))
    ap.add_argument("--clinician", default=os.getenv("E5_CLINICIAN_ID", "DR001"))
    ap.add_argument("--clinician-password", default=os.getenv("E5_CLINICIAN_PASSWORD", ""))
    args = ap.parse_args()
    if args.local:
        os.environ.setdefault("CORS_ORIGINS", args.origin)
        os.environ["LIVE_LOG"] = "0"
        from experiments.e3_live_monitoring import start_local_server
        import tempfile
        base, pw, _srv = start_local_server(Path(tempfile.mkdtemp(prefix="e5-")))
        os.environ["RATE_LOGIN_PER_MIN"] = "1000"
        args.clinician, args.clinician_password = "DRE3", pw
    elif args.url:
        base = args.url.rstrip("/")
    else:
        ap.error("give --url or --local")
    run(base, args.origin, args.clinician, args.clinician_password)
    write(base)
    failed = [r for r in results if not r["passed"]]
    print(f"\n{len(results) - len(failed)} of {len(results)} checks passed.")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
