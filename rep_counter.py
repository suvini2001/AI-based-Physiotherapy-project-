"""
rep_counter.py - cycle-based repetition counter for the web app.

Why this exists (the original exercise_state.py FSM is unchanged and still used
by demo_cv.py):

  * A rep is counted only when the patient has gone OUT and come BACK, i.e. after
    the rep is finished, never part-way through.
  * Small jitter in the angle signal cannot create a rep: the arm must leave its
    resting position by at least LEAVE_ABS_DEG (and LEAVE_FRACTION of the
    calibrated range) and the movement must last at least MIN_REP_S.
  * Incomplete reps ARE counted. Each rep records how far it went compared with
    the patient's own calibrated range (completion_pct), and the scorer adds the
    usual "bend further / raise higher" fault, so the patient gets feedback.

Interface matches ElbowFSM / ShoulderFSM where backend/ai_worker.py uses it:
calibrate_from_signal, update, rep_count, reps, incomplete_attempts, state,
rom_check_params, summary.
"""

import numpy as np

from exercise_state import MIN_CALIB_SAMPLES, RANGE_TOLERANCE, RANGE_FRACTION

LEAVE_ABS_DEG = 15.0     # must move at least this far from rest to start a rep
LEAVE_FRACTION = 0.20    # ...and at least this share of the calibrated range
RETURN_ABS_DEG = 10.0    # back within this of the starting position = rep done
RETURN_FRACTION = 0.35   # ...or back to within 35% of the rep's own excursion
MIN_REP_S = 0.8          # faster than this is a jerk or noise, not a rep
REST_WINDOW_S = 2.5      # resting position is estimated from this much recent history
REST_PERCENTILE = 20     # low percentile: ignores the start of a slow movement and single noisy frames
MAX_REP_S = 30.0         # a "rep" longer than this is abandoned, not counted
SMOOTH_N = 3             # median of the last N angles: one bad frame cannot start or end a rep
FULL_REP = 0.85          # completion at or above this counts as a full-range rep
FAST_MIN_SHARE = 0.5     # a too-quick movement this big (share of the range) is reported, not ignored


class CycleRepCounter:
    def __init__(self, exercise, rep_callback=None, attempt_callback=None):
        if exercise not in ('elbow', 'shoulder'):
            raise ValueError('exercise must be "elbow" or "shoulder"')
        self.EXERCISE = 'elbow_flexion' if exercise == 'elbow' else 'shoulder_abduction'
        # Elbow flexion makes the angle smaller; shoulder abduction makes it larger.
        self._sign = -1.0 if exercise == 'elbow' else 1.0
        self.rep_callback = rep_callback
        # Partial reps are counted (rep_callback). attempt_callback reports what is not counted or
        # needs advice: reason 'too_fast' (a real movement too quick to count) and 'extend'/'lower'
        # (the next rep started before the arm got back to its resting position).
        self.attempt_callback = attempt_callback
        self.state = 'IDLE'
        self.rep_count = 0
        self.reps = []
        self.incomplete_attempts = []
        self.start_angle = None   # calibrated resting angle (straight elbow / lowered arm)
        self.end_angle = None     # calibrated furthest angle (bent elbow / raised arm)
        self._idle = []           # (t, excursion, angle, landmarks) while resting
        self._rep = []            # same, during the current rep
        self._rep_base = 0.0
        self._rep_start = None
        self._peak = 0.0
        self._recent = []         # last SMOOTH_N raw angles

    # ── calibration ─────────────────────────────────────────────────
    def calibrate_from_signal(self, angle_signal, fps=30.0):
        finite = np.asarray(angle_signal, dtype=float)
        finite = finite[np.isfinite(finite)]
        if len(finite) < MIN_CALIB_SAMPLES:
            return False
        lo, hi = float(np.percentile(finite, 5)), float(np.percentile(finite, 95))
        if hi - lo < 30:
            return False
        if self._sign < 0:
            self.start_angle, self.end_angle = hi, lo
        else:
            self.start_angle, self.end_angle = lo, hi
        return True

    @property
    def calibrated(self):
        return self.start_angle is not None

    def full_range(self):
        return abs(self.end_angle - self.start_angle)

    def _excursion(self, angle):
        """Degrees moved from the calibrated rest position towards the exercise goal."""
        return self._sign * (angle - self.start_angle)

    # ── per-frame update ────────────────────────────────────────────
    def update(self, angle_deg, timestamp_s, landmarks=None):
        if not self.calibrated or angle_deg is None or not np.isfinite(angle_deg):
            return self.state, False
        lm = (np.full((33, 4), np.nan) if landmarks is None
              else np.array(landmarks, dtype=float, copy=True))
        self._recent = (self._recent + [float(angle_deg)])[-SMOOTH_N:]
        e = self._excursion(float(np.median(self._recent)))
        sample = (float(timestamp_s), e, float(angle_deg), lm)
        leave = max(LEAVE_ABS_DEG, LEAVE_FRACTION * self.full_range())

        if self.state == 'IDLE':
            self._idle.append(sample)
            cutoff = timestamp_s - REST_WINDOW_S
            self._idle = [s for s in self._idle if s[0] >= cutoff]
            # Resting position = low percentile of the recent window (robust to noisy frames
            # and to the slow start of a movement). A rep starts only when the last two
            # frames are both clearly away from it.
            base = float(np.percentile([s[1] for s in self._idle], REST_PERCENTILE))
            if len(self._idle) >= 3 and all(s[1] - base >= leave for s in self._idle[-2:]):
                # the rep began at the last frame that was still near the resting position
                start_i = max((i for i, s in enumerate(self._idle) if s[1] - base <= 0.25 * leave), default=0)
                self.state = 'MOVING'
                self._rep = self._idle[start_i:]
                self._rep_base, self._rep_start = base, self._idle[start_i][0]
                self._check_returned(base, timestamp_s)
                self._peak = max(s[1] for s in self._rep)
                self._valley_i = None
                self._idle = []
            return self.state, False

        # MOVING
        self._rep.append(sample)
        if e >= self._peak:
            self._peak, self._valley_i = e, None
        elif self._valley_i is None or e < self._rep[self._valley_i][1]:
            self._valley_i = len(self._rep) - 1          # lowest point since the peak
        if timestamp_s - self._rep_start > MAX_REP_S:
            self._reset(sample)
            return self.state, False
        back_within = max(RETURN_ABS_DEG, RETURN_FRACTION * (self._peak - self._rep_base))
        if e - self._rep_base <= back_within:
            counted = self._finish(timestamp_s)
            self._reset(sample)
            return self.state, counted
        # Turned back part-way, then went again without getting back to rest: the patient started
        # the next rep early. Count this one, say why it was cut short, start the next from the turn.
        if self._valley_i is not None:
            valley = self._rep[self._valley_i]
            if self._peak - valley[1] >= leave and e - valley[1] >= leave:
                next_rep = self._rep[self._valley_i:]
                self._rep = self._rep[:self._valley_i + 1]
                counted = self._finish(valley[0])
                if counted:
                    self._check_returned(valley[1], timestamp_s)
                self.state, self._rep, self._valley_i = 'MOVING', next_rep, None
                self._rep_base, self._rep_start = valley[1], valley[0]
                self._peak = max(s[1] for s in next_rep)
                return self.state, counted
        return self.state, False

    def _reset(self, sample):
        self.state = 'IDLE'
        self._rep = []
        self._valley_i = None
        self._rep_start = None
        self._peak = 0.0
        self._idle = [sample]

    def _attempt(self, reason, timestamp_s, **extra):
        if self.attempt_callback:
            self.attempt_callback({'reason': reason, 'timestamp': round(timestamp_s, 2), **extra})

    def _check_returned(self, base, timestamp_s):
        """A new rep starting from a position short of the calibrated rest means the last rep
        never got back (did not straighten the elbow / lower the arm): advise, and note it on that rep."""
        if not self.reps or base <= self.range_tolerance():
            return
        reason = 'extend' if self.EXERCISE == 'elbow_flexion' else 'lower'
        last = self.reps[-1]
        if reason not in last.get('return_faults', []):
            last.setdefault('return_faults', []).append(reason)
        self._attempt(reason, timestamp_s, short_of_rest_deg=round(base, 1))

    def _finish(self, timestamp_s):
        duration = timestamp_s - self._rep_start
        if duration < MIN_REP_S:
            # Too quick to count. A real movement gets a reason; small jerks stay silent.
            if self._peak >= FAST_MIN_SHARE * self.full_range():
                self._attempt('too_fast', timestamp_s, duration_s=round(duration, 2))
            return False
        angles = [s[2] for s in self._rep]
        rng = self.full_range()
        completion = max(0.0, self._peak) / rng if rng > 0 else 1.0
        # A clearly bigger movement than seen in calibration becomes the new goal.
        if self._peak > rng + max(RANGE_TOLERANCE, RANGE_FRACTION * rng):
            self.end_angle = self.start_angle + self._sign * self._peak
            completion = 1.0
        rep = {
            'exercise': self.EXERCISE,
            'rep_number': self.rep_count + 1,
            'max_angle': round(max(angles), 1),
            'min_angle': round(min(angles), 1),
            'rom': round(max(angles) - min(angles), 1),
            'duration_s': round(duration, 2),
            'timestamp': round(timestamp_s, 2),
            'completion_pct': int(round(min(completion, 1.0) * 100)),
            'partial': completion < FULL_REP,
            'quality_score': None,
            'faults': [],
            '_angle_series': [round(a, 1) for a in angles],
            '_landmarks': np.stack([s[3] for s in self._rep]),
        }
        self.rep_count += 1
        self.reps.append(rep)
        if self.rep_callback:
            self.rep_callback(rep)
        return True

    # ── helpers used by the scorer and the worker ───────────────────
    def range_tolerance(self):
        if not self.calibrated:
            return RANGE_TOLERANCE
        return max(RANGE_TOLERANCE, RANGE_FRACTION * self.full_range())

    def rom_check_params(self):
        """Same contract as ElbowFSM/ShoulderFSM.rom_check_params (rules.py adds 10 degrees)."""
        shift = self.range_tolerance() - RANGE_TOLERANCE
        if self._sign < 0:
            target = (self.end_angle if self.calibrated else 55.0) + shift
            return {'kind': 'flex', 'target': target, 'exercise': self.EXERCISE}
        target = (self.end_angle if self.calibrated else 75.0) - shift
        return {'kind': 'raise', 'target': target, 'exercise': self.EXERCISE}

    def get_last_rep(self):
        return self.reps[-1] if self.reps else None

    def summary(self):
        if not self.reps:
            return {}
        roms = [r['rom'] for r in self.reps]
        return {'total_reps': self.rep_count, 'mean_rom': round(float(np.mean(roms)), 1),
                'partial_reps': sum(1 for r in self.reps if r['partial'])}
