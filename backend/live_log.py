"""
backend/live_log.py
Frame-age and RTT measurements from the live channel, for the E3 experiment.

Every time is a SERVER time. The phone's clock is never used to measure delay,
because phone and server clocks can be seconds apart (Concept 11).

kind = "window"  one row per connection per second:
                 frames sent, frames dropped (replaced by a newer one),
                 frame age p50/p95 (ms from the server receiving the frame to
                 the server sending it on), heartbeat RTT, quality level
kind = "frame"   one row per frame sent (only when LIVE_LOG_FRAMES=1)
kind = "event"   connect / disconnect / level change

The doctor's real delay is about: frame_age + RTT/2 (one network leg).
"""
import csv
import os
import threading
from datetime import datetime, timezone

COLUMNS = ["iso_time", "kind", "patient_id", "conn", "role", "seq",
           "frame_age_ms", "frame_age_p50_ms", "frame_age_p95_ms", "rtt_ms",
           "level", "sent", "dropped", "detail"]

_lock = threading.Lock()


def log_path() -> str:
    return os.environ.get("LIVE_LOG_PATH", "live_frame_log.csv")


def enabled() -> bool:
    return os.environ.get("LIVE_LOG", "1") != "0"


def per_frame() -> bool:
    return os.environ.get("LIVE_LOG_FRAMES", "0") == "1"


def _write(row: dict):
    if not enabled():
        return
    path = log_path()
    with _lock:
        new = not os.path.exists(path) or os.path.getsize(path) == 0
        with open(path, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore")
            if new:
                w.writeheader()
            w.writerow({"iso_time": datetime.now(timezone.utc).isoformat(), **row})


def _r(v, nd=1):
    return "" if v is None else round(float(v), nd)


def log_window(patient_id, conn, role, sent, dropped, p50, p95, rtt_ms, level):
    _write({"kind": "window", "patient_id": patient_id, "conn": conn, "role": role,
            "frame_age_p50_ms": _r(p50), "frame_age_p95_ms": _r(p95), "rtt_ms": _r(rtt_ms),
            "level": level, "sent": sent, "dropped": dropped})


def log_frame(patient_id, conn, seq, frame_age_ms, level):
    if per_frame():
        _write({"kind": "frame", "patient_id": patient_id, "conn": conn, "role": "subscriber",
                "seq": seq, "frame_age_ms": _r(frame_age_ms, 2), "level": level})


def log_event(patient_id, conn, role, detail, level=""):
    _write({"kind": "event", "patient_id": patient_id, "conn": conn, "role": role,
            "level": level, "detail": detail})
