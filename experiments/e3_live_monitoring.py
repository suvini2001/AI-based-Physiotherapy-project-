"""
experiments/e3_live_monitoring.py — E3: live monitoring under network profiles.

What it measures, per network profile
  * end-to-end delay of each frame, publisher -> server -> doctor (p50, p95, max)
    Publisher and doctor run in THIS process, so they share one clock and the
    delay is exact. (A phone and a server do not share a clock: that is why the
    server itself only logs server-side frame age + RTT.)
  * frames delivered / frames sent, and how many the server skipped
    (newest-frame-only) instead of queueing
  * events (reps) delivered: must be 100%, even through stalls
  * quality level over time (from the server's stats), reconnects

How the network is shaped
  The doctor connects through a small TCP proxy here that adds one-way delay,
  jitter, a bandwidth cap and (for "flaky") full stalls. The publisher connects
  directly (the browser AI publishes on the server itself), unless --uplink.

Run (local server started for you, fictional data, temporary database):
  python experiments/e3_live_monitoring.py --duration 60
  python experiments/e3_live_monitoring.py --profiles 256k --duration 600    # the Week 5 gate: 10 minutes
Against a deployed server (field runs: run it on a laptop tethered to each phone network):
  E3_PATIENT_ID=PT123456 E3_PATIENT_PASSWORD=... E3_CLINICIAN_ID=DR001 E3_CLINICIAN_PASSWORD=... \\
  python experiments/e3_live_monitoring.py --url https://your.server --profiles none --label dialog-4g

Writes results_network/e3_live.csv (one row per run), results_network/e3_results.json
and appends a table to results_network/e3_live.md.
"""
import argparse
import asyncio
import csv
import json
import math
import os
import secrets
import socket
import statistics
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
OUT = ROOT / "results_network"

# delay_ms is one way; kbps caps the server->doctor direction; stall = (every_s, for_s)
PROFILES = {
    "none":  dict(delay_ms=0,   jitter_ms=0,  kbps=None, stall=None),
    "lan":   dict(delay_ms=2,   jitter_ms=1,  kbps=None, stall=None),
    "4g":    dict(delay_ms=35,  jitter_ms=10, kbps=8000, stall=None),
    "3g":    dict(delay_ms=150, jitter_ms=40, kbps=750,  stall=None),
    "256k":  dict(delay_ms=200, jitter_ms=60, kbps=256,  stall=None),
    "64k":   dict(delay_ms=300, jitter_ms=80, kbps=64,   stall=None),
    "flaky": dict(delay_ms=80,  jitter_ms=30, kbps=1500, stall=(20, 5)),
}


def pct(values, q):
    if not values:
        return None
    v = sorted(values)
    return v[min(len(v) - 1, int(round(q * (len(v) - 1))))]


# ---------------------------------------------------------------- shaping proxy
class Shaper:
    def __init__(self, delay_ms=0, jitter_ms=0, kbps=None, stall=None, seed=1):
        import random
        self.delay = delay_ms / 1000
        self.jitter = jitter_ms / 1000
        self.bps = kbps * 1000 if kbps else None
        self.stall = stall
        self.rng = random.Random(seed)
        self.t0 = time.monotonic()

    def stalled_until(self, t):
        if not self.stall:
            return t
        every, length = self.stall
        phase = (t - self.t0) % every
        start = every - length
        return t + (every - phase) if phase >= start else t


async def _pipe(reader, writer, shaper: Shaper, limited: bool):
    q = asyncio.Queue()
    last_release = [0.0]

    async def read():
        try:
            while True:
                chunk = await reader.read(4096)
                if not chunk:
                    break
                now = time.monotonic()
                release = now + shaper.delay + shaper.rng.uniform(-shaper.jitter, shaper.jitter)
                if limited and shaper.bps:
                    release = max(release, last_release[0] + len(chunk) * 8 / shaper.bps)
                release = shaper.stalled_until(max(release, last_release[0]))
                last_release[0] = release
                await q.put((release, chunk))
        finally:
            await q.put((0, None))

    async def write():
        while True:
            release, chunk = await q.get()
            if chunk is None:
                break
            wait = release - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            writer.write(chunk)
            await writer.drain()
        writer.close()

    await asyncio.gather(read(), write(), return_exceptions=True)


async def start_proxy(target_host, target_port, shaper: Shaper):
    async def handle(c_reader, c_writer):
        try:
            s_reader, s_writer = await asyncio.open_connection(target_host, target_port)
        except OSError:
            c_writer.close()
            return
        await asyncio.gather(_pipe(c_reader, s_writer, shaper, limited=False),
                             _pipe(s_reader, c_writer, shaper, limited=True), return_exceptions=True)
    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    return server, server.sockets[0].getsockname()[1]


# ---------------------------------------------------------------- local server
def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_local_server(workdir: Path):
    """Real uvicorn server on a temporary SQLite database with fictional accounts."""
    from argon2 import PasswordHasher
    password = secrets.token_urlsafe(18)
    os.environ.update({
        "DATABASE_URL": f"sqlite:///{workdir / 'e3.db'}",
        "PATIENT_JWT_SECRET": secrets.token_urlsafe(48),
        "CLINICIAN_JWT_SECRET": secrets.token_urlsafe(48),
        "CLINICIAN_ID": "DRE3",
        "CLINICIAN_PASSWORD_HASH": PasswordHasher().hash(password),
        "LIVE_LOG_PATH": str(OUT / "e3_server_frame_log.csv"),
        "UPLOAD_DIR": str(workdir / "uploads"), "REPLAY_DIR": str(workdir / "replays"),
        "RATE_LOGIN_PER_MIN": "1000",
    })
    sys.path.insert(0, str(ROOT / "backend"))
    import uvicorn
    import main as backend_main
    port = free_port()
    config = uvicorn.Config(backend_main.app, host="127.0.0.1", port=port, log_level="warning", ws="auto")
    server = uvicorn.Server(config)
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    return f"http://127.0.0.1:{port}", password, server


def accounts(base, clinician_password=None):
    import requests
    if clinician_password is None:                                    # deployed server
        p = requests.post(f"{base}/patient/login-secure", json={
            "patient_id": os.environ["E3_PATIENT_ID"], "password": os.environ["E3_PATIENT_PASSWORD"]}, timeout=10)
        p.raise_for_status()
        c = requests.post(f"{base}/auth/login", data={
            "username": os.environ["E3_CLINICIAN_ID"], "password": os.environ["E3_CLINICIAN_PASSWORD"]}, timeout=10)
        c.raise_for_status()
        return p.json()["access_token"], p.json()["patient"]["id"], c.json()["access_token"]
    p = requests.post(f"{base}/patient/register-secure",
                      json={"name": "E3 Fictional Patient", "password": clinician_password}, timeout=10)
    p.raise_for_status()
    c = requests.post(f"{base}/auth/login", data={"username": "DRE3", "password": clinician_password}, timeout=10)
    c.raise_for_status()
    pid = p.json()["patient"]["id"]
    requests.post(f"{base}/api/prescriptions", json={"patient_id": pid, "exercise": "elbow_flexion",
                  "target_reps": 10, "target_rom": 100},
                  headers={"Authorization": f"Bearer {c.json()['access_token']}"}, timeout=10).raise_for_status()
    return p.json()["access_token"], pid, c.json()["access_token"]


# ---------------------------------------------------------------- one run
def synthetic_pose(angle):
    # 22 points like the real pipeline (landmarks 11-32), arm bent to `angle`
    a = math.radians(angle)
    pts = [[i, 0.3 + 0.02 * (i % 11), 0.3 + 0.025 * (i - 11)] for i in range(11, 33)]
    pts[3] = [14, 0.40, 0.52]
    pts[5] = [16, round(0.40 + 0.16 * math.cos(math.pi - a), 4), round(0.52 - 0.16 * math.sin(math.pi - a), 4)]
    return [[i, min(1, max(0, x)), min(1, max(0, y))] for i, x, y in pts]


async def run_profile(base, name, prof, duration, patient_token, pid, clinician_token, uplink=False, verbose=True):
    import requests
    from network.live_publisher import AsyncLiveClient

    ws_base = base.replace("http", "ws", 1)
    host, port = base.split("//")[1].split("/")[0].split(":") if ":" in base.split("//")[1] else (base.split("//")[1], 443)
    proxy = None
    sub_base = ws_base
    if name != "none" and base.startswith("http://"):
        proxy, pport = await start_proxy(host, int(port), Shaper(**prof))
        sub_base = f"ws://127.0.0.1:{pport}"
    pub_base = sub_base if uplink else ws_base

    loop = asyncio.get_running_loop()

    def ticket(url, token, body=None):
        async def get():
            r = await loop.run_in_executor(None, lambda: requests.post(
                url, json=body, headers={"Authorization": f"Bearer {token}"}, timeout=10))
            r.raise_for_status()
            return r.json()
        return get

    t0 = time.monotonic()
    sent_at = {}
    arrivals = []
    events_seen = set()
    levels = []
    stats_rows = []

    def on_frame(frame, raw):
        seq = frame["seq"]
        if seq in sent_at:
            arrivals.append((seq, (time.monotonic() - sent_at[seq]) * 1000))

    def on_msg(msg):
        if msg.get("type") == "event" and msg.get("name") == "rep_done":
            events_seen.add(msg["data"].get("rep_count"))
        elif msg.get("type") == "stats":
            stats_rows.append(msg)
            levels.append((round(time.monotonic() - t0, 1), msg["level"]))

    sub = AsyncLiveClient(sub_base, ticket(f"{base}/api/ws-ticket", clinician_token, {"patient_id": pid}),
                          role="subscriber", client="e3", on_frame=on_frame, on_message=on_msg)
    pub = AsyncLiveClient(pub_base, ticket(f"{base}/patient/me/ws-ticket", patient_token),
                          role="publisher", client="e3")
    tasks = [asyncio.create_task(sub.run()), asyncio.create_task(pub.run())]
    for _ in range(200):
        if sub.status == "live" and pub.status == "live":
            break
        await asyncio.sleep(0.05)

    reps_sent = 0
    frames_sent = 0
    start = time.monotonic()
    while time.monotonic() - start < duration:
        t = time.monotonic() - start
        angle = 160 - 110 * abs(math.sin(t * math.pi / 2.5))      # one rep every 2.5 s
        reps = int(t / 2.5)
        if reps > reps_sent:
            reps_sent = reps
            pub.send_event("rep_done", {"rep_count": reps}, t=t)
        pub.send_frame(t, angle, "COUNT", reps)
        sent_at[pub.frame_seq] = time.monotonic()
        frames_sent += 1
        pub.send_pose(synthetic_pose(angle))
        await asyncio.sleep(0.1)

    await asyncio.sleep(max(2.0, prof["delay_ms"] / 1000 * 4 + (prof["stall"][1] if prof["stall"] else 0)))
    pub.stop()
    sub.stop()
    await asyncio.gather(*tasks, return_exceptions=True)
    if proxy:
        proxy.close()

    delays = [d for _, d in arrivals]
    delivered_seqs = {s for s, _ in arrivals}
    row = {
        "label": name, "profile": name, "duration_s": duration,
        "delay_ms": prof["delay_ms"], "jitter_ms": prof["jitter_ms"], "kbps": prof["kbps"] or "",
        "stall": f"{prof['stall'][1]}s every {prof['stall'][0]}s" if prof["stall"] else "",
        "frames_sent": frames_sent, "frames_delivered": len(delivered_seqs),
        "delivered_pct": round(100 * len(delivered_seqs) / frames_sent, 1) if frames_sent else 0,
        "e2e_p50_ms": round(pct(delays, 0.5), 1) if delays else "",
        "e2e_p95_ms": round(pct(delays, 0.95), 1) if delays else "",
        "e2e_max_ms": round(max(delays), 1) if delays else "",
        "server_skipped": sum(s.get("dropped", 0) for s in stats_rows),
        "reps_sent": reps_sent, "reps_delivered": len(events_seen),
        "events_complete": reps_sent == len(events_seen),
        "worst_level": max((lv for _, lv in levels), default=0),
        "final_level": levels[-1][1] if levels else 0,
        "level_changes": sum(1 for i in range(1, len(levels)) if levels[i][1] != levels[i - 1][1]),
        "reconnects": sub.reconnects,
        "crashed": any(isinstance(t.exception(), Exception) for t in tasks if t.done() and not t.cancelled()),
    }
    if verbose:
        print(f"[e3] {name:6s} delivered {row['delivered_pct']:5}%  p50 {row['e2e_p50_ms']} ms  "
              f"p95 {row['e2e_p95_ms']} ms  reps {row['reps_delivered']}/{row['reps_sent']}  "
              f"worst level {row['worst_level']}  reconnects {row['reconnects']}")
    return row, {"levels": levels}


def write_results(rows, extra, label):
    OUT.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    csv_path = OUT / "e3_live.csv"
    new = not csv_path.exists()
    with csv_path.open("a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["run_at", "run_label"] + list(rows[0].keys()))
        if new:
            w.writeheader()
        for r in rows:
            w.writerow({"run_at": stamp, "run_label": label, **r})
    (OUT / "e3_results.json").write_text(json.dumps(
        {"run_at": stamp, "label": label, "rows": rows, "level_timelines": extra}, indent=2))
    md = OUT / "e3_live.md"
    lines = [f"\n## E3 run {stamp} ({label})\n",
             "| profile | delay / jitter / cap | stalls | delivered | e2e p50 | e2e p95 | reps | worst level | reconnects |",
             "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['profile']} | {r['delay_ms']} / {r['jitter_ms']} ms / {r['kbps'] or '∞'} kbps | {r['stall'] or '—'} "
                     f"| {r['delivered_pct']}% | {r['e2e_p50_ms']} ms | {r['e2e_p95_ms']} ms | "
                     f"{r['reps_delivered']}/{r['reps_sent']} | {r['worst_level']} | {r['reconnects']} |")
    with md.open("a") as f:
        if new:
            f.write("# E3 live monitoring results\n\nEnd-to-end delay is publisher -> server -> doctor, measured on one clock. "
                    "Generated by experiments/e3_live_monitoring.py.\n")
        f.write("\n".join(lines) + "\n")


async def main_async(args):
    if args.url:
        base, clinician_password = args.url.rstrip("/"), None
    else:
        workdir = Path(tempfile.mkdtemp(prefix="e3-"))
        base, clinician_password, _server = start_local_server(workdir)
    loop = asyncio.get_running_loop()
    patient_token, pid, clinician_token = await loop.run_in_executor(None, accounts, base, clinician_password)
    rows, extra = [], {}
    for name in args.profiles:
        row, more = await run_profile(base, name, PROFILES[name], args.duration, patient_token, pid,
                                      clinician_token, uplink=args.uplink)
        row["label"] = args.label or name
        rows.append(row)
        extra[name] = more["levels"]
    write_results(rows, extra, args.label or ("local" if not args.url else args.url))
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--profiles", nargs="+", default=["lan", "4g", "3g", "256k", "flaky"], choices=list(PROFILES))
    ap.add_argument("--duration", type=float, default=60, help="seconds per profile")
    ap.add_argument("--url", help="deployed server, e.g. https://physio.example.org (needs E3_* env vars)")
    ap.add_argument("--label", help="name for this run, e.g. dialog-4g")
    ap.add_argument("--uplink", action="store_true", help="shape the publisher's link too")
    args = ap.parse_args()
    rows = asyncio.run(main_async(args))
    bad = [r for r in rows if not r["events_complete"] or r["crashed"]]
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
