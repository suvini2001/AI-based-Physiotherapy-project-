"""
network/quality.py
Quality levels 0 to 3 for the live channel (Concept 7).

The server keeps one controller per connection. Every second it hands the
controller one "window" of measurements and gets back the level to use.

    Level 0  full:     frames 10 Hz, skeleton 10 Hz
    Level 1  reduced:  frames 10 Hz, skeleton 5 Hz
    Level 2  numbers:  frames 5 Hz,  no skeleton
    Level 3  minimum:  frames 1 Hz,  no skeleton (events still always sent)

Rules
  * Step DOWN at once: one bad window drops one level. A bad network hurts the
    doctor right now, so we react fast.
  * Step UP slowly: only after UP_AFTER good windows in a row, and one level at
    a time. A network that just recovered is often about to fail again, so we
    wait to avoid flickering between levels.
  * A window that is neither bad nor good (in between) keeps the level and
    resets the good-window count.

The same numbers live in dashboard/src/live/quality.js; tests on both sides
check the LEVELS table so the two never drift apart.
"""
from dataclasses import dataclass, field

LEVELS = {
    0: {"frame_hz": 10, "pose_hz": 10},
    1: {"frame_hz": 10, "pose_hz": 5},
    2: {"frame_hz": 5, "pose_hz": 0},
    3: {"frame_hz": 1, "pose_hz": 0},
}
MAX_LEVEL = 3

# A window is BAD if any of these is true
BAD_DROP_RATIO = 0.20      # more than 20% of frames were replaced before they could be sent
BAD_RTT_MS = 800           # heartbeat round trip slower than 0.8 s ...
BAD_RTT_FACTOR = 2.0       # ... and slower than 2 x the lowest RTT seen + 200 ms (see below)
BAD_SEND_MS = 500          # one send took longer than 0.5 s (socket buffer backed up)

# A window is GOOD only if all of these are true
GOOD_DROP_RATIO = 0.05
GOOD_RTT_MS = 300
GOOD_RTT_FACTOR = 1.3      # RTT within 1.3 x the lowest seen + 100 ms counts as good on a far link
GOOD_SEND_MS = 150

# Why the lowest RTT: a long link (satellite, 2G) has a high RTT even when it is
# empty, and lowering the quality would not make it shorter. What shows that
# the link is overloaded is the RTT GROWING above its own minimum, because
# messages are queueing. So the RTT limits are relative to the link's minimum,
# never below the fixed limits above.

UP_AFTER = 10              # good windows in a row before stepping up one level


@dataclass
class Window:
    """What happened on one connection during the last second."""
    offered: int = 0           # frames that were ready to send
    dropped: int = 0           # frames replaced by a newer one before sending
    rtt_ms: float | None = None
    max_send_ms: float = 0.0

    @property
    def drop_ratio(self) -> float:
        return self.dropped / self.offered if self.offered else 0.0


def classify(w: Window, min_rtt_ms: float | None = None) -> str:
    """Return 'bad', 'good' or 'ok' for one window."""
    rtt = w.rtt_ms if w.rtt_ms is not None else 0.0
    base = min_rtt_ms if min_rtt_ms is not None else 0.0
    bad_rtt = max(BAD_RTT_MS, BAD_RTT_FACTOR * base + 200)
    good_rtt = max(GOOD_RTT_MS, GOOD_RTT_FACTOR * base + 100)
    if w.drop_ratio > BAD_DROP_RATIO or rtt > bad_rtt or w.max_send_ms > BAD_SEND_MS:
        return "bad"
    if w.drop_ratio <= GOOD_DROP_RATIO and rtt <= good_rtt and w.max_send_ms <= GOOD_SEND_MS:
        return "good"
    return "ok"


@dataclass
class QualityController:
    level: int = 0
    good_streak: int = 0
    up_after: int = UP_AFTER                       # good windows needed before stepping up
    min_rtt_ms: float | None = None                # lowest RTT seen on this connection
    history: list = field(default_factory=list)   # (verdict, level) per window, for logs/tests

    def update(self, w: Window) -> int:
        # Update the link's lowest RTT first: the first ping goes out right after
        # connecting, before frames flow, so it measures the empty link.
        if w.rtt_ms is not None:
            self.min_rtt_ms = w.rtt_ms if self.min_rtt_ms is None else min(self.min_rtt_ms, w.rtt_ms)
        verdict = classify(w, self.min_rtt_ms)
        if verdict == "bad":
            self.level = min(MAX_LEVEL, self.level + 1)
            self.good_streak = 0
        elif verdict == "good":
            self.good_streak += 1
            if self.level > 0 and self.good_streak >= self.up_after:
                self.level -= 1
                self.good_streak = 0
        else:
            self.good_streak = 0
        self.history.append((verdict, self.level))
        if len(self.history) > 600:
            del self.history[:300]
        return self.level

    @property
    def frame_hz(self) -> int:
        return LEVELS[self.level]["frame_hz"]

    @property
    def pose_hz(self) -> int:
        return LEVELS[self.level]["pose_hz"]


class Pacer:
    """Lets messages through at most `hz` times a second on average.

    A token budget refilled at `hz` tokens a second that can save up to two
    tokens; each message spends one. Saving two matters: a source that runs at
    exactly the allowed rate (10 Hz frames at level 0) is never held back by
    normal timer wobble, whereas a budget of one locks in whatever delay it
    first sees. Bursts are at most two messages; the long-run rate is `hz`."""
    CAPACITY = 2.0

    def __init__(self, capacity: float = CAPACITY):
        self.capacity = capacity
        self.tokens = capacity
        self.last = None

    def _refill(self, now: float, hz: float):
        if self.last is not None:
            self.tokens = min(self.capacity, self.tokens + (now - self.last) * hz)
        self.last = now

    def ready(self, now: float, hz: float) -> bool:
        if hz <= 0:
            return False
        self._refill(now, hz)
        if self.tokens >= 1.0:
            self.tokens -= 1.0
            return True
        return False

    def wait(self, now: float, hz: float) -> float:
        """Seconds until ready() would say yes."""
        if hz <= 0:
            return 0.0
        self._refill(now, hz)
        return max(0.0, (1.0 - self.tokens) / hz)
