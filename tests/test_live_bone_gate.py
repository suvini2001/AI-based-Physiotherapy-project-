"""The live bone-length gate must compare a frame with the recent frames, not with itself."""
import numpy as np
import pytest

pytest.importorskip("mediapipe")      # demo_cv imports MediaPipe; without it, skip instead of stopping the whole run
from demo_cv import AnglePipeline  # noqa: E402


def _frame(forearm=0.25):
    world = np.zeros((33, 4))
    world[:, 3] = 1.0
    world[11, :3], world[12, :3] = [0.2, 0.0, 0.0], [-0.2, 0.0, 0.0]
    world[14, :3] = [-0.2, 0.30, 0.0]
    world[16, :3] = [-0.2 + forearm, 0.30, 0.0]
    norm = np.full((33, 4), 0.5)
    norm[:, 3] = 1.0
    norm[12, :2], norm[14, :2], norm[16, :2] = [0.4, 0.3], [0.4, 0.5], [0.5, 0.5]
    return norm, world


def _run(lengths):
    pipe = AnglePipeline([12, 14, 16], "C", (640, 480), fps=30, thr=0.70, max_gap=5, side="right")
    return [pipe.step(*_frame(x))[1] is not None for x in lengths]


def test_wrong_forearm_length_is_rejected_then_recovers():
    kept = _run([0.25] * 10 + [2.7] + [0.25] * 3)
    assert kept == [True] * 10 + [False] + [True] * 3


def test_normal_variation_is_kept():
    assert all(_run([0.25, 0.27, 0.24, 0.26, 0.25, 0.28, 0.23, 0.26]))
