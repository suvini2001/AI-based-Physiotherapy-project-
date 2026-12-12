"""
experiments/n9_sync_slow_link.py — N9: offline queue drain over slow and unreliable links.

E4 / N2 showed that nothing is lost or duplicated, but over 127.0.0.1. This asks
the question the paper's setting needs: after an outage, when the patient's
laptop comes back on a slow or flaky mobile link, how long does it take to
upload the queue, how many tries does it need, and is anything lost or stored
twice?

It drives the REAL laptop uploader (session_packager.py: device login, /api/sync,
its 5 s timeout and 2-4-8 s back-off) against a real local server, through the
same shaping proxy as N7 (delay, jitter, bandwidth cap, stalls). The "flaky"
profile stalls the link for 5 s every 20 s, so some uploads time out after the
server already stored them: the retry must come back "duplicate", not a second row.

Run:  python experiments/n9_sync_slow_link.py                      # 20 sessions per profile
      python experiments/n9_sync_slow_link.py --sessions 50 --profiles 3g 256k flaky
Against a deployed server (field runs, on a laptop tethered to a phone):
      DEVICE_TOKEN=... python experiments/n9_sync_slow_link.py --url https://your.server --label dialog-4g
Writes results_network/n9_sync.md, .csv and .json.
"""
import argparse
import asyncio
import csv
import datetime as dt
import json
import os
import secrets
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments"))
OUT = ROOT / "results_network"

from e3_live_monitoring import PROFILES, Shaper, accounts, start_local_server, start_proxy  # noqa: E402


def make_session(n, reps=10):
    """One finished session in the shape demo_cv.save_session -> post_session queues."""
    return {
        "exercise": "elbow_flexion", "total_reps": reps, "mean_rom": 95.0 + n % 7, "mean_quality": 80.0,
        "date": (dt.date.today() - dt.timedelta(days=n % 14)).isoformat(),
        "reps": [{"rep_number": i + 1, "max_angle": 150.0, "min_angle": 55.0, "rom": 95.0,
                  "duration_s": 3.0, "quality_score": 82.0,
                  "faults": [{"fault_text": "elbow_too_low"}] if i == 3 else []} for i in range(reps)],
    }


class Counter:
    """Wraps requests.post inside session_packager to count tries and outcomes."""
    def __init__(self, requests_mod):
        self.r = requests_mod
        self.exceptions = requests_mod.exceptions
        self.sync_posts = self.logins = self.timeouts = self.conn_errors = 0
        self.stored = self.duplicate = 0
        self.post_times = []

    def post(self, url, **kw):
        sync = url.endswith("/api/sync")
        if sync:
            self.sync_posts += 1
        elif url.endswith("/api/device/login"):
            self.logins += 1
        t0 = time.perf_counter()
        try:
            resp = self.r.post(url, **kw)
        except self.r.exceptions.Timeout:
            self.timeouts += 1
            raise
        except self.r.exceptions.ConnectionError:
            self.conn_errors += 1
            raise
        if sync and resp.status_code == 200:
            self.post_times.append((time.perf_counter() - t0) * 1000)
            for res in resp.json().get("results", []):
                self.stored += res.get("status") == "stored"
                self.duplicate += res.get("status") == "duplicate"
        return resp


def run_one(packager, api_base, device_token, n_sessions, reps, max_flushes, retry_scale):
    workdir = Path(tempfile.mkdtemp(prefix="n9-q-"))
    old_cwd = os.getcwd()
    os.chdir(workdir)                                 # queue + rejected files live here
    try:
        packager.API_BASE = api_base
        packager.DEVICE_TOKEN = device_token
        packager.QUEUE_PATH = str(workdir / "offline_queue.json")
        packager._INITIAL_DELAY = max(0.05, 2 * retry_scale)
        packager._MAX_DELAY = max(0.1, 60 * retry_scale)
        packager._reset_auth()
        import requests
        counter = Counter(requests)
        packager.requests = counter
        uuids = []
        for n in range(n_sessions):                   # the outage: everything goes to the queue
            s = make_session(n, reps)
            packager._enqueue(s)
            uuids.append(packager._load_queue()[-1]["session_uuid"])
        t0 = time.perf_counter()
        flushes = 0
        while packager._load_queue() and flushes < max_flushes:
            flushes += 1
            packager.flush_queue()
        drain_s = time.perf_counter() - t0
        remaining = len(packager._load_queue())
        rejected = workdir / "rejected_queue.json"
        n_rejected = len(json.loads(rejected.read_text(encoding="utf-8"))) if rejected.exists() else 0
        packager.requests = requests
        return uuids, counter, drain_s, flushes, remaining, n_rejected
    finally:
        os.chdir(old_cwd)


def verify_local(uuids):
    """Count rows per session_uuid straight from the local server's database."""
    from database import SessionLocal
    from models import Session as SessionModel
    with SessionLocal() as db:
        rows = db.query(SessionModel.session_uuid).filter(SessionModel.session_uuid.in_(uuids)).all()
    counts = {}
    for (u,) in rows:
        counts[u] = counts.get(u, 0) + 1
    lost = sum(1 for u in uuids if u not in counts)
    dups = sum(c - 1 for c in counts.values() if c > 1)
    return lost, dups


def verify_remote(packager, uuids):
    """Deployed server: re-send each uuid; every answer must be 'duplicate' (it is there)."""
    import requests
    token = packager._get_access_token(force=True)
    missing = 0
    for u in uuids:
        body = {"sessions": [packager._to_sync_session({**make_session(0), "session_uuid": u})]}
        r = requests.post(f"{packager.API_BASE}/api/sync", json=body,
                          headers={"Authorization": f"Bearer {token}"}, timeout=30)
        if r.status_code != 200 or r.json()["results"][0]["status"] != "duplicate":
            missing += 1
    return missing, None   # duplicates cannot be counted from outside; the unique index forbids them


def pct(v, q):
    v = sorted(v)
    return round(v[min(len(v) - 1, int(round(q * (len(v) - 1))))], 1) if v else ""


def main():
    ap = argparse.ArgumentParser(description="N9: offline queue drain over slow links")
    ap.add_argument("--profiles", nargs="+", default=["lan", "3g", "256k", "64k", "flaky", "outage"], choices=list(PROFILES))
    ap.add_argument("--sessions", type=int, default=20)
    ap.add_argument("--reps", type=int, default=10)
    ap.add_argument("--max-flushes", type=int, default=5, help="the app flushes on start and on each new session")
    ap.add_argument("--retry-scale", type=float, default=1.0, help="1 = the real 2 s ... 60 s back-off")
    ap.add_argument("--url", help="deployed server (needs DEVICE_TOKEN)")
    ap.add_argument("--label")
    args = ap.parse_args()

    import session_packager as packager

    if args.url:
        base = args.url.rstrip("/")
        token = os.environ["DEVICE_TOKEN"]
        targets = [("none", base)]
    else:
        base, pw, _srv = start_local_server(Path(tempfile.mkdtemp(prefix="n9-")))
        _p_tok, pid, _c = accounts(base, pw)
        from database import SessionLocal
        from models import Device
        token = "n9-" + secrets.token_urlsafe(24)
        with SessionLocal() as db:
            db.add(Device(patient_id=pid, device_token=token, label="N9 experiment"))
            db.commit()
        targets = [(p, None) for p in args.profiles]

    loop = asyncio.new_event_loop()
    threading.Thread(target=loop.run_forever, daemon=True).start()
    host, port = base.split("//")[1].split(":")[0], int(base.rsplit(":", 1)[1]) if not args.url else None

    rows = []
    for name, url in targets:
        shaper = None
        if url is None:
            shaper = Shaper(**PROFILES[name])
            server, pport = asyncio.run_coroutine_threadsafe(start_proxy(host, port, shaper), loop).result()
            api = f"http://127.0.0.1:{pport}"
        else:
            api = url
        uuids, c, drain_s, flushes, remaining, n_rej = run_one(
            packager, api, token, args.sessions, args.reps, args.max_flushes, args.retry_scale)
        if shaper:
            loop.call_soon_threadsafe(server.close)
            lost, dups = verify_local(uuids)
        else:
            lost, dups = verify_remote(packager, uuids)
        prof = PROFILES[name]
        row = {
            "label": args.label or name, "profile": name, "sessions": args.sessions, "reps_per_session": args.reps,
            "delay_ms": prof["delay_ms"], "kbps": prof["kbps"] or "",
            "stall": f"{prof['stall'][1]}s every {prof['stall'][0]}s" if prof["stall"] else "",
            "drain_s": round(drain_s, 2), "s_per_session": round(drain_s / args.sessions, 3),
            "flushes": flushes, "sync_posts": c.sync_posts, "tries_per_session": round(c.sync_posts / args.sessions, 2),
            "timeouts": c.timeouts, "connection_errors": c.conn_errors, "logins": c.logins,
            "answered_stored": c.stored, "answered_duplicate": c.duplicate,
            "post_p50_ms": pct(c.post_times, 0.5), "post_p95_ms": pct(c.post_times, 0.95),
            "upload_kB": round(shaper.bytes_up / 1000, 1) if shaper else "",
            "download_kB": round(shaper.bytes_down / 1000, 1) if shaper else "",
            "queue_left": remaining, "rejected": n_rej, "lost": lost, "duplicates_on_server": dups if dups is not None else "n/a",
            "retry_scale": args.retry_scale,
        }
        row["correct"] = lost == 0 and (dups in (0, None)) and remaining == 0
        rows.append(row)
        print(f"[n9] {name:6s} {args.sessions} sessions in {row['drain_s']} s, {row['sync_posts']} posts "
              f"({row['timeouts']} timeouts), lost {lost}, duplicates {row['duplicates_on_server']}, left {remaining}")

    OUT.mkdir(exist_ok=True)
    stamp = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    (OUT / "n9_sync.json").write_text(json.dumps({"run_at": stamp, "rows": rows}, indent=2), encoding="utf-8")
    csv_path = OUT / "n9_sync.csv"
    new = not csv_path.exists()
    with csv_path.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["run_at"] + list(rows[0].keys()))
        if new:
            w.writeheader()
        for r in rows:
            w.writerow({"run_at": stamp, **r})
    md = OUT / "n9_sync.md"
    lines = [f"\n## N9 run {stamp}\n",
             "| profile | delay / cap | stalls | sessions | drain time | tries/session | timeouts | answered duplicate | lost | stored twice | queue left |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['label']} | {r['delay_ms']} ms / {r['kbps'] or '∞'} kbps | {r['stall'] or '—'} | {r['sessions']} | "
                     f"{r['drain_s']} s | {r['tries_per_session']} | {r['timeouts']} | {r['answered_duplicate']} | "
                     f"{r['lost']} | {r['duplicates_on_server']} | {r['queue_left']} |")
    with md.open("a", encoding="utf-8") as f:
        if new:
            f.write("# N9 offline queue drain over slow links\n\nThe real laptop uploader (session_packager.py) "
                    "uploads a queue built during an outage, through a shaped link. Generated by "
                    "experiments/n9_sync_slow_link.py.\n")
        f.write("\n".join(lines) + "\n")
    sys.exit(0 if all(r["correct"] for r in rows) else 1)


if __name__ == "__main__":
    main()
