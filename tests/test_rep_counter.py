"""Synthetic-signal tests for rep_counter.CycleRepCounter (web app counter)."""
import numpy as np
import pytest

from rep_counter import CycleRepCounter

FPS = 8.0  # roughly the browser frame rate


def calibrated(kind):
    c = CycleRepCounter(kind)
    if kind == 'elbow':   # straight ~160, fully bent ~50
        sig = 105 + 55 * np.cos(np.linspace(0, 2 * np.pi, 40))
    else:                 # lowered ~20, raised ~120
        sig = 70 - 50 * np.cos(np.linspace(0, 2 * np.pi, 40))
    assert c.calibrate_from_signal(sig)
    return c


def feed(c, angles, t0=0.0, fps=FPS):
    events = []
    for i, a in enumerate(angles):
        t = t0 + i / fps
        _, done = c.update(a, t)
        events.append((t, done, c.rep_count))
    return events, t0 + len(angles) / fps


def elbow_rep(depth=1.0, seconds=3.0, rest=160.0, bent=50.0, fps=FPS):
    """Straight -> bend to `depth` share of the range -> straight."""
    n = int(seconds * fps)
    phase = np.linspace(0, 2 * np.pi, n)
    return list(rest - (rest - bent) * depth * (1 - np.cos(phase)) / 2)


def still(angle, seconds, noise=0.0, fps=FPS, seed=0):
    rng = np.random.default_rng(seed)
    return list(angle + rng.normal(0, noise, int(seconds * fps)))


def test_no_reps_from_a_still_arm_with_jitter():
    c = calibrated('elbow')
    feed(c, still(158, 20, noise=4.0))
    assert c.rep_count == 0


def test_full_rep_counted_only_after_the_arm_comes_back():
    c = calibrated('elbow')
    angles = still(160, 1) + elbow_rep(1.0, 3.0) + still(160, 1)
    events, _ = feed(c, angles)
    first = next(t for t, done, _ in events if done)
    # bottom of the rep is at 1 s + 1.5 s; the count must come after that, on the way back
    assert first > 2.5
    assert c.rep_count == 1 and c.reps[0]['partial'] is False
    assert c.reps[0]['completion_pct'] >= 85


def test_partial_rep_is_counted_with_completion():
    c = calibrated('elbow')
    feed(c, still(160, 1) + elbow_rep(0.5, 3.0) + still(160, 1))
    assert c.rep_count == 1
    rep = c.reps[0]
    assert rep['partial'] is True and 40 <= rep['completion_pct'] <= 60


def test_several_reps_with_noise_count_exactly():
    c = calibrated('elbow')
    angles = still(160, 1, noise=3)
    for depth in (1.0, 0.6, 0.9, 0.4):
        angles += elbow_rep(depth, 3.0) + still(160, 1, noise=3)
    noisy = list(np.array(angles) + np.random.default_rng(1).normal(0, 3, len(angles)))
    feed(c, noisy)
    assert c.rep_count == 4
    assert [r['partial'] for r in c.reps] == [False, True, False, True]


def test_tiny_or_too_fast_movements_are_ignored():
    c = calibrated('elbow')
    feed(c, still(160, 1) + elbow_rep(0.08, 2.0) + still(160, 1))   # ~9 degrees
    assert c.rep_count == 0
    feed(c, elbow_rep(1.0, 0.5) + still(160, 1), t0=10)               # 0.5 s jerk
    assert c.rep_count == 0


def test_rest_position_offset_from_calibration_still_counts():
    c = calibrated('elbow')
    # patient rests with the elbow a little bent (145 instead of 160)
    feed(c, still(145, 1) + elbow_rep(1.0, 3.0, rest=145) + still(145, 1) + elbow_rep(1.0, 3.0, rest=145) + still(145, 1))
    assert c.rep_count == 2


def test_shoulder_direction():
    c = calibrated('shoulder')
    n = int(3 * FPS)
    up = list(20 + 100 * (1 - np.cos(np.linspace(0, 2 * np.pi, n))) / 2)
    half = list(20 + 50 * (1 - np.cos(np.linspace(0, 2 * np.pi, n))) / 2)
    feed(c, still(20, 1) + up + still(20, 1) + half + still(20, 1))
    assert c.rep_count == 2
    assert c.reps[0]['partial'] is False and c.reps[1]['partial'] is True
    assert c.rom_check_params()['kind'] == 'raise'


def test_bigger_movement_becomes_new_goal():
    c = calibrated('elbow')
    feed(c, still(160, 1) + elbow_rep(1.0, 3.0, bent=20) + still(160, 1))
    assert c.reps[0]['completion_pct'] == 100
    assert c.end_angle < 30


def test_uncalibrated_counts_nothing():
    c = CycleRepCounter('elbow')
    feed(c, elbow_rep(1.0, 3.0) * 3)
    assert c.rep_count == 0


def test_rejects_unknown_exercise():
    with pytest.raises(ValueError):
        CycleRepCounter('knee')
