"""
network/live_frame.py
Binary encoder/decoder for live frames.
Version 1 — 20-byte fixed format (see Formats.md, section "Live frame").

Layout (little-endian):
  0   uint8    version      always 1
  1   float32  timestamp    seconds since session start
  5   float32  joint_angle  degrees; NaN = no angle this frame (person not tracked)
  9   uint8    state        see STATE_MAP
  10  uint16   rep_count
  12  uint8    fault        see FAULT_MAP
  13  uint32   seq          frame counter from the publisher, 0 = not set
  17  uint8    level        quality level the publisher is sending at (0-3)
  18  2 bytes  reserved     zero

Bytes 13-19 were "reserved, zero" in the first draft. A decoder from that draft
still works: it ignores them, and a zero seq/level means "not set".
"""
import math
import struct

FRAME_FORMAT = "<BffBHBIB2x"
FRAME_SIZE = 20
FRAME_VERSION = 1
assert struct.calcsize(FRAME_FORMAT) == FRAME_SIZE

# State codes
STATE_READY = 0
STATE_CALIB = 1
STATE_COUNT = 2
STATE_COMPLETE = 3
STATE_TRACKING_LOST = 4
STATE_CALIBRATION_FAILED = 5

# Fault codes
FAULT_NONE = 0
FAULT_ELBOW_TOO_LOW = 1
FAULT_BODY_SWAY = 2
FAULT_INCOMPLETE_ROM = 3
FAULT_OTHER = 255          # a fault the table does not list yet; text goes in an event

FAULT_MAP = {
    "elbow_too_low": FAULT_ELBOW_TOO_LOW,
    "body_sway": FAULT_BODY_SWAY,
    "incomplete_rom": FAULT_INCOMPLETE_ROM,
}

STATE_MAP = {
    "READY": STATE_READY,
    "CALIB": STATE_CALIB,
    "COUNT": STATE_COUNT,
    "COMPLETE": STATE_COMPLETE,
    "TRACKING_LOST": STATE_TRACKING_LOST,
    "CALIBRATION_FAILED": STATE_CALIBRATION_FAILED,
}
_STATE_NAMES = {v: k for k, v in STATE_MAP.items()}
_FAULT_NAMES = {v: k for k, v in FAULT_MAP.items()}
_FAULT_NAMES[FAULT_OTHER] = "other"


def fault_code(fault) -> int:
    """Map a fault name (or free text from the pipeline) to its code."""
    if not fault:
        return FAULT_NONE
    key = str(fault).strip().lower().replace(" ", "_")
    return FAULT_MAP.get(key, FAULT_OTHER)


def encode_frame(timestamp: float, joint_angle, state: str,
                 rep_count: int, fault: str | None = None,
                 seq: int = 0, level: int = 0) -> bytes:
    """Encode one live frame to 20 bytes. joint_angle=None is sent as NaN."""
    angle = float("nan") if joint_angle is None else float(joint_angle)
    return struct.pack(
        FRAME_FORMAT,
        FRAME_VERSION,
        float(timestamp),
        angle,
        STATE_MAP.get(state, STATE_READY),
        max(0, min(65535, int(rep_count))),
        fault_code(fault),
        int(seq) & 0xFFFFFFFF,
        max(0, min(3, int(level))),
    )


def decode_frame(data: bytes) -> dict:
    """Decode 20 bytes back to a dict. Raises ValueError on a bad frame."""
    if len(data) < FRAME_SIZE:
        raise ValueError(f"Frame too short: {len(data)} bytes, expected {FRAME_SIZE}")

    version, timestamp, joint_angle, state_code, rep_count, fcode, seq, level = struct.unpack(
        FRAME_FORMAT, data[:FRAME_SIZE]
    )
    if version != FRAME_VERSION:
        raise ValueError(f"Unknown frame version: {version}")

    return {
        "version": version,
        "timestamp": round(timestamp, 3),
        "joint_angle": None if math.isnan(joint_angle) else round(joint_angle, 2),
        "state": _STATE_NAMES.get(state_code, "READY"),
        "rep_count": rep_count,
        "fault": _FAULT_NAMES.get(fcode) if fcode != FAULT_NONE else None,
        "seq": seq,
        "level": level,
    }
