"""Tests for live frame binary encoder/decoder."""
import pytest
from network.live_frame import encode_frame, decode_frame, FRAME_SIZE


def test_frame_is_20_bytes():
    frame = encode_frame(1.5, 90.0, "COUNT", 3)
    assert len(frame) == FRAME_SIZE


def test_round_trip_basic():
    frame = encode_frame(1.5, 90.0, "COUNT", 3)
    result = decode_frame(frame)
    assert result["state"] == "COUNT"
    assert result["rep_count"] == 3
    assert abs(result["joint_angle"] - 90.0) < 0.01
    assert result["fault"] is None


def test_round_trip_with_fault():
    frame = encode_frame(2.0, 45.5, "COUNT", 5, fault="body_sway")
    result = decode_frame(frame)
    assert result["fault"] == "body_sway"


def test_round_trip_all_states():
    for state in ["READY", "CALIB", "COUNT"]:
        frame = encode_frame(0.0, 0.0, state, 0)
        result = decode_frame(frame)
        assert result["state"] == state


def test_too_short_raises():
    with pytest.raises(ValueError, match="too short"):
        decode_frame(b"\x00" * 5)


def test_zero_rep_count():
    frame = encode_frame(0.0, 0.0, "READY", 0)
    result = decode_frame(frame)
    assert result["rep_count"] == 0


def test_max_rep_count():
    frame = encode_frame(0.0, 0.0, "COUNT", 65535)
    result = decode_frame(frame)
    assert result["rep_count"] == 65535

# ---- v1 fields added for the live channel (seq, level, more states, no-angle) ----
import math
import struct
from network.live_frame import FRAME_FORMAT, FAULT_OTHER, fault_code
from network.quality import QualityController, Window, classify, LEVELS, UP_AFTER


def test_seq_and_level_round_trip():
    r = decode_frame(encode_frame(1.0, 90.0, "COUNT", 2, seq=123456, level=2))
    assert r["seq"] == 123456 and r["level"] == 2


def test_missing_angle_is_nan_on_the_wire_and_none_decoded():
    frame = encode_frame(1.0, None, "TRACKING_LOST", 2)
    assert math.isnan(struct.unpack(FRAME_FORMAT, frame)[2])
    r = decode_frame(frame)
    assert r["joint_angle"] is None and r["state"] == "TRACKING_LOST"


def test_old_draft_frame_still_decodes():
    old = struct.pack("<BffBHB7x", 1, 2.0, 45.0, 2, 3, 1)       # reserved bytes all zero
    r = decode_frame(old)
    assert r["seq"] == 0 and r["level"] == 0 and r["fault"] == "elbow_too_low"


def test_unknown_fault_text_becomes_other():
    assert fault_code("Too fast") == FAULT_OTHER
    assert fault_code("body sway") == 2
    assert decode_frame(encode_frame(0, 1, "COUNT", 1, fault="Too fast"))["fault"] == "other"


def test_quality_rules():
    assert classify(Window(offered=10, dropped=3)) == "bad"
    assert classify(Window(offered=10, dropped=0, rtt_ms=100)) == "good"
    assert classify(Window(offered=10, dropped=1, rtt_ms=400)) == "ok"
    q = QualityController(level=3)
    for _ in range(UP_AFTER * 3):
        q.update(Window(offered=10, rtt_ms=50))
    assert q.level == 0 and LEVELS[0]["frame_hz"] == 10


def test_pacer_tolerates_jitter_but_caps_the_rate():
    from network.quality import Pacer
    import random
    rng = random.Random(1)
    p, sent, t = Pacer(), 0, 0.0
    for _ in range(600):                       # 60 s of a 10 Hz source with +-20 ms jitter
        t += 0.1 + rng.uniform(-0.02, 0.02)
        sent += p.ready(t, 10)
    assert sent >= 588                         # jitter alone loses (almost) nothing (>= 98%)
    p, sent, t = Pacer(), 0, 0.0
    for _ in range(600):                       # same source, 1 Hz allowed
        t += 0.1
        sent += p.ready(t, 1)
    assert 59 <= sent <= 62                    # long-run 1 Hz, plus a burst of at most two
