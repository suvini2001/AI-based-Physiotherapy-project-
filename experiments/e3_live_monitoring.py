"""
experiments/e3_live_monitoring.py — live monitoring under network profiles.
Plan name E3; in the paper this is N7 (the paper's E-numbers are the angle experiments).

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

Also counts data volume: bytes on the wire through the proxy (both directions,
WebSocket framing included, TLS not) and application bytes by message type.

Writes results_network/n7_live.csv (one row per run), n7_live.json and appends a
table to n7_live.md.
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
    # 2G / GPRS-like, and the same at the edge of coverage: the second is too
    # slow for full quality (about 11 kbit/s), so the levels must step down
    "2g":    dict(delay_ms=500, jitter_ms=150, kbps=16,  stall=None),
    "2g-weak": dict(delay_ms=600, jitter_ms=200, kbps=6, stall=None),
    "flaky": dict(delay_ms=80,  jitter_ms=30, kbps=1500, stall=(20, 5)),
    # link freezes 7 s out of every 10 s: longer than the uploader's 5 s timeout,
    # so some uploads are stored by the server but their reply never arrives
    "outage": dict(delay_ms=80, jitter_ms=30, kbps=1500, stall=(10, 7)),
}


def pct(values, q):
    if not values:
        return None
    v = sorted(values)
    return v[min(len(v) - 1, int(round(q * (len(v) - 1))))]


# ---------------------------------------------------------------- shaping proxy
_SLEEPER = None


async def sleep_until(t):
    """Wait until perf_counter() reaches t, precisely, without keeping the CPU busy.

    On Windows an asyncio sleep is only accurate to one 15.6 ms clock tick, so
    many 2 ms proxy waits in a row became 15.6 ms each and built a queue. A
    busy wait fixed the timing but kept a core busy and, on Windows, starved
    the server thread in this same process. So: asyncio sleep for the coarse
    part, then time.sleep (accurate to ~1 ms on Python 3.11+ on Windows) in a
    helper thread for the rest."""
    global _SLEEPER
    wait = t - time.perf_counter()
    if wait <= 0:
        return
    if wait > 0.05:
        await asyncio.sleep(wait - 0.035)
        wait = t - time.perf_counter()
    if wait > 0:
        if _SLEEPER is None:
            from concurrent.futures import ThreadPoolExecutor
            _SLEEPER = ThreadPoolExecutor(max_workers=16, thread_name_prefix="shaper-sleep")
        await asyncio.get_running_loop().run_in_executor(_SLEEPER, time.sleep, wait)


class Shaper:
    def __init__(self, delay_ms=0, jitter_ms=0, kbps=None, stall=None, seed=1):
        import random
        self.bytes_up = 0          # client -> server, on the wire
        self.bytes_down = 0        # server -> client, on the wire
        self.delay = delay_ms / 1000
        self.jitter = jitter_ms / 1000
        self.bps = kbps * 1000 if kbps else None
        self.stall = stall
        self.rng = random.Random(seed)
        self.t0 = time.perf_counter()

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
    queued = [0]
    # A real bottleneck has a bounded buffer: when it is full, the sender's TCP
    # window closes and its writes block. About 2 s of the link's capacity here.
    cap = max(4_000, int(2 * shaper.bps / 8)) if (limited and shaper.bps) else None

    async def read():
        try:
            while True:
                while cap is not None and queued[0] > cap:
                    await asyncio.sleep(0.01)
                chunk = await reader.read(4096)
                if not chunk:
                    break
                if limited:
                    shaper.bytes_down += len(chunk)
                else:
                    shaper.bytes_up += len(chunk)
                now = time.perf_counter()
                release = now + shaper.delay + shaper.rng.uniform(-shaper.jitter, shaper.jitter)
                if limited and shaper.bps:
                    release = max(release, last_release[0] + len(chunk) * 8 / shaper.bps)
                release = shaper.stalled_until(max(release, last_release[0]))
                last_release[0] = release
                queued[0] += len(chunk)
                await q.put((release, chunk))
        finally:
            await q.put((0, None))

    async def write():
        while True:
            release, chunk = await q.get()
            if chunk is None:
                break
            if release > time.perf_counter():
                await sleep_until(release)
            queued[0] -= len(chunk)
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
        "LIVE_LOG_PATH": str(OUT / "n7_server_frame_log.csv"),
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


# ---------------------------------------------------------------- skeleton content
REAL_LANDMARKS = ROOT / "data" / "elbow_A_landmarks.npy"
_pose_frames = None


def real_pose_frames():
    """Landmarks from a real recording, in the exact form the live pipeline sends
    (ai_worker.landmark_points: points 11-32, visibility >= 0.5, 4 decimals).
    Real landmarks jitter from frame to frame, which matters for compression."""
    global _pose_frames
    if _pose_frames is None:
        try:
            import numpy as np
            arr = np.load(REAL_LANDMARKS)
            _pose_frames = [[[i, round(float(f[i, 0]), 4), round(float(f[i, 1]), 4)] for i in range(11, 33)
                             if f[i, 3] >= 0.5 and 0 <= f[i, 0] <= 1 and 0 <= f[i, 1] <= 1] for f in arr]
        except Exception:
            _pose_frames = []
    return _pose_frames


def pose_at(k, angle):
    """Skeleton for the k-th 10 Hz frame: the real recording (30 fps, every 3rd
    frame, looped) when available, otherwise a synthetic one."""
    frames = real_pose_frames()
    if not frames:
        return synthetic_pose(angle)
    idx = k * 3
    loop = idx // len(frames)
    if loop == 0:
        return frames[idx]
    # Later loops are shifted slightly so no message repeats exactly: a repeat
    # would let the WebSocket compression look better than with a real session.
    dx = 0.0013 * (loop % 40) - 0.026
    return [[i, round(min(1, max(0, x + dx)), 4), y] for i, x, y in frames[idx % len(frames)]]


# ---------------------------------------------------------------- one run
def synthetic_pose(angle):
    # 22 points like the real pipeline (landmarks 11-32), arm bent to `angle`
    import random
    a = math.radians(angle)
    jit = lambda: random.uniform(-0.004, 0.004)  # noqa: E731  (landmark noise, as in real tracking)
    pts = [[i, round(0.3 + 0.02 * (i % 11) + jit(), 4), round(0.3 + 0.025 * (i - 11) + jit(), 4)] for i in range(11, 33)]
    pts[3] = [14, 0.40, 0.52]
    pts[5] = [16, round(0.40 + 0.16 * math.cos(math.pi - a), 4), round(0.52 - 0.16 * math.sin(math.pi - a), 4)]
    return [[i, min(1, max(0, x)), min(1, max(0, y))] for i, x, y in pts]


WARMUP_S = 2.0       # first seconds of each run: connections and caches warming up, left out of delay figures


async def run_profile(base, name, prof, duration, patient_token, pid, clinician_token, uplink=False, verbose=True,
                      fixed_level=None):
    import requests
    from network.live_publisher import AsyncLiveClient

    ws_base = base.replace("http", "ws", 1)
    host, port = base.split("//")[1].split("/")[0].split(":") if ":" in base.split("//")[1] else (base.split("//")[1], 443)
    proxy = pub_proxy = None
    shaper = pub_shaper = None
    sub_base = pub_base = ws_base
    if fixed_level is None:
        os.environ.pop("LIVE_FIXED_LEVEL", None)
    else:
        os.environ["LIVE_FIXED_LEVEL"] = str(fixed_level)     # read by the local server (backend/live.py)
    if base.startswith("http://"):                           # local or plain-http server: shape and count
        shaper = Shaper(**prof)
        proxy, pport = await start_proxy(host, int(port), shaper)
        sub_base = f"ws://127.0.0.1:{pport}"
        # the patient side gets its own proxy: shaped with --uplink, otherwise only counted
        pub_shaper = Shaper(**(prof if uplink else PROFILES["none"]), seed=2)
        pub_proxy, ppport = await start_proxy(host, int(port), pub_shaper)
        pub_base = f"ws://127.0.0.1:{ppport}"

    loop = asyncio.get_running_loop()

    def ticket(url, token, body=None):
        async def get():
            r = await loop.run_in_executor(None, lambda: requests.post(
                url, json=body, headers={"Authorization": f"Bearer {token}"}, timeout=10))
            r.raise_for_status()
            return r.json()
        return get

    t0 = time.perf_counter()
    sent_at = {}
    arrivals = []
    events_seen = set()
    levels = []
    stats_rows = []

    def on_frame(frame, raw):
        seq = frame["seq"]
        if seq in sent_at:
            arrivals.append((seq, (time.perf_counter() - sent_at[seq]) * 1000))

    def on_msg(msg):
        if msg.get("type") == "event" and msg.get("name") == "rep_done":
            events_seen.add(msg["data"].get("rep_count"))
        elif msg.get("type") == "stats":
            stats_rows.append(msg)
            levels.append((round(time.perf_counter() - t0, 1), msg["level"]))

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
    start = time.perf_counter()
    while time.perf_counter() - start < duration:
        t = time.perf_counter() - start
        angle = 160 - 110 * abs(math.sin(t * math.pi / 2.5))      # one rep every 2.5 s
        reps = int(t / 2.5)
        if reps > reps_sent:
            reps_sent = reps
            pub.send_event("rep_done", {"rep_count": reps}, t=t)
        pub.send_frame(t, angle, "COUNT", reps)
        sent_at[pub.frame_seq] = time.perf_counter()
        frames_sent += 1
        pub.send_pose(pose_at(frames_sent, angle))
        # Fixed schedule (frame n at start + n/10 s): sleeping 0.1 s each time
        # drifts on Windows, whose timers tick every 15.6 ms.
        await sleep_until(start + frames_sent * 0.1)

    # Let in-flight messages arrive: wait until every rep event is in, or 30 s.
    await asyncio.sleep(max(2.0, prof["delay_ms"] / 1000 * 4 + (prof["stall"][1] if prof["stall"] else 0)))
    deadline = time.perf_counter() + 30
    while len(events_seen) < reps_sent and time.perf_counter() < deadline:
        await asyncio.sleep(0.2)
    pub.stop()
    sub.stop()
    await asyncio.gather(*tasks, return_exceptions=True)
    for px in (proxy, pub_proxy):
        if px:
            px.close()

    warm = {seq for seq, t in sent_at.items() if t - start < WARMUP_S}
    delays = [d for s, d in arrivals if s not in warm]
    delivered_seqs = {s for s, _ in arrivals}
    per_min = 60.0 / duration
    app_down = sum(sub.bytes_in.values())
    app_up = sum(pub.bytes_out.values())
    row = {
        "label": name, "profile": name, "duration_s": duration,
        "delay_ms": prof["delay_ms"], "jitter_ms": prof["jitter_ms"], "kbps": prof["kbps"] or "",
        "stall": f"{prof['stall'][1]}s every {prof['stall'][0]}s" if prof["stall"] else "",
        "frames_sent": frames_sent, "frames_delivered": len(delivered_seqs),
        "delivered_pct": round(100 * len(delivered_seqs) / frames_sent, 1) if frames_sent else 0,
        "e2e_p50_ms": round(pct(delays, 0.5), 1) if delays else "",
        "e2e_p95_ms": round(pct(delays, 0.95), 1) if delays else "",
        "e2e_max_ms": round(max(delays), 1) if delays else "",
        "warmup_excluded_s": WARMUP_S,
        "server_skipped": sum(s.get("dropped", 0) for s in stats_rows),
        "reps_sent": reps_sent, "reps_delivered": len(events_seen),
        "events_complete": reps_sent == len(events_seen),
        "worst_level": max((lv for _, lv in levels), default=0),
        "final_level": levels[-1][1] if levels else 0,
        "level_changes": sum(1 for i in range(1, len(levels)) if levels[i][1] != levels[i - 1][1]),
        "reconnects": sub.reconnects,
        "fixed_level": "" if fixed_level is None else fixed_level,
        "frames_per_s_delivered": round(len(delivered_seqs) / duration, 2),
        # data volume, per minute of live monitoring
        "skeleton_source": "real recording" if real_pose_frames() else "synthetic",
        "doctor_wire_kB_per_min": round(shaper.bytes_down * per_min / 1000, 1) if shaper else "",
        "doctor_wire_up_kB_per_min": round(shaper.bytes_up * per_min / 1000, 1) if shaper else "",
        "publisher_wire_kB_per_min": round(pub_shaper.bytes_up * per_min / 1000, 1) if pub_shaper else "",
        "doctor_app_kB_per_min": round(app_down * per_min / 1000, 1),
        "doctor_app_frames_kB_per_min": round(sub.bytes_in["frame"] * per_min / 1000, 1),
        "doctor_app_pose_kB_per_min": round(sub.bytes_in["pose"] * per_min / 1000, 1),
        "doctor_app_events_kB_per_min": round(sub.bytes_in["event"] * per_min / 1000, 1),
        "doctor_app_control_kB_per_min": round(sub.bytes_in["control"] * per_min / 1000, 1),
        "publisher_app_kB_per_min": round(app_up * per_min / 1000, 1),
        "doctor_kbps": round(((shaper.bytes_down if shaper else app_down) * 8 / duration) / 1000, 1),
        "publisher_kbps": round(((pub_shaper.bytes_up if pub_shaper else app_up) * 8 / duration) / 1000, 1),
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
    csv_path = OUT / "n7_live.csv"
    new = not csv_path.exists()
    with csv_path.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["run_at", "run_label"] + list(rows[0].keys()))
        if new:
            w.writeheader()
        for r in rows:
            w.writerow({"run_at": stamp, "run_label": label, **r})
    (OUT / "n7_live.json").write_text(json.dumps(
        {"run_at": stamp, "label": label, "rows": rows, "level_timelines": extra}, indent=2), encoding="utf-8")
    md = OUT / "n7_live.md"
    lines = [f"\n## N7 run {stamp} ({label})\n",
             "| profile | delay / jitter / cap | stalls | duration | delivered | e2e p50 | e2e p95 | reps | worst level | reconnects | to doctor |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['profile']} | {r['delay_ms']} / {r['jitter_ms']} ms / {r['kbps'] or '∞'} kbps | {r['stall'] or '—'} "
                     f"| {r['duration_s']:.0f} s | {r['delivered_pct']}% | {r['e2e_p50_ms']} ms | {r['e2e_p95_ms']} ms | "
                     f"{r['reps_delivered']}/{r['reps_sent']} | {r['worst_level']} | {r['reconnects']} | {r['doctor_kbps']} kbit/s |")
    with md.open("a", encoding="utf-8") as f:
        if new:
            f.write("# N7 live monitoring under network profiles\n\nEnd-to-end delay is publisher -> server -> doctor, measured on one clock. "
                    "'to doctor' is the average data rate the doctor received. "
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
        limit = args.duration * 2 + 180          # a run that takes far longer than planned has gone wrong
        try:
            row, more = await asyncio.wait_for(
                run_profile(base, name, PROFILES[name], args.duration, patient_token, pid,
                            clinician_token, uplink=args.uplink, fixed_level=args.fixed_level),
                timeout=limit)
        except asyncio.TimeoutError:
            print(f"[e3] {name}: stopped after {limit:.0f} s (planned {args.duration:.0f} s). Marked as failed.")
            prof = PROFILES[name]
            row = {"label": name, "profile": name, "duration_s": args.duration, "delay_ms": prof["delay_ms"],
                   "jitter_ms": prof["jitter_ms"], "kbps": prof["kbps"] or "", "stall": "", "frames_sent": 0,
                   "frames_delivered": 0, "delivered_pct": 0, "e2e_p50_ms": "", "e2e_p95_ms": "", "e2e_max_ms": "",
                   "server_skipped": 0, "reps_sent": 0, "reps_delivered": 0, "events_complete": False,
                   "worst_level": "", "final_level": "", "level_changes": "", "reconnects": "", "crashed": True,
                   "doctor_kbps": "", "timed_out": True}
            more = {"levels": []}
        row["label"] = args.label or name
        rows.append(row)
        extra[name] = more["levels"]
    write_results(rows, extra, args.label or ("local" if not args.url else args.url))
    os.environ.pop("LIVE_FIXED_LEVEL", None)
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--profiles", nargs="+", default=["lan", "4g", "3g", "256k", "flaky"], choices=list(PROFILES))
    ap.add_argument("--duration", type=float, default=60, help="seconds per profile")
    ap.add_argument("--url", help="deployed server, e.g. https://physio.example.org (needs E3_* env vars)")
    ap.add_argument("--label", help="name for this run, e.g. dialog-4g")
    ap.add_argument("--uplink", action="store_true", help="shape the publisher's link too")
    ap.add_argument("--fixed-level", type=int, choices=[0, 1, 2, 3], help="pin the quality level (local server only)")
    args = ap.parse_args()
    rows = asyncio.run(main_async(args))
    bad = [r for r in rows if not r["events_complete"] or r["crashed"]]
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
