/**
 * liveClient.js — one live-channel connection (doctor = subscriber, device = publisher).
 *
 * What it does for you
 *   - gets a fresh single-use ticket before every (re)connect
 *   - sends hello, waits for welcome (contract_version 1)
 *   - answers the server's pings, sends its own pings to measure RTT
 *   - notices a dead link (no message for 3 heartbeats) and reconnects
 *   - reconnects with back-off (0.5 s, 1 s, 2 s ... 15 s, with jitter),
 *     at once when the browser says it is online again
 *   - resume: a subscriber sends the last event seq it saw, the server re-sends
 *     what it missed; a publisher re-sends events that were never acked
 *   - publisher: newest-frame-only. If the socket is backed up, an unsent
 *     frame is replaced by the newer one instead of queueing.
 *
 * Status values: connecting | live | reconnecting | offline | refused
 */
import { BASE } from "../api";
import { decodeFrame, encodeFrame } from "./liveFrame";
import { LEVELS } from "./quality";

export const CONTRACT_VERSION = 1;
const PERMANENT_CLOSE = new Set([4403, 4406]); // wrong patient/role, wrong contract: retrying will not help
const BACKOFF_MS = [500, 1000, 2000, 4000, 8000, 15000];
const MAX_BUFFERED = 32 * 1024; // bytes waiting in the socket before we stop adding frames

export function wsBase() {
  const explicit = typeof import.meta !== "undefined" ? import.meta.env?.VITE_WS_URL : undefined;
  if (explicit) return explicit.replace(/\/$/, "");
  return BASE.replace(/^http/, "ws").replace(/\/$/, "");
}

/**
 * At most `hz` messages a second on average: a token budget refilled at `hz`
 * a second that can save up to two tokens; each message spends one. A source
 * running at exactly the allowed rate is then never held back by timer wobble.
 * Same rule as network/quality.py Pacer.
 */
export class Pacer {
  constructor() {
    this.tokens = 2;
    this.last = null;
  }
  _refill(now, hz) {
    if (this.last != null) this.tokens = Math.min(2, this.tokens + ((now - this.last) / 1000) * hz);
    this.last = now;
  }
  ready(now, hz) {
    if (!hz) return false;
    this._refill(now, hz);
    if (this.tokens >= 1) {
      this.tokens -= 1;
      return true;
    }
    return false;
  }
  wait(now, hz) {
    if (!hz) return 0;
    this._refill(now, hz);
    return Math.max(0, ((1 - this.tokens) / hz) * 1000);
  }
}

let eventCounter = 0;
function newEventId(prefix) {
  eventCounter = (eventCounter + 1) % 1e6;
  const rand = Math.random().toString(36).slice(2, 8);
  return `${prefix}-${Date.now().toString(36)}-${rand}-${eventCounter}`.slice(0, 64);
}

export class LiveClient {
  constructor(opts) {
    this.role = opts.role; // 'subscriber' | 'publisher'
    this.getTicket = opts.getTicket; // async () => { ticket, ws_path }
    this.client = opts.client ?? "web";
    this.WS = opts.WebSocketImpl ?? globalThis.WebSocket;
    this.base = opts.wsUrl ?? wsBase();
    this.random = opts.random ?? Math.random;
    this.on = {
      status: () => {},
      frame: () => {},
      pose: () => {},
      event: () => {},
      stats: () => {},
      level: () => {},
      presence: () => {},
      error: () => {},
      welcome: () => {},
      ...opts.on,
    };
    this.status = "offline";
    this.level = 0;
    this.heartbeatS = 5;
    this.lastSeq = null; // newest event seq seen (subscriber)
    this.rttMs = null; // measured by this client
    this.publisherOnline = null;
    this.unacked = new Map(); // publisher: id -> event message
    this.frameSeq = 0;
    this.dropped = 0;
    this.sent = 0;
    this._attempt = 0;
    this._stopped = true;
    this._ws = null;
    this._timers = new Set();
    this._pendingFrame = null;
    this._framePacer = new Pacer();
    this._posePacer = new Pacer();
    this._pings = new Map();
    this._pingId = 0;
    this._onOnline = () => {
      if (!this._stopped && this.status !== "live") this._reconnectNow();
    };
  }

  // ------------------------------------------------------------- lifecycle
  start() {
    if (!this._stopped) return this;
    this._stopped = false;
    globalThis.addEventListener?.("online", this._onOnline);
    this._connect();
    return this;
  }

  stop() {
    this._stopped = true;
    globalThis.removeEventListener?.("online", this._onOnline);
    this._clearTimers();
    if (this._ws) {
      try {
        if (this._ws.readyState === 1) this._ws.send(JSON.stringify({ type: "bye" }));
      } catch {
        /* closing anyway */
      }
      try {
        this._ws.close(1000);
      } catch {
        /* already closed */
      }
    }
    this._ws = null;
    this._setStatus("offline");
  }

  _setStatus(s, detail) {
    if (this.status === s && !detail) return;
    this.status = s;
    this.on.status(s, detail);
  }

  _timer(fn, ms) {
    const id = setTimeout(() => {
      this._timers.delete(id);
      fn();
    }, ms);
    this._timers.add(id);
    return id;
  }

  _clearTimers() {
    for (const id of this._timers) {
      clearTimeout(id);
      clearInterval(id);
    }
    this._timers.clear();
  }

  async _connect() {
    if (this._stopped) return;
    this._setStatus(this._attempt === 0 ? "connecting" : "reconnecting");
    let ticket;
    try {
      ticket = await this.getTicket();
    } catch (err) {
      const code = err?.response?.status;
      if (code === 403 || code === 404) {
        this._setStatus("refused", err?.response?.data?.detail || "Not allowed");
        this._stopped = true;
        return;
      }
      return this._scheduleReconnect();
    }
    if (this._stopped) return;
    const path = ticket.ws_path;
    const ws = new this.WS(`${this.base}${path}?ticket=${encodeURIComponent(ticket.ticket)}`);
    ws.binaryType = "arraybuffer";
    this._ws = ws;
    ws.onopen = () => {
      const hello = {
        type: "hello",
        contract_version: CONTRACT_VERSION,
        role: this.role,
        client: this.client,
      };
      if (this.role === "subscriber" && this.lastSeq != null) hello.last_seq = this.lastSeq;
      ws.send(JSON.stringify(hello));
    };
    ws.onmessage = (ev) => this._onMessage(ws, ev.data);
    ws.onclose = (ev) => this._onClose(ws, ev);
    ws.onerror = () => {
      /* onclose follows */
    };
  }

  _onClose(ws, ev) {
    if (ws !== this._ws) return;
    this._ws = null;
    this._clearTimers();
    if (this._stopped) return;
    if (PERMANENT_CLOSE.has(ev?.code)) {
      this._stopped = true;
      this._setStatus("refused", ev.reason || `Closed (${ev.code})`);
      return;
    }
    this._scheduleReconnect();
  }

  _scheduleReconnect() {
    if (this._stopped) return;
    const base = BACKOFF_MS[Math.min(this._attempt, BACKOFF_MS.length - 1)];
    this._attempt += 1;
    const jitter = base * 0.3 * (this.random() * 2 - 1);
    this._setStatus(globalThis.navigator?.onLine === false ? "offline" : "reconnecting");
    this._timer(() => this._connect(), Math.max(100, base + jitter));
  }

  _reconnectNow() {
    this._clearTimers();
    if (this._ws) {
      try {
        this._ws.close();
      } catch {
        /* ignore */
      }
      this._ws = null;
    }
    this._attempt = Math.max(1, this._attempt);
    this._connect();
  }

  _watchdog() {
    // Called on every message. No message for 3 heartbeats = dead link.
    if (this._deadTimer) {
      clearTimeout(this._deadTimer);
      this._timers.delete(this._deadTimer);
    }
    this._deadTimer = this._timer(() => {
      if (this._ws) {
        try {
          this._ws.close(4000);
        } catch {
          /* ignore */
        }
      }
      this._onClose(this._ws, { code: 4000 });
    }, this.heartbeatS * 3000);
  }

  // ------------------------------------------------------------- incoming
  _onMessage(ws, data) {
    if (ws !== this._ws) return;
    this._watchdog();
    if (typeof data !== "string") {
      let frame;
      try {
        frame = decodeFrame(data);
      } catch {
        return;
      }
      this.on.frame(frame, data);
      return;
    }
    let msg;
    try {
      msg = JSON.parse(data);
    } catch {
      return;
    }
    switch (msg.type) {
      case "welcome":
        this._attempt = 0;
        this.heartbeatS = msg.heartbeat_s || 5;
        this._watchdog(); // restart the dead-link timer with the server's interval
        this.level = msg.level ?? 0;
        this.publisherOnline = msg.publisher_online;
        this._setStatus("live");
        this.on.welcome(msg);
        this.on.presence(msg.publisher_online);
        this._startPinging();
        if (this.role === "publisher") for (const ev of this.unacked.values()) this._send(ev);
        break;
      case "ping":
        this._send({ type: "pong", id: msg.id });
        break;
      case "pong": {
        const sent = this._pings.get(msg.id);
        if (sent != null) {
          this._pings.delete(msg.id);
          const sample = performance.now() - sent;
          this.rttMs = this.rttMs == null ? sample : 0.7 * this.rttMs + 0.3 * sample;
        }
        break;
      }
      case "event":
        if (typeof msg.seq === "number") {
          if (this.lastSeq != null && msg.seq <= this.lastSeq) return; // already seen
          this.lastSeq = msg.seq;
        }
        this.on.event(msg);
        break;
      case "ack":
        this.unacked.delete(msg.id);
        break;
      case "pose":
        this.on.pose(msg.landmarks || [], msg);
        break;
      case "presence":
        this.publisherOnline = msg.publisher_online;
        this.on.presence(msg.publisher_online);
        break;
      case "level":
        this.level = msg.level;
        this.on.level(msg.level, msg);
        break;
      case "stats":
        this.level = msg.level;
        this.publisherOnline = msg.publisher_online;
        this.on.stats(msg);
        break;
      case "error":
        this.on.error(msg.detail);
        break;
      default:
        break;
    }
  }

  _startPinging() {
    const tick = () => {
      if (!this._ws || this._ws.readyState !== 1) return;
      this._pingId += 1;
      this._pings.set(this._pingId, performance.now());
      if (this._pings.size > 10) this._pings.delete(this._pings.keys().next().value);
      this._send({ type: "ping", id: this._pingId });
      this._timer(tick, this.heartbeatS * 1000);
    };
    this._timer(tick, 200);
  }

  _send(obj) {
    if (!this._ws || this._ws.readyState !== 1) return false;
    this._ws.send(
      typeof obj === "string" || obj instanceof ArrayBuffer ? obj : JSON.stringify(obj),
    );
    return true;
  }

  // ------------------------------------------------------------- publisher
  /** Send one frame (fields object or 20-byte ArrayBuffer). Newest-frame-only. */
  sendFrame(frame) {
    if (this.role !== "publisher") throw new Error("only publishers send frames");
    const now = performance.now();
    if (!this._framePacer.ready(now, LEVELS[this.level].frameHz)) return false; // thinned by quality level
    this.frameSeq += 1;
    const buf =
      frame instanceof ArrayBuffer
        ? frame
        : encodeFrame({ ...frame, seq: frame.seq ?? this.frameSeq, level: this.level });
    if (!this._ws || this._ws.readyState !== 1) {
      this.dropped += 1;
      return false;
    }
    if (this._ws.bufferedAmount > MAX_BUFFERED) {
      if (this._pendingFrame) this.dropped += 1; // replaced: newest wins
      this._pendingFrame = buf;
      if (!this._flushTimer) this._flushTimer = this._timer(() => this._flushPending(), 50);
      return false;
    }
    this._ws.send(buf);
    this.sent += 1;
    return true;
  }

  _flushPending() {
    this._flushTimer = null;
    if (!this._pendingFrame || !this._ws || this._ws.readyState !== 1) return;
    if (this._ws.bufferedAmount > MAX_BUFFERED) {
      this._flushTimer = this._timer(() => this._flushPending(), 50);
      return;
    }
    this._ws.send(this._pendingFrame);
    this._pendingFrame = null;
    this.sent += 1;
  }

  sendPose(landmarks) {
    if (!this._posePacer.ready(performance.now(), LEVELS[this.level].poseHz)) return false;
    return this._send({ type: "pose", landmarks });
  }

  /** Events are never dropped: kept until the server acks them, re-sent after a reconnect. */
  sendEvent(name, data = {}, t = null) {
    const msg = { type: "event", id: newEventId(this.client), name, data, t };
    this.unacked.set(msg.id, msg);
    this._send(msg);
    return msg.id;
  }
}
