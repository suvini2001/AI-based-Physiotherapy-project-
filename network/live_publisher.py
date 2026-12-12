"""
network/live_publisher.py — Python side of the live channel.

AsyncLiveClient   one connection, publisher or subscriber, asyncio + websockets.
                  Same rules as dashboard/src/live/liveClient.js: fresh ticket
                  per connect, hello/welcome, ping/pong, dead-link detection,
                  reconnect with back-off, resume, events kept until acked,
                  newest-frame-only sending at the server's quality level.
                  Used by the E3 experiment (experiments/e3_live_monitoring.py).

LivePublisherThread  the same publisher in a background thread, for the
                  laptop app (demo_cv.py via session_packager.push_live_frame).
                  The video loop only drops the newest frame in a slot and
                  never waits for the network.
"""
import asyncio
import itertools
import json
import random
import threading
import time
from typing import Callable, Optional

from network.live_frame import decode_frame, encode_frame
from network.quality import LEVELS, Pacer

CONTRACT_VERSION = 1
BACKOFF_S = [0.5, 1, 2, 4, 8, 15]
PERMANENT_CLOSE = {4403, 4406}
_ids = itertools.count(1)


class AsyncLiveClient:
    def __init__(self, ws_base: str, get_ticket: Callable, role: str = "publisher",
                 client: str = "laptop", on_frame=None, on_message=None, on_status=None,
                 connect_kwargs: Optional[dict] = None):
        self.ws_base = ws_base.rstrip("/")
        self.get_ticket = get_ticket            # async or sync () -> {"ticket", "ws_path"}
        self.role, self.client = role, client
        self.on_frame = on_frame or (lambda frame, raw: None)
        self.on_message = on_message or (lambda msg: None)
        self.on_status = on_status or (lambda status, detail=None: None)
        self.connect_kwargs = connect_kwargs or {}
        self.status = "offline"
        self.level = 0
        self.heartbeat_s = 5.0
        self.last_seq = None
        self.unacked: dict[str, dict] = {}
        self.sent = self.dropped = self.reconnects = self.duplicate_events = 0
        # Application bytes (WebSocket payloads, before framing/TLS), by kind.
        self.bytes_out = {"frame": 0, "pose": 0, "event": 0, "control": 0}
        self.bytes_in = {"frame": 0, "pose": 0, "event": 0, "control": 0}
        self.frame_seq = 0
        self._ws = None
        self._stop = asyncio.Event()
        self._slot: Optional[bytes] = None
        self._pose: Optional[list] = None
        self._wake = asyncio.Event()
        self._frame_pacer = Pacer()
        self._pose_pacer = Pacer()
        self._attempt = 0

    # ----------------------------------------------------------- status
    def _set(self, status, detail=None):
        if status != self.status:
            self.status = status
            self.on_status(status, detail)

    # ----------------------------------------------------------- API
    def send_frame(self, timestamp, joint_angle, state, rep_count, fault=None):
        """Newest-frame-only: replaces an unsent frame."""
        if self.role != "publisher":
            raise RuntimeError("only publishers send frames")
        self.frame_seq += 1
        frame = encode_frame(timestamp, joint_angle, state, rep_count, fault,
                             seq=self.frame_seq, level=self.level)
        if self._slot is not None:
            self.dropped += 1
        self._slot = frame
        self._wake.set()

    def send_pose(self, landmarks):
        self._pose = landmarks
        self._wake.set()

    def send_event(self, name, data=None, t=None) -> str:
        eid = f"{self.client}-{int(time.time() * 1000):x}-{next(_ids)}-{random.randrange(1 << 16):x}"[:64]
        msg = {"type": "event", "id": eid, "name": name, "data": data or {}, "t": t}
        self.unacked[eid] = msg
        self._wake.set()
        return eid

    def stop(self):
        self._stop.set()
        self._wake.set()

    # ----------------------------------------------------------- main loop
    async def run(self):
        import websockets
        while not self._stop.is_set():
            self._set("connecting" if self._attempt == 0 else "reconnecting")
            try:
                t = self.get_ticket()
                if asyncio.iscoroutine(t):
                    t = await t
                url = f"{self.ws_base}{t['ws_path']}?ticket={t['ticket']}"
                async with websockets.connect(url, max_size=2 ** 20, **self.connect_kwargs) as ws:
                    self._ws = ws
                    hello = {"type": "hello", "contract_version": CONTRACT_VERSION,
                             "role": self.role, "client": self.client}
                    if self.role == "subscriber" and self.last_seq is not None:
                        hello["last_seq"] = self.last_seq
                    await self._send(ws, json.dumps(hello), "control")
                    await self._session(ws)
            except PermissionError as e:
                self._set("refused", str(e))
                return
            except Exception as e:                      # network error, closed, refused ticket
                code = getattr(getattr(e, "rcvd", None), "code", None)
                if code in PERMANENT_CLOSE:
                    self._set("refused", f"closed {code}")
                    return
            finally:
                self._ws = None
            if self._stop.is_set():
                break
            delay = BACKOFF_S[min(self._attempt, len(BACKOFF_S) - 1)] * (1 + 0.3 * (random.random() * 2 - 1))
            self._attempt += 1
            self.reconnects += 1
            self._set("reconnecting")
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=delay)
            except asyncio.TimeoutError:
                pass
        self._set("offline")

    async def _session(self, ws):
        receiver = asyncio.create_task(self._receiver(ws))
        sender = asyncio.create_task(self._sender(ws))
        stopper = asyncio.create_task(self._stop.wait())
        done, pending = await asyncio.wait({receiver, sender, stopper}, return_when=asyncio.FIRST_COMPLETED)
        for task in pending:
            task.cancel()
        if stopper in done:
            try:
                await self._send(ws, json.dumps({"type": "bye"}), "control")
            except Exception:
                pass
        for task in done:
            if task is not stopper and task.exception():
                raise task.exception()

    async def _receiver(self, ws):
        while True:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=self.heartbeat_s * 3)
            except asyncio.TimeoutError:
                raise ConnectionError("heartbeat lost")
            if isinstance(raw, bytes):
                self.bytes_in["frame"] += len(raw)
                try:
                    self.on_frame(decode_frame(raw), raw)
                except ValueError:
                    pass
                continue
            msg = json.loads(raw)
            kind = msg.get("type")
            self.bytes_in["pose" if kind == "pose" else "event" if kind in ("event", "ack") else "control"] += len(raw.encode())
            if kind == "welcome":
                self._attempt = 0
                self.heartbeat_s = float(msg.get("heartbeat_s", 5))
                self.level = msg.get("level", 0)
                self._set("live")
                self._wake.set()                         # sender re-sends unacked events
            elif kind == "ping":
                await self._send(ws, json.dumps({"type": "pong", "id": msg.get("id")}), "control")
            elif kind == "ack":
                self.unacked.pop(msg.get("id"), None)
            elif kind in ("level", "stats"):
                self.level = msg.get("level", self.level)
            elif kind == "event" and isinstance(msg.get("seq"), int):
                if self.last_seq is not None and msg["seq"] <= self.last_seq:
                    self.duplicate_events += 1           # already seen (re-sent after a reconnect)
                    continue
                self.last_seq = msg["seq"]
            self.on_message(msg)

    async def _send(self, ws, data, kind):
        await ws.send(data)
        self.bytes_out[kind] += len(data) if isinstance(data, bytes) else len(data.encode())

    async def _sender(self, ws):
        if self.role != "publisher":
            await asyncio.Event().wait()                 # subscribers only answer pings (receiver does)
        sent_events = set()
        while True:
            await self._wake.wait()
            self._wake.clear()
            if self.status != "live":
                await asyncio.sleep(0.05)
                self._wake.set()
                continue
            for eid, ev in list(self.unacked.items()):
                if eid not in sent_events:
                    await self._send(ws, json.dumps(ev), "event")
                    sent_events.add(eid)
            now = time.perf_counter()
            rates = LEVELS[self.level]
            if self._slot is not None:
                if self._frame_pacer.ready(now, rates["frame_hz"]):
                    frame, self._slot = self._slot, None
                    await self._send(ws, frame, "frame")
                    self.sent += 1
                else:      # too early for this quality level: send the newest frame when its slot opens
                    asyncio.get_running_loop().call_later(
                        self._frame_pacer.wait(now, rates["frame_hz"]) + 0.001, self._wake.set)
            if self._pose is not None and rates["pose_hz"]:
                if self._pose_pacer.ready(now, rates["pose_hz"]):
                    pose, self._pose = self._pose, None
                    await self._send(ws, json.dumps({"type": "pose", "landmarks": pose}), "pose")
            elif self._pose is not None:
                self._pose = None


class LivePublisherThread:
    """Background-thread publisher for the laptop app.

    get_ticket: plain function returning {"ticket", "ws_path"} (it may block:
    it runs in a worker thread, never in the video loop)."""

    def __init__(self, ws_base: str, get_ticket: Callable, client: str = "laptop"):
        self.ws_base, self.get_ticket, self.client = ws_base, get_ticket, client
        self._loop = None
        self._client: Optional[AsyncLiveClient] = None
        self._thread = None
        self._ready = threading.Event()
        self._last_reps = 0

    def start(self):
        if self._thread:
            return self
        self._thread = threading.Thread(target=self._main, name="live-publisher", daemon=True)
        self._thread.start()
        self._ready.wait(5)
        return self

    def _main(self):
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)

        async def ticket():
            return await asyncio.get_running_loop().run_in_executor(None, self.get_ticket)

        self._client = AsyncLiveClient(self.ws_base, ticket, role="publisher", client=self.client)
        self._ready.set()
        self._loop.run_until_complete(self._client.run())

    def _call(self, fn, *args):
        if self._loop and self._client:
            self._loop.call_soon_threadsafe(fn, *args)

    @property
    def status(self):
        return self._client.status if self._client else "offline"

    def frame(self, timestamp, angle, state, rep_count, fault=None):
        """Call from the video loop for every frame. Never blocks."""
        if rep_count > self._last_reps:
            for n in range(self._last_reps + 1, rep_count + 1):
                self.event("rep_done", {"rep_count": n, "faults": [fault] if fault and n == rep_count else []},
                           t=timestamp)
            self._last_reps = rep_count
        self._call(lambda: self._client.send_frame(timestamp, angle, state, rep_count, fault))

    def pose(self, landmarks):
        self._call(lambda: self._client.send_pose(landmarks))

    def event(self, name, data=None, t=None):
        self._call(lambda: self._client.send_event(name, data, t))

    def stop(self):
        if self._client:
            self._call(self._client.stop)
        if self._thread:
            self._thread.join(timeout=3)
