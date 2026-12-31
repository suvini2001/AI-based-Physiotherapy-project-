"""The web counter (CycleRepCounter) must give a reason instead of silently ignoring a movement."""
import contextlib
import io

import numpy as np

from rep_counter import CycleRepCounter

FPS = 8.0


def counter(kind):
    reasons = []
    c = CycleRepCounter(kind, attempt_callback=lambda a: reasons.append(a['reason']))
    signal = (105 + 55 * np.cos(np.linspace(0, 2 * np.pi, 40)) if kind == 'elbow'
              else 65 - 45 * np.cos(np.linspace(0, 2 * np.pi, 40)))
    with contextlib.redirect_stdout(io.StringIO()):
        assert c.calibrate_from_signal(signal)
    return c, reasons


def feed(c, angles, t0=0.0):
    for i, a in enumerate(angles):
        c.update(float(a), t0 + i / FPS)
    return t0 + len(angles) / FPS


def bend(seconds=3.0, lo=50.0, rest=160.0):
    n = int(seconds * FPS)
    return list(rest - (rest - lo) * (1 - np.cos(np.linspace(0, 2 * np.pi, n))) / 2) + [rest] * int(FPS)


def test_too_fast_movement_is_reported_not_silently_dropped():
    c, reasons = counter('elbow')
    t = feed(c, [160.0] * 8 + bend())
    feed(c, bend(seconds=0.7), t)
    assert c.rep_count == 1 and reasons == ['too_fast']


def test_small_jitter_gives_no_message():
    c, reasons = counter('elbow')
    feed(c, 160 + np.random.default_rng(0).normal(0, 4, 300))
    assert c.rep_count == 0 and reasons == []


def test_not_straightening_before_the_next_bend_is_reported_and_saved():
    c, reasons = counter('elbow')
    up_down = list(np.linspace(160, 50, 12)) + list(np.linspace(50, 125, 12)) + [125.0] * 4
    next_rep = list(np.linspace(125, 50, 12)) + list(np.linspace(50, 160, 12)) + [160.0] * 8
    feed(c, [160.0] * 8 + up_down + next_rep)
    assert c.rep_count == 2 and 'extend' in reasons
    assert c.reps[0]['return_faults'] == ['extend']


def test_not_lowering_before_the_next_raise_counts_both_and_is_reported():
    c, reasons = counter('shoulder')
    first = list(np.linspace(20, 110, 12)) + list(np.linspace(110, 60, 12)) + [60.0] * 3
    second = list(np.linspace(60, 110, 12)) + list(np.linspace(110, 20, 12)) + [20.0] * 8
    feed(c, [20.0] * 8 + first + second)
    assert c.rep_count == 2 and reasons == ['lower']
    assert c.reps[0]['return_faults'] == ['lower']
