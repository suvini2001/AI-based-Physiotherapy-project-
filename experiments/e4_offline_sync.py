"""
experiments/e4_offline_sync.py

E4 - Offline sync experiment (plan gate: 20 sessions, 5 duplicate uploads,
a killed upload and an expired token give 0 lost and 0 duplicates).

What it does, against a RUNNING server, through the real laptop uploader
(session_packager.py) and the real routes /api/device/login and /api/sync:

  1. 5 sessions are sent while the server is online.
  2. 15 sessions are written to an offline queue (no connection).
  3. 5 of those are queued a second time (duplicate uploads).
  4. 3 uploads are "killed": the server stores the session, but the reply
     is lost, so the laptop does not know and sends it again.
  5. The laptop's access pass is replaced by an expired one.
  6. The queue is flushed (connection is back).
  7. Check: all 20 sessions are on the server, once each, and the queue is empty.

Setup (once):
  python scripts/create_device.py <patient_id> "E4 laptop"      -> DEVICE_TOKEN
Run:
  $env:DEVICE_TOKEN="<token>"
  $env:API_BASE="http://localhost:8000"            (default)
  # optional, lets the check also count rows through the doctor API:
  $env:E4_PHYSIO_ID="DR001"; $env:E4_PHYSIO_PASSWORD="<doctor password>"
  python experiments/e4_offline_sync.py run
  python experiments/e4_offline_sync.py report

It uses its own queue file (experiments/e4_queue.json), never your real
offline_queue.json. It adds 20 fictional sessions for the device's patient.
"""
import datetime
import json
import os
import statistics
import sys
import time
import uuid
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import session_packager as sp  # noqa: E402

API_BASE = os.environ.get("API_BASE", "http://localhost:8000")
RESULTS_FILE = ROOT / "experiments" / "e4_results.json"
QUEUE_FILE = ROOT / "experiments" / "e4_queue.json"

N_ONLINE, N_OFFLINE, N_DUPLICATES, N_KILLED = 5, 15, 5, 3


def make_session(session_uuid, rep_count=8, mean_rom=85.0):
    return {
        "session_uuid": session_uuid,
        "exercise": "elbow_flexion",
        "total_reps": rep_count,
        "date": datetime.date.today().isoformat(),
        "summary": {"mean_rom": mean_rom},
        "reps": [
            {"rep_number": i + 1, "max_angle": mean_rom + 5, "min_angle": 10.0,
             "rom": mean_rom - 5, "duration_s": round(1.5 + i * 0.1, 2),
             "quality_score": 0.85, "faults": []}
            for i in range(rep_count)
        ],
    }


def server_count(patient_id):
    """Rows for this patient, through the doctor API. None if not configured."""
    pid = os.environ.get("E4_PHYSIO_ID")
    pw = os.environ.get("E4_PHYSIO_PASSWORD")
    if not (pid and pw):
        return None
    try:
        r = requests.post(f"{API_BASE}/auth/login",
                          data={"username": pid, "password": pw}, timeout=5)
        if r.status_code != 200:
            return None
        token = r.json()["access_token"]
        r = requests.get(f"{API_BASE}/api/patients/{patient_id}/sessions",
                         headers={"Authorization": f"Bearer {token}"}, timeout=5)
        return len(r.json()) if r.status_code == 200 else None
    except Exception:
        return None


def replay_all(uuids):
    """Send every unique session again. The server must say 'duplicate' for all."""
    token = sp._get_access_token(force=True)
    body = {"sessions": [sp._to_sync_session(make_session(u)) for u in uuids]}
    r = requests.post(f"{API_BASE}/api/sync", json=body,
                      headers={"Authorization": f"Bearer {token}"}, timeout=30)
    r.raise_for_status()
    statuses = [x["status"] for x in r.json()["results"]]
    return statuses.count("duplicate"), statuses.count("stored")


def run_experiment():
    print("\n" + "=" * 58)
    print("  E4 - Offline sync experiment")
    print("=" * 58)

    if not sp.DEVICE_TOKEN:
        print("\nDEVICE_TOKEN is not set. Run scripts/create_device.py first.")
        return False

    sp.API_BASE = API_BASE
    sp.QUEUE_PATH = str(QUEUE_FILE)
    sp._INITIAL_DELAY = 0.2           # keep the experiment short; set 2 for real back-off
    sp._reset_auth()
    if QUEUE_FILE.exists():
        QUEUE_FILE.unlink()

    token = sp._get_access_token(force=True)
    if token is None:
        print(f"\nCannot log in at {API_BASE}. Is the server running and the key valid?")
        return False
    me = requests.post(f"{API_BASE}/api/device/login",
                       json={"device_token": sp.DEVICE_TOKEN}, timeout=5).json()
    patient_id = me["patient_id"]

    res = {
        "started_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "api_base": API_BASE, "patient_id": patient_id,
        "unique_sessions": N_ONLINE + N_OFFLINE,
        "sent_online": 0, "queued_offline": N_OFFLINE,
        "duplicate_uploads": N_DUPLICATES, "killed_uploads": N_KILLED,
        "expired_token_used": True,
        "upload_times_ms": [],
    }

    before = server_count(patient_id)
    print(f"\nPatient {patient_id}. Rows on server before: {before if before is not None else 'not checked'}")

    # 1. online
    print(f"\n[1] {N_ONLINE} sessions while ONLINE")
    online = [str(uuid.uuid4()) for _ in range(N_ONLINE)]
    for i, u in enumerate(online):
        t0 = time.perf_counter()
        ok = sp._try_send(make_session(u, 10, 85.0 + i))
        ms = round((time.perf_counter() - t0) * 1000, 1)
        res["upload_times_ms"].append(ms)
        res["sent_online"] += int(ok)
        print(f"    {i + 1}/{N_ONLINE}  {'OK' if ok else 'FAILED'}  {ms} ms")

    # 2 + 3. offline queue and duplicates
    print(f"\n[2] {N_OFFLINE} sessions queued OFFLINE, [3] {N_DUPLICATES} queued twice")
    offline = [str(uuid.uuid4()) for _ in range(N_OFFLINE)]
    for i, u in enumerate(offline):
        sp._enqueue(make_session(u, 8, 80.0 + i * 0.5))
    for u in offline[:N_DUPLICATES]:
        sp._enqueue(make_session(u, 8, 99.0))
    print(f"    queue holds {len(sp._load_queue())} entries")

    # 4. killed uploads: the server stores the session but the reply is lost
    killed = set(offline[N_DUPLICATES:N_DUPLICATES + N_KILLED])
    already_killed = set()
    real_post = requests.post

    def flaky_post(url, json=None, **kw):
        response = real_post(url, json=json, **kw)
        if url.endswith("/api/sync"):
            u = json["sessions"][0]["session_uuid"]
            if u in killed and u not in already_killed:
                already_killed.add(u)
                raise requests.exceptions.ConnectionError("reply lost (simulated)")
        return response

    # 5. expired token: the laptop believes this pass is still good
    sp._access["token"] = "expired.token.value"
    sp._access["expires_at"] = time.time() + 3600

    # 6. flush
    print("\n[4] reply lost for 3 uploads, [5] expired access pass, [6] flushing ...")
    sp.requests.post = flaky_post
    try:
        t0 = time.perf_counter()
        sp.flush_queue()
        res["flush_time_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    finally:
        sp.requests.post = real_post
    res["replies_lost"] = len(already_killed)

    # 7. verify
    print("\n[7] Checking the server ...")
    remaining = sp._load_queue()
    unique = online + offline
    present, missing = replay_all(unique)
    lost = len(unique) - present
    after = server_count(patient_id)
    new_rows = (after - before) if (after is not None and before is not None) else None
    duplicated = (new_rows - len(unique)) if new_rows is not None else None

    res.update({
        "rows_before": before, "rows_after": after, "new_rows": new_rows,
        "found_on_server": present, "lost": lost,
        "duplicates_on_server": duplicated,
        "queue_remaining": len(remaining),
    })
    ms = res["upload_times_ms"]
    if ms:
        res["mean_upload_ms"] = round(statistics.mean(ms), 1)
        res["median_upload_ms"] = round(statistics.median(ms), 1)
        res["max_upload_ms"] = max(ms)

    notes = []
    if lost:
        notes.append(f"LOST: {lost} session(s) not on server")
    if remaining:
        notes.append(f"Queue not empty: {len(remaining)} left")
    if duplicated:
        notes.append(f"DUPLICATES on server: {duplicated}")
    if new_rows is None:
        notes.append("Row count not checked (set E4_PHYSIO_ID / E4_PHYSIO_PASSWORD); "
                     "uniqueness is still enforced by the database on session_uuid.")
    res["notes"] = notes
    res["passed"] = (lost == 0 and not remaining and not duplicated and missing == 0)

    RESULTS_FILE.write_text(json.dumps(res, indent=2))

    print("\n" + "=" * 58)
    print(f"  E4 result: {'PASSED' if res['passed'] else 'FAILED'}")
    print(f"  Unique sessions     : {len(unique)}")
    print(f"  Found on server     : {present}   lost: {lost}")
    print(f"  Duplicate uploads   : {N_DUPLICATES}   replies lost: {res['replies_lost']}")
    print(f"  Duplicates on server: {duplicated if duplicated is not None else 'not checked'}")
    print(f"  Queue after flush   : {len(remaining)}")
    print(f"  Flush time          : {res['flush_time_ms']} ms")
    for n in notes:
        print(f"  Note: {n}")
    print(f"  Saved to {RESULTS_FILE}")
    print("=" * 58 + "\n")
    return res["passed"]


def print_report():
    if not RESULTS_FILE.exists():
        print("No results found. Run the experiment first.")
        return
    r = json.loads(RESULTS_FILE.read_text())
    print("\n" + "=" * 58)
    print("  E4 - Offline sync results")
    print("=" * 58)
    for k in ("started_at", "passed", "unique_sessions", "found_on_server", "lost",
              "duplicate_uploads", "killed_uploads", "replies_lost",
              "duplicates_on_server", "queue_remaining", "flush_time_ms",
              "mean_upload_ms", "median_upload_ms", "max_upload_ms"):
        print(f"  {k:22}: {r.get(k)}")
    for n in r.get("notes", []):
        print(f"  Note: {n}")
    print("=" * 58 + "\n")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "run"
    if cmd == "run":
        sys.exit(0 if run_experiment() else 1)
    elif cmd == "report":
        print_report()
    else:
        print(f"Unknown command: {cmd}")
        sys.exit(1)
