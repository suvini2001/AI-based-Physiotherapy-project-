"""
Network-layer evaluation for the paper (offline sync, idempotency, auth, chunk upload, payload size).

Run from the repository root, against PostgreSQL (the database the system uses):
    python backend/tests/network_eval.py --db-url postgresql://physio:PASSWORD@localhost:5432/physio
    python backend/tests/network_eval.py --db-url ... --sessions 500 --seed 7
(or set NETWORK_EVAL_DB_URL instead of --db-url). Without a URL it falls back to in-memory
SQLite, which is only a quick dry run: SQLite serialises all writes, so the concurrency
results (N1) mean nothing there.

Your data is never touched: the script uses the URL only to reach the server, creates a NEW
throwaway database (physio_neteval_<random>) next to yours, runs everything inside it and drops
it at the end. The user in the URL needs permission to create databases (the postgres image's
POSTGRES_USER has it). Fictional data only.
It talks to the real FastAPI routes (backend/sync.py) through the test client, so the numbers
describe the backend logic and the client retry policy, NOT real network speed (see 'Limits').
Outputs: results_network/network_results.md and results_network/*.csv
"""
import argparse
import csv
import hashlib
import json
import os
import random
import secrets
import statistics
import sys
import tempfile
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))   # must come first: the repo root also has a main.py

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["PATIENT_JWT_SECRET"] = secrets.token_urlsafe(48)
os.environ["CLINICIAN_JWT_SECRET"] = secrets.token_urlsafe(48)
os.environ["CLINICIAN_ID"] = "DRTEST"
from argon2 import PasswordHasher  # noqa: E402
PASSWORD = secrets.token_urlsafe(20)
os.environ["CLINICIAN_PASSWORD_HASH"] = PasswordHasher().hash(PASSWORD)
os.environ["UPLOAD_DIR"] = tempfile.mkdtemp(prefix="chunks_")

from fastapi.testclient import TestClient  # noqa: E402
from jose import jwt  # noqa: E402
from sqlalchemy import create_engine, func, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402
from sqlalchemy.pool import StaticPool  # noqa: E402

import main  # noqa: E402
from models import Base, Device, Session as SessionModel, Rep  # noqa: E402
from network.live_frame import encode_frame, decode_frame, FRAME_SIZE  # noqa: E402

OUT = ROOT / "results_network"
OUT.mkdir(exist_ok=True)


# ----------------------------------------------------------------------------- database
PG_ENGINE = None        # set by use_postgres(); None means SQLite dry run
DB_LABEL = "in-memory SQLite (dry run)"


def _pg_url(url):
    u = make_url(url)
    if u.drivername in ("postgresql", "postgres"):
        u = u.set(drivername="postgresql+psycopg2")   # psycopg2-binary is in requirements-web.txt
    if not u.drivername.startswith("postgresql"):
        sys.exit(f"--db-url must be a PostgreSQL URL, got {u.drivername}")
    return u


def use_postgres(url):
    """Create a throwaway database on the server in `url` and point every test at it."""
    global PG_ENGINE, DB_LABEL
    u = _pg_url(url)
    name = "physio_neteval_" + secrets.token_hex(4)
    admin = create_engine(u.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        version = c.execute(text("SHOW server_version")).scalar()
        c.execute(text(f'CREATE DATABASE "{name}"'))
    admin.dispose()
    PG_ENGINE = create_engine(u.set(database=name), pool_size=20, max_overflow=10)
    DB_LABEL = f"PostgreSQL {version} (throwaway database {name}, dropped afterwards)"
    return u, name


def drop_postgres(u, name):
    if PG_ENGINE is not None:
        PG_ENGINE.dispose()
    admin = create_engine(u.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    admin.dispose()


# ----------------------------------------------------------------------------- setup
def make_env(threaded=False):
    """Fresh database + client + one patient with one device.
    PostgreSQL: empty tables in the throwaway database, sessions configured as in
    backend/database.py (autoflush=False). SQLite dry run: threaded=True uses a temporary
    file with one connection per request (a shared in-memory connection is not thread-safe)."""
    if PG_ENGINE is not None:
        Base.metadata.drop_all(PG_ENGINE)
        Base.metadata.create_all(PG_ENGINE)
        factory = sessionmaker(bind=PG_ENGINE, autocommit=False, autoflush=False)

        def db_override():
            with factory() as db:
                yield db

        main.app.dependency_overrides[main.get_db] = db_override
        client = TestClient(main.app)
        client.factory = factory
        r = client.post("/patient/register-secure", json={"name": "Fictional Patient", "password": PASSWORD, "email": "patient@example.org"})
        assert r.status_code == 201, r.text
        pid = r.json()["patient"]["id"]
        return client, pid, new_device(client, pid)
    if threaded:
        engine = create_engine(f"sqlite:///{tempfile.mkdtemp(prefix='db_')}/t.db",
                               connect_args={"check_same_thread": False, "timeout": 30})
    else:
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False},
                               poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)

    def db_override():
        with factory() as db:
            yield db

    main.app.dependency_overrides[main.get_db] = db_override
    client = TestClient(main.app)
    client.factory = factory
    r = client.post("/patient/register-secure", json={"name": "Fictional Patient", "password": PASSWORD, "email": "patient@example.org"})
    assert r.status_code == 201, r.text
    pid = r.json()["patient"]["id"]
    token = new_device(client, pid)
    return client, pid, token


def new_device(client, pid, revoked=False):
    tok = secrets.token_hex(24)
    with client.factory() as db:
        db.add(Device(patient_id=pid, device_token=tok, label="test",
                      revoked_at=datetime.now(timezone.utc).replace(tzinfo=None) if revoked else None))
        db.commit()
    return tok


def login(client, device_token):
    r = client.post("/api/device/login", json={"device_token": device_token})
    return r


def auth(client, device_token):
    r = login(client, device_token)
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def make_session(n_reps=10, sid=None):
    return {
        "session_uuid": sid or str(uuid.uuid4()),
        "exercise": "elbow_flexion", "total_reps": n_reps,
        "mean_rom": 95.0, "mean_quality": 80.0,
        "date": datetime.now(timezone.utc).isoformat(),
        "reps": [{"rep_number": i + 1, "max_angle": 150.0, "min_angle": 55.0, "rom": 95.0,
                  "duration_s": 3.5, "quality_score": 80.0,
                  "faults": ["Trunk lean detected"] if i % 4 == 0 else []}
                 for i in range(n_reps)],
    }


def count_sessions(client):
    with client.factory() as db:
        return db.query(func.count(SessionModel.id)).scalar()


def count_reps(client):
    with client.factory() as db:
        return db.query(func.count(Rep.id)).scalar()


def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return (max(0.0, c - h) * 100, min(1.0, c + h) * 100)


def pct(k, n):
    lo, hi = wilson(k, n)
    return f"{100 * k / n:.1f}% ({k}/{n}; 95% CI {lo:.0f}-{hi:.0f})" if n else "-"


# ----------------------------------------------------------------------------- N1 idempotency
def n1_idempotency(sessions):
    rows = []
    for resends in (1, 2, 5, 10):
        client, _, tok = make_env()
        h = auth(client, tok)
        stored = dup = 0
        for _ in range(sessions):
            s = make_session()
            for _ in range(resends):
                r = client.post("/api/sync", json={"sessions": [s]}, headers=h)
                assert r.status_code == 200, r.text
                st = r.json()["results"][0]["status"]
                stored += st == "stored"
                dup += st == "duplicate"
        rows.append(dict(test=f"sequential, each session sent {resends}x", sessions=sessions,
                         posts=sessions * resends, rows_in_db=count_sessions(client),
                         reps_in_db=count_reps(client), stored=stored, duplicate=dup,
                         correct=count_sessions(client) == sessions))
    # concurrent resend of the SAME uuid from several threads
    client, _, tok = make_env(threaded=True)
    h = auth(client, tok)
    trials, threads_n = max(20, sessions // 5), 8
    ok = 0
    for _ in range(trials):
        s = make_session()
        before = count_sessions(client)
        res = []

        def go():
            r = client.post("/api/sync", json={"sessions": [s]}, headers=h)
            res.append(r.status_code)

        ts = [threading.Thread(target=go) for _ in range(threads_n)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        ok += (count_sessions(client) - before == 1) and all(c == 200 for c in res)
    rows.append(dict(test=f"concurrent, {threads_n} threads, same session_uuid", sessions=trials,
                     posts=trials * threads_n, rows_in_db=count_sessions(client),
                     reps_in_db=count_reps(client), stored=ok, duplicate="-", correct=ok == trials))

    # concurrent BATCHES: each thread sends [its own new session, one shared session].
    # The shared one makes the threads race on the unique session_uuid; the check is that
    # losing that race never removes the thread's own session, which the server already
    # reported as "stored". (Only meaningful on PostgreSQL; SQLite serialises writes.)
    client, _, tok = make_env(threaded=True)
    h = auth(client, tok)
    reported = lost = shared_ok = 0
    for _ in range(trials):
        shared = make_session()
        own = [make_session() for _ in range(threads_n)]
        out = [None] * threads_n

        def go_batch(i):
            r = client.post("/api/sync", json={"sessions": [own[i], shared]}, headers=h)
            out[i] = r.json()["results"] if r.status_code == 200 else []

        ts = [threading.Thread(target=go_batch, args=(i,)) for i in range(threads_n)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        with client.factory() as db:
            have = {u for (u,) in db.query(SessionModel.session_uuid)}
        for i in range(threads_n):
            if out[i] and out[i][0]["status"] == "stored":
                reported += 1
                lost += own[i]["session_uuid"] not in have
        shared_ok += shared["session_uuid"] in have and \
            sum(o[1]["status"] == "stored" for o in out if len(o) > 1) == 1
    rows.append(dict(test=f"concurrent batches, {threads_n} threads, [own, shared] each",
                     sessions=trials * (threads_n + 1), posts=trials * threads_n,
                     rows_in_db=count_sessions(client), reps_in_db=count_reps(client),
                     stored=reported, duplicate=f"lost after 'stored': {lost}",
                     correct=lost == 0 and shared_ok == trials
                     and count_sessions(client) == trials * (threads_n + 1)))
    return rows


# ----------------------------------------------------------------------------- N2 offline + faults
class FlakyLink:
    """Wraps the client. With probability p an attempt fails.
    Half the failures happen BEFORE the server sees the request (lost request),
    half AFTER the server stored it (lost response): the case that makes duplicates."""

    def __init__(self, client, headers, p, rng):
        self.c, self.h, self.p, self.rng = client, headers, p, rng
        self.attempts = 0

    def send(self, session):
        self.attempts += 1
        if self.rng.random() < self.p:
            if self.rng.random() < 0.5:
                return None                                   # request lost
            self.c.post("/api/sync", json={"sessions": [session]}, headers=self.h)
            return None                                       # stored, response lost
        r = self.c.post("/api/sync", json={"sessions": [session]}, headers=self.h)
        return r.json()["results"][0]["status"] if r.status_code == 200 else None


def deliver(link, queue, max_attempts, fresh_uuid_each_try):
    """Queue semantics of session_packager: keep until confirmed, retry up to max_attempts."""
    delivered, remaining = 0, []
    for s in queue:
        ok = False
        for _ in range(max_attempts):
            payload = dict(s)
            if fresh_uuid_each_try:                           # baseline: no idempotency key
                payload["session_uuid"] = str(uuid.uuid4())
            if link.send(payload) in ("stored", "duplicate"):
                ok = True
                break
        delivered += ok
        if not ok:
            remaining.append(s)
    return delivered, remaining


def n2_faults(sessions, seed):
    rows = []
    for p in (0.0, 0.1, 0.3, 0.5):
        for mode in ("idempotent (session_uuid kept)", "baseline (new id per try)"):
            rng = random.Random(seed)
            client, _, tok = make_env()
            h = auth(client, tok)
            link = FlakyLink(client, h, p, rng)
            q = [make_session() for _ in range(sessions)]
            fresh = mode.startswith("baseline")
            delivered, remaining = deliver(link, q, max_attempts=5, fresh_uuid_each_try=fresh)
            # second flush for whatever is still queued (client came back online)
            d2, remaining = deliver(link, remaining, max_attempts=5, fresh_uuid_each_try=fresh)
            delivered += d2
            n_db = count_sessions(client)
            rows.append(dict(loss_rate=p, mode=mode, queued=sessions, delivered=delivered,
                             lost=len(remaining), rows_in_db=n_db,
                             duplicates=max(0, n_db - delivered) if not fresh else n_db - sessions + len(remaining),
                             attempts_per_session=round(link.attempts / sessions, 2)))
    return rows


def n2b_offline_batch(sessions):
    """Backend down for the whole session block, then one flush of everything."""
    client, _, tok = make_env()
    h = auth(client, tok)
    q = [make_session(n_reps=random.Random(i).choice([5, 10, 20])) for i in range(sessions)]
    t0 = time.perf_counter()
    r = client.post("/api/sync", json={"sessions": q}, headers=h)
    dt = time.perf_counter() - t0
    res = r.json()["results"]
    stored = sum(x["status"] == "stored" for x in res)
    r2 = client.post("/api/sync", json={"sessions": q}, headers=h)          # flush again
    dup = sum(x["status"] == "duplicate" for x in r2.json()["results"])
    return dict(queued=sessions, stored_first_flush=stored, duplicate_second_flush=dup,
                rows_in_db=count_sessions(client), flush_seconds=round(dt, 3))


# ----------------------------------------------------------------------------- N3 auth
def n3_auth():
    client, pid, tok = make_env()
    good = auth(client, tok)
    secret = os.environ["PATIENT_JWT_SECRET"]
    now = datetime.now(timezone.utc)
    expired = jwt.encode({"sub": str(pid), "role": "patient", "exp": now - timedelta(minutes=1)}, secret, "HS256")
    wrong_role = jwt.encode({"sub": str(pid), "role": "clinician", "exp": now + timedelta(minutes=5)}, secret, "HS256")
    bad_sig = jwt.encode({"sub": str(pid), "role": "patient", "exp": now + timedelta(minutes=5)},
                         secrets.token_urlsafe(48), "HS256")
    revoked_tok = new_device(client, pid, revoked=True)
    body = {"sessions": [make_session()]}
    cases = [
        ("valid device token -> login", login(client, tok).status_code, 200),
        ("unknown device token -> login", login(client, "nope" * 8).status_code, 401),
        ("revoked device token -> login", login(client, revoked_tok).status_code, 401),
        ("sync with valid access token", client.post("/api/sync", json=body, headers=good).status_code, 200),
        ("sync with no token", client.post("/api/sync", json=body).status_code, 401),
        ("sync with expired token", client.post("/api/sync", json=body, headers={"Authorization": f"Bearer {expired}"}).status_code, 401),
        ("sync with wrong role", client.post("/api/sync", json=body, headers={"Authorization": f"Bearer {wrong_role}"}).status_code, 401),
        ("sync with wrong signature", client.post("/api/sync", json=body, headers={"Authorization": f"Bearer {bad_sig}"}).status_code, 401),
        ("sync with garbage token", client.post("/api/sync", json=body, headers={"Authorization": "Bearer abc.def.ghi"}).status_code, 401),
    ]
    # token, not payload, decides the owner
    other = client.post("/patient/register-secure", json={"name": "Other", "password": PASSWORD, "email": "other@example.org"}).json()["patient"]["id"]
    s = make_session()
    s["patient_id"] = other
    client.post("/api/sync", json={"sessions": [s]}, headers=good)
    with client.factory() as db:
        owner = db.query(SessionModel.patient_id).filter(SessionModel.session_uuid == s["session_uuid"]).scalar()
    cases.append(("payload claims another patient_id -> stored under token owner", int(owner == pid), 1))
    # revoke after use
    t2 = new_device(client, pid)
    assert login(client, t2).status_code == 200
    with client.factory() as db:
        d = db.query(Device).filter(Device.device_token == t2).first()
        d.revoked_at = datetime.now(timezone.utc).replace(tzinfo=None)
        db.commit()
    cases.append(("device revoked after earlier login -> login", login(client, t2).status_code, 401))
    return [dict(test=a, got=b, expected=c, passed=b == c) for a, b, c in cases]


# ----------------------------------------------------------------------------- N4 chunk upload
def n4_chunks(trials, seed):
    rng = random.Random(seed)
    client, _, tok = make_env()
    h = auth(client, tok)
    rows = []

    def make_blob(n):
        return bytes(rng.getrandbits(8) for _ in range(n))

    def upload(blob, chunk, drop=(), corrupt=()):
        uid = "u" + secrets.token_hex(6)
        parts = [blob[i:i + chunk] for i in range(0, len(blob), chunk)]
        for i, p in enumerate(parts):
            if i in drop:
                continue
            if i in corrupt:
                p = bytes([p[0] ^ 0xFF]) + p[1:]
            client.put(f"/api/upload/{uid}/chunk/{i}", content=p, headers=h)
        return uid, parts

    def complete(uid, parts, blob):
        return client.post(f"/api/upload/{uid}/complete", headers=h,
                           json={"total_chunks": len(parts), "sha256": hashlib.sha256(blob).hexdigest()})

    scen = {"intact": 0, "missing chunk -> rejected (409)": 0, "corrupted chunk -> rejected (400)": 0,
            "dropped then resumed -> accepted": 0}
    for _ in range(trials):
        blob = make_blob(rng.choice([20_000, 60_000, 100_000]))
        chunk = 8192
        uid, parts = upload(blob, chunk)
        scen["intact"] += complete(uid, parts, blob).status_code == 200
        uid, parts = upload(blob, chunk, drop={len(parts) // 2})
        scen["missing chunk -> rejected (409)"] += complete(uid, parts, blob).status_code == 409
        uid, parts = upload(blob, chunk, corrupt={1})
        scen["corrupted chunk -> rejected (400)"] += complete(uid, parts, blob).status_code == 400
        drop = {1, len(parts) - 1}
        uid, parts = upload(blob, chunk, drop=drop)
        have = client.get(f"/api/upload/{uid}/status", headers=h).json()["received"]
        for i in range(len(parts)):                       # resume: send only what status says is missing
            if i not in have:
                client.put(f"/api/upload/{uid}/chunk/{i}", content=parts[i], headers=h)
        scen["dropped then resumed -> accepted"] += complete(uid, parts, blob).status_code == 200
    for k, v in scen.items():
        rows.append(dict(scenario=k, trials=trials, as_expected=v, rate=pct(v, trials)))
    return rows


# ----------------------------------------------------------------------------- N5 payload + latency
def n5_payload_latency(reps_per_size=60):
    client, _, tok = make_env()
    h = auth(client, tok)
    rows = []
    for n_reps in (5, 10, 20, 50):
        lat, size = [], 0
        for _ in range(reps_per_size):
            s = make_session(n_reps)
            body = json.dumps({"sessions": [s]})
            size = len(body.encode())
            t0 = time.perf_counter()
            r = client.post("/api/sync", content=body, headers={**h, "Content-Type": "application/json"})
            lat.append((time.perf_counter() - t0) * 1000)
            assert r.status_code == 200
        lat.sort()
        rows.append(dict(reps_in_session=n_reps, json_bytes=size,
                         median_ms=round(statistics.median(lat), 1),
                         p95_ms=round(lat[int(0.95 * len(lat)) - 1], 1)))
    return rows


def n6_live_frame(n=20000):
    rng = random.Random(0)
    ok = 0
    t0 = time.perf_counter()
    for i in range(n):
        ts, ang = rng.uniform(0, 600), rng.uniform(0, 180)
        state = rng.choice(["READY", "CALIB", "COUNT"])
        rep = rng.randrange(0, 60)
        fault = rng.choice([None, "elbow_too_low", "body_sway", "incomplete_rom"])
        d = decode_frame(encode_frame(ts, ang, state, rep, fault))
        ok += (abs(d["timestamp"] - ts) < 0.01 and abs(d["joint_angle"] - ang) < 0.01
               and d["state"] == state and d["rep_count"] == rep and d["fault"] == fault)
    dt = time.perf_counter() - t0
    sample = {"timestamp": 123.45, "joint_angle": 97.3, "state": "COUNT", "rep_count": 4,
              "fault": None, "patient_id": 1}
    json_bytes = len(json.dumps(sample).encode())
    bad = 0
    for blob in (b"", b"\x00" * 5, bytes([9]) + b"\x00" * 19):
        try:
            decode_frame(blob)
        except ValueError:
            bad += 1
    jpeg_bytes = None
    bj = ROOT / "backend" / "tests" / "fixtures" / "blank.jpg"
    if bj.exists():
        jpeg_bytes = bj.stat().st_size
    return dict(frames=n, roundtrip_ok=ok, encode_decode_us=round(dt / n * 1e6, 1),
                binary_bytes=FRAME_SIZE, json_bytes=json_bytes,
                saving_vs_json=f"{100 * (1 - FRAME_SIZE / json_bytes):.0f}%",
                malformed_rejected=f"{bad}/3", blank_jpeg_bytes=jpeg_bytes,
                bandwidth_10fps_bytes_per_s=FRAME_SIZE * 10)


# ----------------------------------------------------------------------------- report
def write_csv(name, rows):
    if not rows:
        return
    with open(OUT / name, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def md_table(rows):
    if not rows:
        return ""
    cols = list(rows[0].keys())
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for r in rows:
        out.append("| " + " | ".join(str(r[c]) for c in cols) + " |")
    return "\n".join(out)


def main_():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sessions", type=int, default=200)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--db-url", default=os.getenv("NETWORK_EVAL_DB_URL"),
                    help="PostgreSQL server URL; a throwaway database is created on it")
    a = ap.parse_args()
    pg = use_postgres(a.db_url) if a.db_url else None
    if pg is None:
        print("WARNING: no --db-url given; dry run on SQLite. Concurrency results are not valid.")
    try:
        run(a)
    finally:
        if pg is not None:
            drop_postgres(*pg)


def run(a):
    t0 = time.time()

    n1 = n1_idempotency(a.sessions)
    n2 = n2_faults(a.sessions, a.seed)
    n2b = n2b_offline_batch(a.sessions)
    n3 = n3_auth()
    n4 = n4_chunks(max(20, a.sessions // 5), a.seed)
    n5 = n5_payload_latency()
    n6 = n6_live_frame()

    for name, rows in (("n1_idempotency.csv", n1), ("n2_fault_injection.csv", n2),
                       ("n3_auth.csv", n3), ("n4_chunk_upload.csv", n4), ("n5_latency.csv", n5)):
        write_csv(name, rows)

    md = [f"# Network-layer evaluation\n",
          f"Run: {datetime.now().isoformat(timespec='seconds')}, sessions={a.sessions}, seed={a.seed}, "
          f"runtime {time.time() - t0:.0f} s. Database: {DB_LABEL}. "
          f"Fictional data, real routes of backend/sync.py.\n",
          "## N1 Idempotent sync (same session sent repeatedly)\n", md_table(n1),
          "\n`correct` = exactly one database row per session. Concurrent row = 8 threads post the same session_uuid at once. "
          "Concurrent-batches row = 8 threads each post [own new session, shared session] at once; "
          "`correct` also requires that no session reported 'stored' is missing from the database.\n",
          "## N2 Offline queue under link failure\n",
          "Half the failures lose the request, half lose the response after the server stored the session. "
          "Client keeps the session until confirmed, 5 attempts per flush, two flushes. "
          "The baseline generates a new id on every try (no idempotency key).\n", md_table(n2),
          "\n## N2b One flush after a long outage\n", md_table([n2b]),
          "\n## N3 Authentication and authorisation\n", md_table(n3),
          f"\nPassed {sum(r['passed'] for r in n3)}/{len(n3)}.\n",
          "## N4 Chunked upload with sha256\n", md_table(n4),
          "\n## N5 Request size and server-side processing time (no network)\n", md_table(n5),
          "\n## N6 Live frame format\n", md_table([n6]),
          "\n## Limits (state these in the paper)\n",
          "- Latency is backend processing only (in-process client, database on the same machine). "
          "It is not internet latency; "
          "measure that separately with a deployed server if you claim it.\n"
          "- Link failures are simulated, with request-loss and response-loss in equal share.\n"
          "- The device client logic here mirrors session_packager's queue rules and calls /api/sync; "
          "the shipped session_packager.py still posts to /api/sessions, which the backend now disables.\n"]
    (OUT / "network_results.md").write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md))
    print(f"\nWritten to {OUT}")


if __name__ == "__main__":
    main_()