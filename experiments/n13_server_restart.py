"""
experiments/n13_server_restart.py — N13: the server crashes in the middle of uploads.

N2 and N9 break the LINK. This breaks the SERVER, which is where the
"stored exactly once" claim matters most. The real server runs as a separate
process on a SQLite file; the device's real upload code (session_packager.py)
uploads a queue of sessions while the server is taken down and brought back
3 s later.

  crash-after-commit  the server stores and commits a session, then exits
                      before sending the reply. The device cannot know the
                      session arrived; it must retry, and the retry must be
                      answered "duplicate".
  kill                the server process is killed outright at a random
                      moment during the uploads (as by a power cut or an
                      out-of-memory kill).

Each scenario runs --repeats times. Afterwards every session is looked up in
the database: lost = not there, stored twice = more than one row.

Run:  python experiments/n13_server_restart.py                  # 50 sessions, 5 runs per scenario
Writes results_network/n13_server_restart.md and .json.
"""
import argparse
import json
import os
import random
import secrets
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments"))
OUT = ROOT / "results_network"
LAUNCHER = ROOT / "experiments" / "_server_launcher.py"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def server_env(workdir: Path):
    from argon2 import PasswordHasher
    password = secrets.token_urlsafe(18)
    env = dict(os.environ)
    env.update({
        "DATABASE_URL": f"sqlite:///{(workdir / 'n13.db').as_posix()}",
        "PATIENT_JWT_SECRET": secrets.token_urlsafe(48),
        "CLINICIAN_JWT_SECRET": secrets.token_urlsafe(48),
        "CLINICIAN_ID": "DRN13",
        "CLINICIAN_PASSWORD_HASH": PasswordHasher().hash(password),
        "UPLOAD_DIR": str(workdir / "uploads"), "REPLAY_DIR": str(workdir / "replays"),
        "LIVE_LOG": "0", "RATE_DEVICE_PER_MIN": "1000", "RATE_LOGIN_PER_MIN": "1000",
        "PYTHONIOENCODING": "utf-8",
    })
    return env, password


class Server:
    def __init__(self, env, port):
        self.env, self.port, self.proc = env, port, None

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"

    def start(self, crash_after=None, timeout=40):
        cmd = [sys.executable, str(LAUNCHER), str(self.port)]
        if crash_after:
            cmd += ["--crash-after-sync", str(crash_after)]
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.proc = subprocess.Popen(cmd, env=self.env, cwd=str(ROOT),
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            while time.monotonic() < deadline and self.proc.poll() is None:
                try:
                    if requests.get(f"{self.url}/openapi.json", timeout=1).status_code == 200:
                        return
                except requests.RequestException:
                    pass
                time.sleep(0.2)
            time.sleep(0.5)                       # exited (port still held by the old process?): try again
        raise RuntimeError("server did not start")

    def alive(self):
        return self.proc is not None and self.proc.poll() is None

    def kill(self):
        if self.alive():
            self.proc.kill()                      # no clean shutdown, like a power cut
            self.proc.wait(10)


def run_scenario(scenario, server, packager, token, n_sessions, downtime, rng):
    from n9_sync_slow_link import run_one
    crash_after = rng.randint(n_sessions // 5, n_sessions // 2) if scenario == "crash-after-commit" else None
    server.start(crash_after=crash_after)
    result = {}
    before = stored_rows(server.env["DATABASE_URL"])
    t0 = time.perf_counter()

    def upload():
        try:
            result["out"] = run_one(packager, server.url, token, n_sessions, 10, max_flushes=6, retry_scale=1.0)
        except Exception as e:                    # the device code crashed: record it, keep the experiment going
            result["error"] = f"{type(e).__name__}: {e}"

    th = threading.Thread(target=upload)
    th.start()
    crashed_at = None
    if scenario == "kill":
        # Kill once 20-60% of the queue has reached the database, so the kill
        # always lands in the middle of the uploads.
        target = before + max(1, int(n_sessions * rng.uniform(0.2, 0.6)))
        while th.is_alive() and stored_rows(server.env["DATABASE_URL"]) < target:
            time.sleep(0.005)
        server.kill()
        crashed_at = time.perf_counter() - t0
        result["killed_after_stored"] = stored_rows(server.env["DATABASE_URL"]) - before
    else:
        while server.alive() and th.is_alive():
            time.sleep(0.02)
        if not server.alive():
            crashed_at = time.perf_counter() - t0
    if crashed_at is not None:
        time.sleep(downtime)
        server.start()                            # back up, without the crash switch
    th.join()
    if "out" not in result:
        raise RuntimeError(f"device upload crashed: {result.get('error')}")
    uuids, counter, drain_s, flushes, remaining, n_rej = result["out"]
    if remaining:                                 # the app would flush again on its next trigger
        uuids2, c2, d2, f2, remaining, n_rej2 = run_one(packager, server.url, token, 0, 10, 6, 1.0)
        flushes += f2
    total_s = time.perf_counter() - t0
    server.kill()
    return {"crash_after_sync": crash_after, "crashed_at_s": round(crashed_at, 2) if crashed_at is not None else None,
            "uuids": uuids, "counter": counter, "total_s": round(total_s, 2), "flushes": flushes,
            "queue_left": remaining, "rejected": n_rej, "killed_after_stored": result.get("killed_after_stored")}


def stored_rows(db_url):
    import sqlite3
    path = db_url.split("sqlite:///", 1)[1]
    try:
        with sqlite3.connect(path, timeout=1) as c:
            return c.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
    except sqlite3.Error:
        return 0


def count_rows(db_url, uuids):
    from sqlalchemy import create_engine, text
    eng = create_engine(db_url)
    with eng.connect() as c:
        rows = c.execute(text("SELECT session_uuid, COUNT(*) FROM sessions WHERE session_uuid IS NOT NULL "
                              "GROUP BY session_uuid")).all()
    eng.dispose()
    counts = dict(rows)
    lost = sum(1 for u in uuids if u not in counts)
    twice = sum(counts[u] - 1 for u in uuids if counts.get(u, 0) > 1)
    return lost, twice


def main():
    ap = argparse.ArgumentParser(description="N13: server crash and restart during uploads")
    ap.add_argument("--sessions", type=int, default=50)
    ap.add_argument("--repeats", type=int, default=5)
    ap.add_argument("--downtime", type=float, default=3.0, help="seconds the server stays down")
    ap.add_argument("--scenarios", nargs="+", default=["crash-after-commit", "kill"])
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args()

    workdir = Path(tempfile.mkdtemp(prefix="n13-"))
    env, password = server_env(workdir)
    server = Server(env, free_port())
    server.start()
    # a fictional patient and a device token for them
    reg = requests.post(f"{server.url}/patient/register-secure",
                        json={"name": "N13 Fictional Patient", "password": password}, timeout=10).json()
    pid = reg["patient"]["id"]
    token = "n13-" + secrets.token_urlsafe(24)
    from sqlalchemy import create_engine, text
    eng = create_engine(env["DATABASE_URL"])
    with eng.begin() as c:
        c.execute(text("INSERT INTO devices (patient_id, device_token, label, created_at) "
                       "VALUES (:p, :t, 'N13 experiment', CURRENT_TIMESTAMP)"), {"p": pid, "t": token})
    eng.dispose()
    server.kill()

    import session_packager as packager
    rng = random.Random(args.seed)
    runs = []
    for scenario in args.scenarios:
        for k in range(args.repeats):
            r = run_scenario(scenario, server, packager, token, args.sessions, args.downtime, rng)
            lost, twice = count_rows(env["DATABASE_URL"], r["uuids"])
            c = r["counter"]
            row = {"scenario": scenario, "run": k + 1, "sessions": args.sessions,
                   "crash_after_sync": r["crash_after_sync"], "crashed_at_s": r["crashed_at_s"],
                   "killed_after_stored": r["killed_after_stored"],
                   "downtime_s": args.downtime, "total_s": r["total_s"], "flushes": r["flushes"],
                   "sync_posts": c.sync_posts, "tries_per_session": round(c.sync_posts / args.sessions, 2),
                   "timeouts": c.timeouts, "connection_errors": c.conn_errors,
                   "answered_stored": c.stored, "answered_duplicate": c.duplicate,
                   "lost": lost, "stored_twice": twice, "queue_left": r["queue_left"], "rejected": r["rejected"]}
            row["correct"] = lost == 0 and twice == 0 and r["queue_left"] == 0
            runs.append(row)
            where = (f"after {row['crash_after_sync']} stored" if row["crash_after_sync"]
                     else f"with {row['killed_after_stored']} of {args.sessions} stored")
            print(f"[n13] {scenario:18s} run {k + 1}: crash {where}, done in {row['total_s']} s, "
                  f"{row['sync_posts']} posts, {row['connection_errors']} connection errors, "
                  f"{row['answered_duplicate']} answered duplicate, lost {lost}, twice {twice}, left {row['queue_left']}")

    OUT.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    summary = []
    for scenario in args.scenarios:
        rs = [r for r in runs if r["scenario"] == scenario]
        tt = [r["total_s"] for r in rs]
        summary.append({"scenario": scenario, "runs": len(rs), "sessions_each": args.sessions,
                        "total_s": {"median": round(statistics.median(tt), 1), "min": min(tt), "max": max(tt)},
                        "answered_duplicate_total": sum(r["answered_duplicate"] for r in rs),
                        "lost_total": sum(r["lost"] for r in rs), "stored_twice_total": sum(r["stored_twice"] for r in rs),
                        "all_correct": all(r["correct"] for r in rs)})
    (OUT / "n13_server_restart.json").write_text(json.dumps({"run_at": stamp, "summary": summary, "runs": runs}, indent=2),
                                                 encoding="utf-8")
    L = ["# N13 server crash and restart during uploads\n",
         f"Run {stamp}. Real server as its own process (SQLite file), device upload code session_packager.py, "
         f"{args.sessions} queued sessions per run, server down {args.downtime:.0f} s. Generated by experiments/n13_server_restart.py.\n",
         "| scenario | runs | time to upload all (s) | answered duplicate | lost | stored twice |", "|---|---|---|---|---|---|"]
    for s in summary:
        t = s["total_s"]
        L.append(f"| {s['scenario']} | {s['runs']} | {t['median']} ({t['min']}–{t['max']}) | "
                 f"{s['answered_duplicate_total']} | {s['lost_total']} | {s['stored_twice_total']} |")
    L += ["", "| scenario | run | crashed when stored | posts | connection errors | answered duplicate | lost | twice |",
          "|---|---|---|---|---|---|---|---|"]
    for r in runs:
        when = r["crash_after_sync"] or r["killed_after_stored"]
        L.append(f"| {r['scenario']} | {r['run']} | {when} of {r['sessions']} | {r['sync_posts']} | {r['connection_errors']} | "
                 f"{r['answered_duplicate']} | {r['lost']} | {r['stored_twice']} |")
    (OUT / "n13_server_restart.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    sys.exit(0 if all(r["correct"] for r in runs) else 1)


if __name__ == "__main__":
    main()
