"""
backend/live.py — the live channel (Concepts 6 and 7).

Who may do what
  * A PATIENT gets a ticket for their own room only, as a "publisher".
    (POST /patient/me/ws-ticket). A patient can never publish for someone else.
  * A CLINICIAN gets a ticket as a "subscriber", only for patients assigned to
    them (POST /api/ws-ticket). An unassigned clinician gets 403.
  * The browser exercise page does not need a socket: the server measures the
    angles itself (ai_routes.py), so it publishes those frames into the room
    directly (publish_measurement). The laptop app and the replay tool publish
    over the socket.

Why tickets: browsers cannot put an Authorization header on a WebSocket, and a
token in the URL ends up in logs. A ticket is single-use and lives 30 seconds,
so a leaked one is worthless.

Protocol (full spec: Formats.md, contracts/live_*.schema.json)
  1. client opens /ws/live/{patient_id}?ticket=...
  2. client -> {"type":"hello","contract_version":1,"role":...,"client":...,"last_seq":N}
     within 5 s, or the server closes 4408
  3. server -> {"type":"welcome", heartbeat_s, level, event_seq, publisher_online, ...}
  4. publisher -> 20-byte binary frames, {"type":"pose"}, {"type":"event","id":...}
     server -> publisher {"type":"ack","id":...,"seq":...}   (events only)
     server -> subscriber binary frames, pose, events (with seq), stats, level
  5. both ways: {"type":"ping","id":n} answered by {"type":"pong","id":n}

Newest-frame-only (backpressure): each subscriber has ONE slot for a frame. A
new frame overwrites an unsent one (counted as "dropped"). A slow doctor link
therefore always shows the newest position instead of falling further behind.
Events are different: they go through a queue and are never dropped.

Close codes: 4400 protocol error, 4401 bad/expired ticket, 4403 wrong patient
or role, 4406 unknown contract version, 4408 no hello, 4000 heartbeat lost.
"""
import asyncio
import json
import os
import secrets
import statistics
import sys
import threading
import time
from collections import OrderedDict, deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from fastapi import Depends, HTTPException, WebSocket
from pydantic import BaseModel, Field

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from network.live_frame import FRAME_SIZE, decode_frame, encode_frame  # noqa: E402
from network.quality import LEVELS, Pacer, QualityController, Window  # noqa: E402

import live_log  # noqa: E402

CONTRACT_VERSION = 1
TICKET_TTL_S = 30
HELLO_TIMEOUT_S = 5
MAX_TEXT_BYTES = 8 * 1024
MAX_PUBLISH_HZ = 30
PRESENCE_TIMEOUT_S = 3.0        # no frame for this long -> publisher shown offline
EVENT_HISTORY = 500             # events kept per room for resume
STATS_EVERY_TICKS = {0: 1, 1: 1, 2: 2, 3: 5}   # a stats message costs ~1.5 kbit/s at one a second


def heartbeat_s() -> float:
    return float(os.getenv("LIVE_HEARTBEAT_S", "5"))


def probe_s() -> float:
    """How often the server measures the round trip (a ping); by default once
    per heartbeat. The quality rules notice a filling link only once a ping is
    waiting in it, so this bounds how fast they react. LIVE_PROBE_S lowers it
    for experiments: 1 s did not clearly help on the weakest emulated links,
    where most of the delay is data queued before any reply can return. The
    connection is still closed only after three heartbeats with nothing heard."""
    return min(heartbeat_s(), float(os.getenv("LIVE_PROBE_S", str(heartbeat_s()))))


def tick_s() -> float:
    return float(os.getenv("LIVE_TICK_S", "1"))


def up_after() -> int:
    """Good seconds in a row before the quality steps up (default 10). Settable
    only for the recovery-speed experiment."""
    v = os.getenv("LIVE_UP_AFTER", "")
    return max(1, int(v)) if v.strip().isdigit() else 10


def fixed_level() -> Optional[int]:
    """Experiments only (N8 data volume): pin every connection to one quality
    level. Unset in normal use, so the level adapts to the network."""
    v = os.getenv("LIVE_FIXED_LEVEL", "")
    return max(0, min(3, int(v))) if v.strip().isdigit() else None


def now() -> float:
    return time.perf_counter()


# ----------------------------------------------------------------------------
# Tickets
# ----------------------------------------------------------------------------
@dataclass
class Ticket:
    patient_id: int
    role: str            # "publisher" | "subscriber"
    actor: str           # "patient:12" or "clinician:DR001"
    expires: float


class TicketError(Exception):
    def __init__(self, code, reason):
        self.code, self.reason = code, reason


# ----------------------------------------------------------------------------
# Connections and rooms
# ----------------------------------------------------------------------------
@dataclass(eq=False)          # identity hashing: a Conn lives in sets
class Conn:
    ws: WebSocket
    patient_id: int
    role: str
    actor: str
    client: str = "unknown"
    id: str = field(default_factory=lambda: secrets.token_hex(4))
    loop: Optional[asyncio.AbstractEventLoop] = None
    # outgoing
    slot: Optional[tuple] = None          # (frame bytes, rx_time, seq) newest frame only
    pose_slot: Optional[str] = None       # newest pose JSON only
    reliable: deque = field(default_factory=deque)   # JSON strings, never dropped
    wake: Optional[asyncio.Event] = None
    closing: Optional[tuple] = None       # (code, reason)
    # quality
    controller: QualityController = field(default_factory=lambda: QualityController(up_after=up_after()))
    frame_pacer: Pacer = field(default_factory=Pacer)
    pose_pacer: Pacer = field(default_factory=Pacer)
    # measurement window (reset every tick)
    w_offered: int = 0
    w_dropped: int = 0
    w_max_send_ms: float = 0.0
    w_ages: list = field(default_factory=list)
    total_sent: int = 0
    total_dropped: int = 0          # replaced by a newer frame before it could be sent (stale)
    total_thinned: int = 0          # not offered: above the quality level's frame rate
    stats_due: int = 0
    # heartbeat
    pings: dict = field(default_factory=dict)      # id -> sent time
    ping_seq: int = 0
    rtt_ms: Optional[float] = None
    last_heard: float = field(default_factory=now)
    last_ping: float = field(default_factory=now)
    # publisher only
    # Flood guard for publishers: at most MAX_PUBLISH_HZ frames a second on
    # average, but a short burst is fine (frames delayed together by the
    # network arrive back to back; a minimum gap threw the second one away).
    in_pacer: Pacer = field(default_factory=lambda: Pacer(capacity=5))
    rejected_fast: int = 0
    malformed: int = 0
    sent_level: int = -1

    @property
    def name(self):
        return f"{self.role[:3]}-{self.id}"


@dataclass
class Room:
    patient_id: int
    publishers: set = field(default_factory=set)
    subscribers: set = field(default_factory=set)
    event_seq: int = 0
    events: deque = field(default_factory=lambda: deque(maxlen=EVENT_HISTORY))
    event_ids: OrderedDict = field(default_factory=OrderedDict)   # id -> seq (dedupe)
    last_frame: Optional[tuple] = None    # (bytes, rx_time, seq)
    last_pose: Optional[tuple] = None     # (json, rx_time)
    last_frame_rx: float = 0.0
    presence_shown: bool = False
    frame_seq: int = 0
    # server-side (AI pipeline) publisher state
    ai_session: Optional[str] = None
    ai_rep_count: int = 0
    ai_phase: Optional[str] = None

    def publisher_online(self) -> bool:
        return bool(self.publishers) or (now() - self.last_frame_rx) < PRESENCE_TIMEOUT_S


class LiveHub:
    def __init__(self):
        self.tickets: dict[str, Ticket] = {}
        self.rooms: dict[int, Room] = {}
        self.lock = threading.RLock()

    # ---------------- tickets ----------------
    def issue_ticket(self, patient_id: int, role: str, actor: str) -> str:
        t = secrets.token_urlsafe(24)
        with self.lock:
            cutoff = now()
            for k in [k for k, v in self.tickets.items() if v.expires < cutoff]:
                del self.tickets[k]
            self.tickets[t] = Ticket(int(patient_id), role, actor, now() + TICKET_TTL_S)
        return t

    def consume_ticket(self, ticket: str, patient_id: int) -> Ticket:
        with self.lock:
            data = self.tickets.pop(ticket or "", None)      # single use, even on failure
        if data is None:
            raise TicketError(4401, "unknown or used ticket")
        if data.expires < now():
            raise TicketError(4401, "ticket expired")
        if data.patient_id != int(patient_id):
            raise TicketError(4403, "ticket is for another patient")
        return data

    def room(self, patient_id: int) -> Room:
        with self.lock:
            r = self.rooms.get(int(patient_id))
            if r is None:
                r = self.rooms[int(patient_id)] = Room(int(patient_id))
            return r

    # ---------------- thread-safe delivery ----------------
    @staticmethod
    def _run(conn: Conn, fn):
        """Run fn on the connection's own event loop."""
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if conn.loop is None or running is conn.loop:
            fn()
        else:
            try:
                conn.loop.call_soon_threadsafe(fn)
            except RuntimeError:          # loop closed
                pass

    def _offer_frame(self, conn: Conn, frame: bytes, rx: float, seq: int):
        def go():
            if not conn.frame_pacer.ready(now(), LEVELS[conn.controller.level]["frame_hz"]):
                conn.total_thinned += 1     # thinned by quality level (not a drop)
                return
            conn.w_offered += 1
            if conn.slot is not None:
                conn.w_dropped += 1         # an unsent frame is replaced: newest wins
                conn.total_dropped += 1
            conn.slot = (frame, rx, seq)
            if conn.wake:
                conn.wake.set()
        self._run(conn, go)

    def _offer_pose(self, conn: Conn, pose_json: str):
        def go():
            if not conn.pose_pacer.ready(now(), LEVELS[conn.controller.level]["pose_hz"]):
                return
            conn.pose_slot = pose_json
            if conn.wake:
                conn.wake.set()
        self._run(conn, go)

    def _send_reliable(self, conn: Conn, msg: dict):
        text = json.dumps(msg, separators=(",", ":"))

        def go():
            conn.reliable.append(text)
            if conn.wake:
                conn.wake.set()
        self._run(conn, go)

    def _close(self, conn: Conn, code: int, reason: str):
        def go():
            if conn.closing is None:
                conn.closing = (code, reason)
            if conn.wake:
                conn.wake.set()
        self._run(conn, go)

    # ---------------- publishing ----------------
    def publish_frame(self, patient_id: int, frame: bytes, pose: Optional[list] = None):
        """A 20-byte frame (and optionally landmarks) arrives for a room."""
        room = self.room(patient_id)
        rx = now()
        with self.lock:
            room.frame_seq += 1
            seq = room.frame_seq
            room.last_frame = (frame, rx, seq)
            room.last_frame_rx = rx
            subs = list(room.subscribers)
            pose_json = None
            if pose is not None:
                pose_json = json.dumps({"type": "pose", "seq": seq, "landmarks": pose},
                                       separators=(",", ":"))
                room.last_pose = (pose_json, rx)
            announce = not room.presence_shown
            room.presence_shown = True
        if announce:
            self._presence(room, True)
        for c in subs:
            self._offer_frame(c, frame, rx, seq)
            if pose_json is not None:
                self._offer_pose(c, pose_json)
        return seq

    def publish_event(self, patient_id: int, event: dict):
        """Store and forward an event. Returns (seq, duplicate)."""
        room = self.room(patient_id)
        eid = str(event.get("id"))
        with self.lock:
            if eid in room.event_ids:
                return room.event_ids[eid], True
            room.event_seq += 1
            seq = room.event_seq
            msg = {"type": "event", "seq": seq, "id": eid, "name": event.get("name"),
                   "data": event.get("data") or {}, "t": event.get("t")}
            room.events.append(msg)
            room.event_ids[eid] = seq
            while len(room.event_ids) > EVENT_HISTORY * 4:
                room.event_ids.popitem(last=False)
            subs = list(room.subscribers)
        for c in subs:
            self._send_reliable(c, msg)
        return seq, False

    def _presence(self, room: Room, online: bool):
        with self.lock:
            subs = list(room.subscribers)
        for c in subs:
            self._send_reliable(c, {"type": "presence", "publisher_online": online})
        live_log.log_event(room.patient_id, "-", "room", f"publisher_online={online}")

    def publish_measurement(self, patient_id: int, session_id: str, result: dict, created: float = 0.0):
        """Server-side publisher: one result from the browser AI pipeline
        (ai_worker snapshot) becomes a binary frame, a pose message and events."""
        room = self.room(patient_id)
        phase = result.get("phase") or "READY"
        reps = int(result.get("rep_count") or 0)
        last_rep = result.get("last_rep") or {}
        faults = last_rep.get("faults") or []
        state = phase if phase in ("READY", "CALIB", "COUNT", "COMPLETE",
                                   "TRACKING_LOST", "CALIBRATION_FAILED") else "READY"
        frame = encode_frame(result.get("timestamp") or 0.0, result.get("joint_angle"), state,
                             reps, faults[0] if faults and reps > room.ai_rep_count else None,
                             seq=room.frame_seq + 1, level=0)
        landmarks = result.get("landmarks") or None
        with self.lock:
            new_session = room.ai_session != session_id
            if new_session:
                room.ai_session, room.ai_rep_count, room.ai_phase = session_id, 0, None
            prev_reps, prev_phase = room.ai_rep_count, room.ai_phase
            room.ai_rep_count, room.ai_phase = reps, phase
        if new_session:
            self.publish_event(patient_id, {"id": f"srv-{session_id}-start", "name": "session_start",
                                            "data": {"target_reps": result.get("target_reps"),
                                                     "joint_ids": result.get("joint_ids")}})
        self.publish_frame(patient_id, frame, landmarks)
        if phase != prev_phase:
            self.publish_event(patient_id, {"id": f"srv-{session_id}-phase-{phase}", "name": "phase",
                                            "data": {"phase": phase, "feedback": result.get("feedback")}})
        for n in range(prev_reps + 1, reps + 1):
            data = {"rep_count": n}
            if n == reps and last_rep:
                data.update({k: last_rep.get(k) for k in ("rom", "quality_score", "faults", "duration_s")})
            self.publish_event(patient_id, {"id": f"srv-{session_id}-rep-{n}", "name": "rep_done", "data": data})
        if phase in ("COMPLETE", "CALIBRATION_FAILED", "TRACKING_LOST") and phase != prev_phase:
            self.publish_event(patient_id, {"id": f"srv-{session_id}-end", "name": "session_end",
                                            "data": {"phase": phase, "rep_count": reps}})

    # ---------------- per-connection tasks ----------------
    async def _sender(self, conn: Conn):
        try:
            await self._send_loop(conn)
        except Exception:
            return                     # socket gone: handle() notices and cleans up

    async def _send_loop(self, conn: Conn):
        ws = conn.ws
        while True:
            await conn.wake.wait()
            conn.wake.clear()
            if conn.closing:
                code, reason = conn.closing
                try:
                    while conn.reliable:
                        await ws.send_text(conn.reliable.popleft())
                    await ws.close(code=code, reason=reason)
                except Exception:
                    pass
                return
            while conn.reliable:
                await ws.send_text(conn.reliable.popleft())
            if conn.slot is not None:
                frame, rx, seq = conn.slot
                conn.slot = None
                start = now()
                age_ms = (start - rx) * 1000
                await ws.send_bytes(frame)
                send_ms = (now() - start) * 1000
                conn.w_max_send_ms = max(conn.w_max_send_ms, send_ms)
                conn.w_ages.append(age_ms)
                conn.total_sent += 1
                live_log.log_frame(conn.patient_id, conn.name, seq, age_ms, conn.controller.level)
            if conn.pose_slot is not None:
                pose, conn.pose_slot = conn.pose_slot, None
                await ws.send_text(pose)
            if conn.reliable or conn.slot is not None or conn.pose_slot is not None:
                conn.wake.set()

    async def _ticker(self, conn: Conn, room: Room):
        hb = heartbeat_s()
        probe = probe_s()
        while True:
            await asyncio.sleep(tick_s())
            t = now()
            if t - conn.last_heard > 3 * hb:
                self._close(conn, 4000, "heartbeat lost")
                return
            if t - conn.last_ping >= probe:
                conn.ping_seq += 1
                conn.pings[conn.ping_seq] = t
                conn.last_ping = t
                if len(conn.pings) > 4 * hb / probe:      # longer than the heartbeat timeout: forget
                    conn.pings.pop(min(conn.pings))
                self._send_reliable(conn, {"type": "ping", "id": conn.ping_seq})

            # A ping still unanswered counts as at least that slow: on a choked
            # link the reply may take many seconds, and waiting for it would
            # react far too late.
            waiting_ms = (t - min(conn.pings.values())) * 1000 if conn.pings else None
            rtt_now = max(v for v in (conn.rtt_ms, waiting_ms) if v is not None) if (conn.rtt_ms or waiting_ms) else None

            if conn.role == "subscriber":
                ages = sorted(conn.w_ages)
                w = Window(offered=conn.w_offered, dropped=conn.w_dropped,
                           rtt_ms=rtt_now, max_send_ms=conn.w_max_send_ms)
                before = conn.controller.level
                pinned = fixed_level()
                if pinned is not None:
                    conn.controller.level = pinned
                level = pinned if pinned is not None else conn.controller.update(w)
                p50 = statistics.median(ages) if ages else None
                p95 = ages[min(len(ages) - 1, int(round(0.95 * (len(ages) - 1))))] if ages else None
                if level != before:
                    self._send_reliable(conn, {"type": "level", "level": level, **LEVELS[level]})
                    live_log.log_event(conn.patient_id, conn.name, conn.role, f"level {before}->{level}", level)
                conn.stats_due -= 1
                if conn.stats_due <= 0 or level != before:
                    conn.stats_due = STATS_EVERY_TICKS[level]       # fewer stats on a weak link
                    self._send_reliable(conn, {
                    "type": "stats", "level": level, "frame_age_p50_ms": _round(p50),
                    "frame_age_p95_ms": _round(p95), "rtt_ms": _round(conn.rtt_ms),
                    "sent": len(ages), "dropped": conn.w_dropped,
                    "publisher_online": room.publisher_online(),
                    })
                if ages or conn.w_dropped:
                    live_log.log_window(conn.patient_id, conn.name, conn.role, len(ages), conn.w_dropped,
                                        p50, p95, conn.rtt_ms, level)
                conn.w_offered = conn.w_dropped = 0
                conn.w_max_send_ms = 0.0
                conn.w_ages = []
                # presence: the server-side publisher has no socket to close, so
                # "offline" is noticed by frames stopping.
                with self.lock:
                    if room.presence_shown and not room.publisher_online():
                        room.presence_shown = False
                        changed = True
                    else:
                        changed = False
                if changed:
                    self._presence(room, False)
            else:
                # Publisher: send at the rate the best-connected doctor can use,
                # but never faster than the publisher's own link allows.
                pinned = fixed_level()
                uplink = pinned if pinned is not None else conn.controller.update(Window(rtt_ms=rtt_now))
                with self.lock:
                    subs = list(room.subscribers)
                want = min((s.controller.level for s in subs), default=3)
                level = pinned if pinned is not None else max(uplink, want)
                if level != conn.sent_level:
                    conn.sent_level = level
                    self._send_reliable(conn, {"type": "level", "level": level, **LEVELS[level],
                                               "subscribers": len(subs)})

    def _on_text(self, conn: Conn, room: Room, raw: str):
        if len(raw) > MAX_TEXT_BYTES:
            raise ValueError("message too large")
        msg = json.loads(raw)
        if not isinstance(msg, dict):
            raise ValueError("message must be an object")
        kind = msg.get("type")
        if kind == "pong":
            sent = conn.pings.pop(msg.get("id"), None)
            if sent is not None:
                sample = (now() - sent) * 1000
                conn.rtt_ms = sample if conn.rtt_ms is None else 0.7 * conn.rtt_ms + 0.3 * sample
            return
        if kind == "ping":
            self._send_reliable(conn, {"type": "pong", "id": msg.get("id")})
            return
        if kind == "bye":
            self._close(conn, 1000, "bye")
            return
        if conn.role != "publisher":
            raise PermissionError("subscribers cannot publish")
        if kind == "event":
            eid = msg.get("id")
            if not isinstance(eid, str) or not 1 <= len(eid) <= 64 or not isinstance(msg.get("name"), str):
                raise ValueError("event needs a string id and name")
            seq, dup = self.publish_event(conn.patient_id, msg)
            self._send_reliable(conn, {"type": "ack", "id": eid, "seq": seq, "duplicate": dup})
            return
        if kind == "pose":
            pts = msg.get("landmarks")
            if not isinstance(pts, list) or len(pts) > 33:
                raise ValueError("pose needs at most 33 landmarks")
            clean = []
            for p in pts:
                if not (isinstance(p, list) and len(p) == 3):
                    raise ValueError("landmark must be [index, x, y]")
                i, x, y = int(p[0]), float(p[1]), float(p[2])
                if 0 <= i < 33 and 0 <= x <= 1 and 0 <= y <= 1:
                    clean.append([i, round(x, 4), round(y, 4)])
            pose_json = json.dumps({"type": "pose", "seq": room.frame_seq, "landmarks": clean},
                                   separators=(",", ":"))
            with self.lock:
                room.last_pose = (pose_json, now())
                subs = list(room.subscribers)
            for c in subs:
                self._offer_pose(c, pose_json)
            return
        raise ValueError(f"unknown message type {kind!r}")

    def _on_bytes(self, conn: Conn, room: Room, data: bytes):
        if conn.role != "publisher":
            raise PermissionError("subscribers cannot publish")
        if len(data) != FRAME_SIZE:
            raise ValueError("frame must be 20 bytes")
        decode_frame(data)                        # validates version
        if not conn.in_pacer.ready(now(), MAX_PUBLISH_HZ):
            conn.rejected_fast += 1               # sustained flood above MAX_PUBLISH_HZ: ignore extra frames
            return
        self.publish_frame(conn.patient_id, data)

    async def handle(self, ws: WebSocket, patient_id: int, ticket: str):
        try:
            tk = self.consume_ticket(ticket, patient_id)
        except TicketError as e:
            await ws.close(code=e.code, reason=e.reason)
            return
        await ws.accept()
        try:
            raw = await asyncio.wait_for(ws.receive_text(), timeout=HELLO_TIMEOUT_S)
            hello = json.loads(raw)
        except asyncio.TimeoutError:
            await ws.close(code=4408, reason="no hello")
            return
        except Exception:
            await ws.close(code=4400, reason="first message must be hello")
            return
        if not isinstance(hello, dict) or hello.get("type") != "hello":
            await ws.close(code=4400, reason="first message must be hello")
            return
        if hello.get("contract_version") != CONTRACT_VERSION:
            await ws.close(code=4406, reason=f"contract_version must be {CONTRACT_VERSION}")
            return
        if hello.get("role") != tk.role:
            await ws.close(code=4403, reason=f"this ticket is for a {tk.role}")
            return

        room = self.room(patient_id)
        conn = Conn(ws=ws, patient_id=int(patient_id), role=tk.role, actor=tk.actor,
                    client=str(hello.get("client", "unknown"))[:32])
        conn.loop = asyncio.get_running_loop()
        conn.wake = asyncio.Event()
        if fixed_level() is not None:
            conn.controller.level = fixed_level()
        with self.lock:
            (room.publishers if conn.role == "publisher" else room.subscribers).add(conn)
            online = room.publisher_online()
            last_seq = hello.get("last_seq") if isinstance(hello.get("last_seq"), int) else None
            backlog = [e for e in room.events if last_seq is not None and e["seq"] > last_seq][-200:]
            fresh_frame = room.last_frame if room.last_frame and now() - room.last_frame[1] < PRESENCE_TIMEOUT_S else None
            fresh_pose = room.last_pose if room.last_pose and now() - room.last_pose[1] < PRESENCE_TIMEOUT_S else None
        level = conn.controller.level
        self._send_reliable(conn, {
            "type": "welcome", "contract_version": CONTRACT_VERSION, "patient_id": int(patient_id),
            "role": conn.role, "heartbeat_s": heartbeat_s(), "level": level, **LEVELS[level],
            "event_seq": room.event_seq, "publisher_online": online,
            "resumed": last_seq is not None,
        })
        # Ping at once, before any frame is queued: this RTT is the empty link's,
        # the baseline the quality rules compare later RTTs against.
        conn.ping_seq += 1
        conn.pings[conn.ping_seq] = now()
        conn.last_ping = now()
        self._send_reliable(conn, {"type": "ping", "id": conn.ping_seq})
        for e in backlog:
            self._send_reliable(conn, e)
        if conn.role == "subscriber":
            if fresh_frame:
                conn.slot = fresh_frame
            if fresh_pose:
                conn.pose_slot = fresh_pose[0]
        else:
            self._presence(room, True)
            room.presence_shown = True
        live_log.log_event(patient_id, conn.name, conn.role, f"connect {conn.client} {tk.actor}")

        sender = asyncio.create_task(self._sender(conn))
        ticker = asyncio.create_task(self._ticker(conn, room))
        try:
            while not sender.done():
                recv = asyncio.ensure_future(ws.receive())
                done, _ = await asyncio.wait({recv, sender}, return_when=asyncio.FIRST_COMPLETED)
                if recv not in done:
                    recv.cancel()
                    break
                message = recv.result()
                if message["type"] == "websocket.disconnect":
                    break
                conn.last_heard = now()
                try:
                    if message.get("bytes") is not None:
                        self._on_bytes(conn, room, message["bytes"])
                    elif message.get("text") is not None:
                        self._on_text(conn, room, message["text"])
                except PermissionError as e:
                    self._send_reliable(conn, {"type": "error", "detail": str(e)})
                    self._close(conn, 4403, str(e))
                except (ValueError, TypeError, KeyError) as e:
                    conn.malformed += 1
                    self._send_reliable(conn, {"type": "error", "detail": str(e)[:200]})
                    if conn.malformed > 20:
                        self._close(conn, 4400, "too many bad messages")
            if not sender.done():
                await asyncio.wait({sender}, timeout=1)
        except Exception:
            pass
        finally:
            ticker.cancel()
            sender.cancel()
            with self.lock:
                room.publishers.discard(conn)
                room.subscribers.discard(conn)
            if conn.role == "publisher" and not room.publishers:
                self._presence(room, room.publisher_online())
            live_log.log_event(patient_id, conn.name, conn.role,
                               f"disconnect sent={conn.total_sent} dropped={conn.total_dropped}")

    def snapshot(self, patient_id: int) -> dict:
        """For tests and the stats endpoint."""
        room = self.rooms.get(int(patient_id))
        if room is None:
            return {"publishers": 0, "subscribers": 0, "event_seq": 0, "publisher_online": False}
        return {"publishers": len(room.publishers), "subscribers": len(room.subscribers),
                "event_seq": room.event_seq, "publisher_online": room.publisher_online(),
                "subscriber_levels": [c.controller.level for c in room.subscribers]}

    def reset(self):
        with self.lock:
            self.tickets.clear()
            self.rooms.clear()


def _round(v):
    return None if v is None else round(v, 1)


hub = LiveHub()


# ----------------------------------------------------------------------------
# Routes
# ----------------------------------------------------------------------------
class TicketRequest(BaseModel):
    patient_id: int = Field(gt=0)


def install_live_routes(app, current_patient, current_physio, get_db, audit, is_assigned, Patient):
    @app.post("/api/ws-ticket")
    def clinician_ticket(data: TicketRequest, db=Depends(get_db), physio=Depends(current_physio)):
        if db.get(Patient, data.patient_id) is None:
            raise HTTPException(404, "Patient not found")
        if not is_assigned(db, physio["id"], data.patient_id):
            raise HTTPException(403, "Not assigned to this patient")
        audit(db, physio_id=physio["id"], action="open_live_view", patient_id=data.patient_id)
        ticket = hub.issue_ticket(data.patient_id, "subscriber", f"clinician:{physio['id']}")
        return {"ticket": ticket, "role": "subscriber", "expires_in_seconds": TICKET_TTL_S,
                "ws_path": f"/ws/live/{data.patient_id}"}

    @app.post("/patient/me/ws-ticket")
    def patient_ticket(patient=Depends(current_patient)):
        ticket = hub.issue_ticket(patient.id, "publisher", f"patient:{patient.id}")
        return {"ticket": ticket, "role": "publisher", "expires_in_seconds": TICKET_TTL_S,
                "ws_path": f"/ws/live/{patient.id}"}

    @app.websocket("/ws/live/{patient_id}")
    async def ws_live(ws: WebSocket, patient_id: int, ticket: str = ""):
        await hub.handle(ws, patient_id, ticket)

    @app.get("/api/patients/{patient_id}/live-status")
    def live_status(patient_id: int, db=Depends(get_db), physio=Depends(current_physio)):
        if not is_assigned(db, physio["id"], patient_id):
            raise HTTPException(403, "Not assigned to this patient")
        return hub.snapshot(patient_id)
