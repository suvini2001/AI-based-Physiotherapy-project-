"""The advice about the last rep ("bend further") must survive brief tracking gaps.

Runs ResearchSession.process_frame with the real counter, scorer and feedback code; only the
camera part (MediaPipe landmarks -> angle) is replaced, so MediaPipe is not needed."""
import contextlib
import io
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / 'backend')]
import ai_worker  # noqa: E402

JOINT = (12, 14, 16)                 # right shoulder, elbow, wrist
FPS = 8.0


class FakeExtractor:
    """Returns landmarks that are either all visible or all hidden for the next frame."""
    def __init__(self):
        self.visible = True

    def process_with_world(self, frame):
        norm = np.full((33, 4), 0.5)
        norm[:, 3] = 1.0 if self.visible else 0.0
        return norm, None


class FakePipeline:
    joint, thr, last_source = JOINT, 0.7, 'ML'

    def __init__(self):
        self.angle = 160.0

    def step(self, norm, world, fps):
        return norm, self.angle


@pytest.fixture
def session():
    import assessment.scorer as scorer
    from rep_counter import CycleRepCounter
    s = ai_worker.ResearchSession.__new__(ai_worker.ResearchSession)
    s.np, s.scorer, s.research_exercise = np, scorer, 'elbow_flexion'
    s.exercise, s.side, s.target = 'elbow_flexion', 'right', 20
    with contextlib.redirect_stdout(io.StringIO()):
        scorer.load(str(ROOT / 'templates' / 'elbow_flexion.json'), exercise='elbow_flexion')
    s.extractor, s.pipe = FakeExtractor(), FakePipeline()
    s.fsm = CycleRepCounter('elbow', rep_callback=s.on_rep, attempt_callback=s.on_incomplete)
    with contextlib.redirect_stdout(io.StringIO()):
        assert s.fsm.calibrate_from_signal(105 + 55 * np.cos(np.linspace(0, 2 * np.pi, 40)))
    s.phase, s.calibrated, s.calibration_angles = 'COUNT', True, []
    s.frames = s.valid_frames = 0
    s.last_time, s.last_visible_time, s.last_clean, s.last_rep = None, None, None, None
    s.feedback, s.rep_feedback, s.attempt_seq, s.attempt_msg = '', '', 0, None
    s.t = 5.0
    return s


def frame(s, angle=None, visible=True):
    if angle is not None:
        s.pipe.angle = angle
    s.extractor.visible = visible
    with contextlib.redirect_stdout(io.StringIO()):
        out = s.process_frame(None, s.t)
    s.t += 1 / FPS
    return out


def do_rep(s, depth):
    n = int(3 * FPS)
    for a in 160 - depth * 110 * (1 - np.cos(np.linspace(0, 2 * np.pi, n))) / 2:
        out = frame(s, float(a))
    for _ in range(int(FPS)):
        out = frame(s, 160.0)
    return out


def test_bend_further_survives_a_one_frame_tracking_blip(session):
    do_rep(session, 1.0)
    out = do_rep(session, 0.5)
    assert out['rep_count'] == 2 and 'bend your elbow a little further' in out['feedback']
    out = frame(session, visible=False)                     # one lost frame (a fast wrist, a flicker)
    assert 'bend your elbow a little further' in out['feedback']
    out = frame(session, 160.0)
    assert 'bend your elbow a little further' in out['feedback']


def test_longer_loss_warns_then_the_advice_comes_back(session):
    do_rep(session, 1.0)
    do_rep(session, 0.5)
    for _ in range(int(FPS)):                               # 1 s without the arm: warn the patient
        out = frame(session, visible=False)
    assert out['feedback'].startswith('Pose not visible') and out['phase'] == 'COUNT'
    out = frame(session, 160.0)                             # arm back: the advice returns
    assert 'bend your elbow a little further' in out['feedback']


def test_tracking_lost_still_ends_the_session(session):
    do_rep(session, 1.0)
    for _ in range(int(2 * FPS)):                           # 2 s without the arm
        out = frame(session, visible=False)
    assert out['phase'] == 'TRACKING_LOST'


def test_too_fast_message_reaches_the_patient(session):
    do_rep(session, 1.0)
    n = int(0.7 * FPS)
    for a in 160 - 110 * (1 - np.cos(np.linspace(0, 2 * np.pi, n))) / 2:
        out = frame(session, float(a))
    for _ in range(int(FPS)):
        out = frame(session, 160.0)
    assert out['rep_count'] == 1 and 'too fast' in out['feedback']


def test_not_straightening_is_shown_and_saved_on_the_rep(session):
    do_rep(session, 1.0)
    for a in list(np.linspace(160, 50, 12)) + list(np.linspace(50, 125, 12)) + [125.0] * 4:
        frame(session, float(a))                            # bends, then stops with the elbow still bent
    shown = []
    for a in np.linspace(125, 60, 8):                       # and starts the next bend from there
        shown.append(frame(session, float(a))['feedback'])
    assert any('straighten your arm fully' in m for m in shown)
    assert 'Incomplete extension — straighten your arm fully between reps' in session.last_rep['faults']
