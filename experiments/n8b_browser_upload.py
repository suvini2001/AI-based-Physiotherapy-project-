"""
experiments/n8b_browser_upload.py — N8b: browser mode MEASURED, not estimated.

In browser mode the patient's browser sends a 640x480 JPEG per frame to
/patient/me/ai-sessions/{id}/frame and the server runs pose estimation on it.
N8 estimated the upload from JPEG sizes; this measures it: video frames go
through the real endpoint to the real MediaPipe worker, through a proxy that
counts the bytes on the wire (HTTP headers included, TLS not), with the
browser's own loop (dashboard/src/pages/RealExerciseSession.jsx):
  * one frame in flight; the next starts max(10, 60 - elapsed) ms after the
    previous one started, so at most ~16.7 frames/s and slower when the server
    is slower;
  * letterbox to 640x480, JPEG quality 0.7 (here OpenCV quality 70: a different
    encoder from the browser's, so sizes are close but not identical);
  * the video plays in real time, as a camera would.
The round trip per frame on this loopback link is the server's time per
frame (pose estimation plus the endpoint), which is also the "capture to
result" part of the delay that N7 leaves out.

Run:  python experiments/n8b_browser_upload.py --duration 60 --video Project-demo.mp4
Needs the AI runtime (AI_PYTHON / MediaPipe) that browser mode needs. If it is
not available the script says so and writes nothing.
Writes results_network/n8b_browser_upload.md and .json.
"""
import argparse
import asyncio
import json
import statistics
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "experiments"))
OUT = ROOT / "results_network"
TERMINAL = {"COMPLETE", "CALIBRATION_FAILED", "TRACKING_LOST"}


def pct(values, q):
    v = sorted(values)
    return v[min(len(v) - 1, int(round(q * (len(v) - 1))))] if v else None


def letterbox_jpeg(frame, quality=70):
    import cv2
    import numpy as np
    h, w = frame.shape[:2]
    scale = min(640 / w, 480 / h)
    nw, nh = int(round(w * scale)), int(round(h * scale))
    canvas = np.zeros((480, 640, 3), dtype=np.uint8)
    x, y = (640 - nw) // 2, (480 - nh) // 2
    canvas[y:y + nh, x:x + nw] = cv2.resize(frame, (nw, nh), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", canvas, [cv2.IMWRITE_JPEG_QUALITY, quality])
    return buf.tobytes()


def main():
    ap = argparse.ArgumentParser(description="N8b: browser-mode upload, measured")
    ap.add_argument("--duration", type=float, default=60)
    ap.add_argument("--video", default=str(ROOT / "Project-demo.mp4"))
    args = ap.parse_args()

    import cv2
    import requests
    from e3_live_monitoring import PROFILES, Shaper, accounts, start_local_server, start_proxy

    cap = cv2.VideoCapture(args.video)
    if not cap.isOpened():
        sys.exit(f"[n8b] cannot open video {args.video}")
    video_fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    # Decode and encode the clip once, before the clock starts: for a browser a
    # camera frame is ready at once, so decoding must not count as frame time.
    # (Encoding is a few ms per frame; the browser's toBlob costs similar.)
    jpegs = []
    while len(jpegs) < int(args.duration * video_fps) + 1:
        ok, frame = cap.read()
        if not ok:
            break
        jpegs.append(letterbox_jpeg(frame))
    cap.release()
    if not jpegs:
        sys.exit(f"[n8b] no frames in {args.video}")
    n_video = len(jpegs)
    print(f"[n8b] {n_video} frames of {Path(args.video).name} prepared ({video_fps:.0f} frames/s video)")

    workdir = Path(tempfile.mkdtemp(prefix="n8b-"))
    base, password, _server = start_local_server(workdir)
    patient_token, pid, _ = accounts(base, password)

    # counting proxy (no shaping) on its own event loop thread
    loop = asyncio.new_event_loop()
    threading.Thread(target=loop.run_forever, daemon=True).start()
    shaper = Shaper(**PROFILES["none"])
    host, port = base.split("//")[1].split(":")
    _proxy, pport = asyncio.run_coroutine_threadsafe(start_proxy(host, int(port), shaper), loop).result()
    url = f"http://127.0.0.1:{pport}"

    http = requests.Session()                       # keep-alive, as a browser does
    http.headers["Authorization"] = f"Bearer {patient_token}"

    def start_session():
        r = http.post(f"{url}/patient/me/ai-sessions", json={"side": "right"}, timeout=60)
        if r.status_code == 503:
            print(f"[n8b] SKIPPED: AI runtime not available ({r.json().get('detail')}). "
                  "Browser mode stays 'estimated' in the paper tables.")
            sys.exit(2)                             # 2 = skipped (the runner reports it, it is not a failure)
        r.raise_for_status()
        return r.json()["session_id"]

    sid = start_session()
    sessions = 1
    up0, down0 = shaper.bytes_up, shaper.bytes_down        # count only the frame loop
    sizes, rtts, answer_bytes, phases = [], [], [], {}
    rejected = 0
    t_start = time.perf_counter()
    while time.perf_counter() - t_start < args.duration:
        frame_start = time.perf_counter()
        # the frame the camera would show right now
        jpeg = jpegs[int((frame_start - t_start) * video_fps) % n_video]
        sent = time.perf_counter()
        r = http.post(f"{url}/patient/me/ai-sessions/{sid}/frame", data=jpeg,
                      headers={"Content-Type": "image/jpeg"}, timeout=25)
        took = (time.perf_counter() - sent) * 1000
        if r.status_code == 429:
            rejected += 1
            time.sleep(0.5)
            continue
        r.raise_for_status()
        sizes.append(len(jpeg))
        rtts.append(took)
        answer_bytes.append(len(r.content))
        phase = r.json().get("phase")
        phases[phase] = phases.get(phase, 0) + 1
        if phase in TERMINAL:                          # target reached: a new session, as the patient would
            http.post(f"{url}/patient/me/ai-sessions/{sid}/finish", timeout=30)
            sid = start_session()
            sessions += 1
            continue
        time.sleep(max(10, 60 - (time.perf_counter() - frame_start) * 1000) / 1000)
    elapsed = time.perf_counter() - t_start
    up, down = shaper.bytes_up - up0, shaper.bytes_down - down0
    try:
        http.delete(f"{url}/patient/me/ai-sessions/{sid}", timeout=30)
    except requests.RequestException:
        pass

    res = {
        "run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "video": Path(args.video).name, "duration_s": round(elapsed, 1), "frames": len(sizes),
        "frames_per_s": round(len(sizes) / elapsed, 2), "ai_sessions": sessions, "rate_limited": rejected,
        "jpeg_bytes": {"median": int(statistics.median(sizes)), "mean": int(statistics.mean(sizes)),
                       "p95": int(pct(sizes, 0.95))},
        "upload_kbps_on_wire": round(up * 8 / elapsed / 1000, 1),
        "upload_MB_per_min": round(up / elapsed * 60 / 1e6, 2),
        "download_kbps_on_wire": round(down * 8 / elapsed / 1000, 1),
        "http_overhead_bytes_per_frame": int(up / len(sizes) - statistics.mean(sizes)),
        "answer_bytes_median": int(statistics.median(answer_bytes)),
        "server_time_per_frame_ms": {"p50": round(pct(rtts, 0.5), 1), "p95": round(pct(rtts, 0.95), 1),
                                     "max": round(max(rtts), 1)},
        "phases": phases,
        "note": "Loopback link, so the round trip is the server's time per frame (pose estimation + endpoint). "
                "JPEG from OpenCV quality 70, the browser uses its own encoder at 0.7.",
    }
    OUT.mkdir(exist_ok=True)
    (OUT / "n8b_browser_upload.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    t = res["server_time_per_frame_ms"]
    L = ["# N8b browser mode, measured\n",
         f"Run {res['run_at']}. {res['video']} played in real time through the real "
         "/patient/me/ai-sessions/{id}/frame endpoint and MediaPipe worker, with the browser's loop "
         "(one frame in flight, at most one start per 60 ms). Bytes counted on the wire by a proxy, "
         "HTTP headers included, TLS not. Generated by experiments/n8b_browser_upload.py.\n",
         "| measure | value |", "|---|---|",
         f"| frames sent | {res['frames']} in {res['duration_s']} s ({res['frames_per_s']} frames/s) |",
         f"| JPEG size | median {res['jpeg_bytes']['median']} B (p95 {res['jpeg_bytes']['p95']} B) |",
         f"| upload on the wire | {res['upload_kbps_on_wire']} kbit/s ({res['upload_MB_per_min']} MB/min) |",
         f"| download on the wire | {res['download_kbps_on_wire']} kbit/s |",
         f"| HTTP overhead per frame | {res['http_overhead_bytes_per_frame']} B |",
         f"| server time per frame | p50 {t['p50']} ms, p95 {t['p95']} ms, max {t['max']} ms |",
         f"| AI sessions used | {res['ai_sessions']} (a new one after each completed set) |", "",
         res["note"]]
    (OUT / "n8b_browser_upload.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("\n".join(L[3:]))


if __name__ == "__main__":
    main()
