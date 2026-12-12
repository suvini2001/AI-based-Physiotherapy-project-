"""
backend/replay.py — skeleton recordings a clinician can replay (Week 6).

Format "skeleton.v1" (contracts/skeleton_recording.v1.schema.json):
  {"format": "skeleton.v1", "exercise": "elbow_flexion", "side": "right",
   "joint_ids": [12, 14, 16], "fps": 10,
   "frames": [[t, angle_or_null, rep_count, state_code, [[i, x, y], ...]], ...]}

Where recordings come from
  * Browser sessions: the server already sees every measured frame
    (ai_routes.py). It keeps up to 10 frames a second and writes the file when
    the session is saved: <REPLAY_DIR>/<patient_id>/session-<id>.json.gz
  * Laptop / phone sessions: the device uploads the same JSON with the
    resumable chunk upload (sync.py), using the session_uuid as the upload_id.
    The assembled file may be plain or gzip JSON.
"""
import gzip
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from network.live_frame import STATE_MAP  # noqa: E402

RECORD_FPS = 10
MAX_FRAMES = 15 * 60 * RECORD_FPS          # 15 minutes, the longest AI session


def replay_dir() -> Path:
    d = Path(os.getenv("REPLAY_DIR", "./replays"))
    d.mkdir(parents=True, exist_ok=True)
    return d


def upload_dir() -> Path:
    return Path(os.getenv("UPLOAD_DIR", "./uploads_chunks"))


class Recorder:
    """Collects frames during one session, at most RECORD_FPS per second."""

    def __init__(self):
        self.frames = []
        self.last_t = None
        self.joint_ids = None

    def add(self, result: dict):
        t = result.get("timestamp")
        if t is None or len(self.frames) >= MAX_FRAMES:
            return
        if self.last_t is not None and t - self.last_t < 1.0 / RECORD_FPS * 0.9:
            return
        self.last_t = t
        if result.get("joint_ids"):
            self.joint_ids = result["joint_ids"]
        angle = result.get("joint_angle")
        self.frames.append([
            round(float(t), 3),
            None if angle is None else round(float(angle), 1),
            int(result.get("rep_count") or 0),
            STATE_MAP.get(result.get("phase") or "READY", 0),
            result.get("landmarks") or [],
        ])


def _session_file(patient_id: int, session_id: int) -> Path:
    folder = replay_dir() / str(int(patient_id))
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"session-{int(session_id)}.json.gz"


def save(patient_id: int, session_id: int, recorder: Recorder, exercise=None, side=None):
    if not recorder or not recorder.frames:
        return None
    doc = {"format": "skeleton.v1", "exercise": exercise, "side": side,
           "joint_ids": recorder.joint_ids, "fps": RECORD_FPS, "frames": recorder.frames}
    path = _session_file(patient_id, session_id)
    tmp = path.with_suffix(".tmp")
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        json.dump(doc, f, separators=(",", ":"))
    tmp.replace(path)
    return path


def _read_any(path: Path):
    raw = path.read_bytes()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    doc = json.loads(raw.decode("utf-8"))
    if not isinstance(doc, dict) or doc.get("format") != "skeleton.v1" or not isinstance(doc.get("frames"), list):
        return None
    return doc


def load(session) -> dict | None:
    """Find the recording for a stored session, or None."""
    candidates = [_session_file(session.patient_id, session.id)]
    if session.session_uuid:
        safe = "".join(c for c in session.session_uuid if c.isalnum() or c in "-_")[:64]
        if safe:
            candidates.append(upload_dir() / str(int(session.patient_id)) / safe / "assembled.bin")
    for path in candidates:
        if path.is_file():
            try:
                doc = _read_any(path)
            except (OSError, ValueError):
                doc = None
            if doc is not None:
                return doc
    return None
