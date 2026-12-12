"""
experiments/n8_data_volume.py — N8: how much data does the network layer use?

Paper claim (contribution 5): the network layer sends compact telemetry, never
video, and its data volume is measured. This script measures it.

  A. Live telemetry per quality level (0-3), real server, pinned level, bytes
     counted on the wire (WebSocket framing included, TLS not) and per message
     type at the application level. Same synthetic 22-landmark skeleton the
     real pipeline sends.
  B. Browser configuration for comparison: it uploads a 640x480 JPEG per
     frame. Sizes are measured by encoding real frames of a video (default:
     Project-demo.mp4) the way the browser does (letterbox to 640x480, JPEG
     quality 0.7).
  C. Stored data: one session record (the /api/sync body) for 5-50 reps, and
     one minute of skeleton recording (skeleton.v1), raw and gzip.
  D. A month of use for one patient under stated assumptions.

Run:  python experiments/n8_data_volume.py                (60 s per level)
      python experiments/n8_data_volume.py --duration 20 --video data/my_clip.mp4
Writes results_network/n8_data_volume.md and .json.
"""
import argparse
import asyncio
import gzip
import json
import math
import statistics
import sys
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "experiments"))
OUT = ROOT / "results_network"

from e3_live_monitoring import PROFILES, accounts, pose_at, real_pose_frames, run_profile, start_local_server, synthetic_pose  # noqa: E402


# ---------------------------------------------------------------- A. live telemetry
async def live_per_level(duration):
    workdir = Path(tempfile.mkdtemp(prefix="n8-"))
    base, pw, _srv = start_local_server(workdir)
    loop = asyncio.get_running_loop()
    rows = []
    for level in (0, 1, 2, 3):
        p_tok, pid, c_tok = await loop.run_in_executor(None, accounts, base, pw)
        row, _ = await run_profile(base, "none", PROFILES["none"], duration, p_tok, pid, c_tok,
                                   verbose=False, fixed_level=level)
        rows.append({
            "level": level,
            "frames_per_s": row["frames_per_s_delivered"],
            "wire_kB_per_min": row["doctor_wire_kB_per_min"],
            "kbit_per_s": row["doctor_kbps"],
            "frames_kB_per_min": row["doctor_app_frames_kB_per_min"],
            "skeleton_kB_per_min": row["doctor_app_pose_kB_per_min"],
            "events_kB_per_min": row["doctor_app_events_kB_per_min"],
            "control_kB_per_min": row["doctor_app_control_kB_per_min"],
            "publisher_kB_per_min": row["publisher_wire_kB_per_min"],
            "publisher_kbit_per_s": row["publisher_kbps"],
            "uncompressed_kB_per_min": row["doctor_app_kB_per_min"],
            "reps_delivered": f"{row['reps_delivered']}/{row['reps_sent']}",
        })
        print(f"[n8] level {level}: {row['doctor_wire_kB_per_min']} kB/min on the wire "
              f"({row['doctor_kbps']} kbit/s), {row['frames_per_s_delivered']} frames/s")
    return rows


# ---------------------------------------------------------------- B. browser JPEG upload
def jpeg_sizes(video, samples=300, quality=70):
    try:
        import cv2
        import numpy as np
    except ImportError:
        return {"error": "opencv-python not installed"}
    if not video or not Path(video).is_file():
        return {"error": f"video not found: {video}"}
    cap = cv2.VideoCapture(str(video))
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
    if n <= 0:
        return {"error": "could not read video"}
    picks = sorted({int(i * n / samples) for i in range(samples)})
    sizes = []
    for i in picks:
        cap.set(cv2.CAP_PROP_POS_FRAMES, i)
        ok, frame = cap.read()
        if not ok:
            continue
        h, w = frame.shape[:2]
        scale = min(640 / w, 480 / h)
        nw, nh = int(w * scale), int(h * scale)
        canvas = np.zeros((480, 640, 3), dtype=np.uint8)               # black letterbox, as the browser does
        canvas[(480 - nh) // 2:(480 - nh) // 2 + nh, (640 - nw) // 2:(640 - nw) // 2 + nw] = cv2.resize(frame, (nw, nh))
        ok, buf = cv2.imencode(".jpg", canvas, [cv2.IMWRITE_JPEG_QUALITY, quality])
        if ok:
            sizes.append(len(buf))
    cap.release()
    if not sizes:
        return {"error": "no frames decoded"}
    med = statistics.median(sizes)
    return {
        "video": str(Path(video).name), "frames_sampled": len(sizes), "jpeg_quality": quality,
        "median_bytes": int(med), "mean_bytes": int(statistics.mean(sizes)),
        "p95_bytes": int(sorted(sizes)[int(0.95 * (len(sizes) - 1))]),
        "kB_per_min": {fps: round(med * fps * 60 / 1000, 1) for fps in (10, 17, 20)},
        "kbit_per_s": {fps: round(med * fps * 8 / 1000, 1) for fps in (10, 17, 20)},
    }


def browser_response_bytes():
    """Approximate size of the server's answer to each browser frame (one ai_worker snapshot)."""
    snap = dict(landmarks=synthetic_pose(95.0), joint_ids=[12, 14, 16], attempt_seq=3, attempt_msg=None,
                source="research_pipeline", is_simulation=False, phase="COUNT", joint_angle=95.37,
                tracking=True, rep_count=4, target_reps=10, state="FLEXING",
                feedback="Good. Keep your elbow by your side.", timestamp=31.204, angle_source="ML",
                calibrated=True, last_rep=dict(rep_number=4, max_angle=158.2, min_angle=52.1, rom=106.1,
                                               duration_s=2.6, quality_score=84.0, faults=[]))
    return len(json.dumps(snap).encode())


# ---------------------------------------------------------------- C. stored data
def session_record(reps):
    return {"session_uuid": str(uuid.uuid4()), "exercise": "elbow_flexion", "total_reps": reps,
            "mean_rom": 96.4, "mean_quality": 81.5, "date": "2026-12-12T09:30:00+05:30", "prescription_version": 3,
            "reps": [{"rep_number": i + 1, "max_angle": 150.2, "min_angle": 55.1, "rom": 95.1, "duration_s": 3.1,
                      "quality_score": 82.0, "faults": ["elbow_too_low"] if i % 4 == 3 else []} for i in range(reps)]}


def stored_sizes():
    rows = []
    for reps in (5, 10, 20, 50):
        body = json.dumps({"sessions": [session_record(reps)]}, separators=(",", ":")).encode()
        rows.append({"reps": reps, "json_bytes": len(body), "gzip_bytes": len(gzip.compress(body))})
    frames = []
    for i in range(600):                                   # one minute at 10 frames per second
        angle = 160 - 110 * abs(math.sin(i / 10 * math.pi / 2.5))
        frames.append([round(i / 10, 3), round(angle, 1), int(i / 25), 2, pose_at(i, angle)])
    rec = json.dumps({"format": "skeleton.v1", "exercise": "elbow_flexion", "side": "right",
                      "joint_ids": [12, 14, 16], "fps": 10, "frames": frames}, separators=(",", ":")).encode()
    return {"session_records": rows,
            "skeleton_minute": {"json_bytes": len(rec), "gzip_bytes": len(gzip.compress(rec))}}


# ---------------------------------------------------------------- D. per month
def per_month(live, jpeg, stored, sessions_per_week, minutes, reps):
    sessions = sessions_per_week * 52 / 12
    rec = next((r["json_bytes"] for r in stored["session_records"] if r["reps"] == reps),
               stored["session_records"][1]["json_bytes"])
    lvl0 = next(r for r in live if r["level"] == 0) if live else None
    out = {"assumptions": {"sessions_per_month": round(sessions, 1), "minutes_per_session": minutes,
                           "reps_per_session": reps, "live_view_open": "whole session (worst case)"}}
    out["laptop_sync_MB"] = round(sessions * rec / 1e6, 3)
    if lvl0:
        out["laptop_live_upload_MB"] = round(sessions * minutes * lvl0["publisher_kB_per_min"] / 1000, 2)
        out["doctor_live_download_MB"] = round(sessions * minutes * lvl0["wire_kB_per_min"] / 1000, 2)
    out["skeleton_recordings_gzip_MB"] = round(sessions * minutes * stored["skeleton_minute"]["gzip_bytes"] / 1e6, 2)
    if "kB_per_min" in jpeg:
        out["browser_mode_upload_MB_at_17fps"] = round(sessions * minutes * jpeg["kB_per_min"][17] / 1000, 1)
    return out


def write(result):
    OUT.mkdir(exist_ok=True)
    (OUT / "n8_data_volume.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    L = ["# N8 data volume\n", f"Run {result['run_at']}. Generated by experiments/n8_data_volume.py.\n",
         "## A. Live telemetry per quality level (pinned)\n",
         f"Skeleton content: {result['skeleton_source']}. 'On the wire' = WebSocket bytes after per-message "
         "compression, framing included, TLS not included.\n",
         "| level | frames/s | doctor receives | kbit/s | patient sends | kbit/s | before compression: frames / skeleton / events / control (kB/min) |",
         "|---|---|---|---|---|---|---|"]
    for r in result["live"]:
        L.append(f"| {r['level']} | {r['frames_per_s']} | {r['wire_kB_per_min']} kB/min | {r['kbit_per_s']} | "
                 f"{r['publisher_kB_per_min']} kB/min | {r['publisher_kbit_per_s']} | {r['frames_kB_per_min']} / "
                 f"{r['skeleton_kB_per_min']} / {r['events_kB_per_min']} / {r['control_kB_per_min']} |")
    L.append("")
    j = result["browser_jpeg"]
    L.append("## B. Browser configuration (uploads camera frames) for comparison\n")
    if "error" in j:
        L.append(f"Not measured: {j['error']}\n")
    else:
        L.append(f"Median JPEG {j['median_bytes']} bytes (mean {j['mean_bytes']}, p95 {j['p95_bytes']}) from "
                 f"{j['frames_sampled']} frames of {j['video']}, 640x480, quality {j['jpeg_quality']}.\n")
        L.append("| frames/s | upload | kbit/s |\n|---|---|---|")
        for fps in (10, 17, 20):
            L.append(f"| {fps} | {j['kB_per_min'][fps]} kB/min | {j['kbit_per_s'][fps]} |")
        L.append(f"\nEach frame's answer from the server is about {result['browser_response_bytes']} bytes.\n")
    st = result["stored"]
    L.append("## C. Stored data\n\n| session record | JSON | gzip |\n|---|---|---|")
    for r in st["session_records"]:
        L.append(f"| {r['reps']} reps | {r['json_bytes']} B | {r['gzip_bytes']} B |")
    L.append(f"\nOne minute of skeleton recording (10 frames/s, {result['skeleton_source']}): "
             f"{st['skeleton_minute']['json_bytes']} B JSON, {st['skeleton_minute']['gzip_bytes']} B gzip.\n")
    m = result["month"]
    L.append("## D. One patient, one month\n")
    L.append("Assumptions: " + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in m["assumptions"].items()) + ".\n")
    L.append("| item | MB per month |\n|---|---|")
    for k, v in m.items():
        if k != "assumptions":
            L.append(f"| {k.replace('_', ' ')} | {v} |")
    (OUT / "n8_data_volume.md").write_text("\n".join(L) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description="N8: data volume of the network layer")
    ap.add_argument("--duration", type=float, default=60, help="seconds per quality level")
    ap.add_argument("--video", default=str(ROOT / "Project-demo.mp4"))
    ap.add_argument("--sessions-per-week", type=float, default=7)
    ap.add_argument("--minutes", type=float, default=5)
    ap.add_argument("--reps", type=int, default=10)
    args = ap.parse_args()

    live = asyncio.run(live_per_level(args.duration))
    jpeg = jpeg_sizes(args.video)
    stored = stored_sizes()
    result = {"run_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "skeleton_source": "data/elbow_A_landmarks.npy (real)" if real_pose_frames() else "synthetic with noise",
              "duration_per_level_s": args.duration, "live": live, "browser_jpeg": jpeg,
              "browser_response_bytes": browser_response_bytes(), "stored": stored,
              "month": per_month(live, jpeg, stored, args.sessions_per_week, args.minutes, args.reps)}
    write(result)
    print(f"[n8] written {OUT / 'n8_data_volume.md'}")


if __name__ == "__main__":
    main()
