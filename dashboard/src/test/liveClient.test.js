import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { LiveClient } from "@/live/liveClient.js";
import { encodeFrame } from "@/live/liveFrame.js";

/** A fake WebSocket the test drives by hand. */
class FakeWS {
  static all = [];
  constructor(url) {
    this.url = url;
    this.readyState = 0;
    this.sent = [];
    this.bufferedAmount = 0;
    FakeWS.all.push(this);
  }
  send(d) {
    this.sent.push(d);
  }
  close(code = 1000) {
    this.readyState = 3;
    this.onclose?.({ code });
  }
  // test helpers
  open() {
    this.readyState = 1;
    this.onopen?.();
  }
  server(msg) {
    this.onmessage?.({
      data: typeof msg === "string" || msg instanceof ArrayBuffer ? msg : JSON.stringify(msg),
    });
  }
  drop(code = 1006, reason = "") {
    this.readyState = 3;
    this.onclose?.({ code, reason });
  }
  json() {
    return this.sent.filter((s) => typeof s === "string").map((s) => JSON.parse(s));
  }
}

const welcome = (extra = {}) => ({
  type: "welcome",
  contract_version: 1,
  patient_id: 1,
  role: "subscriber",
  heartbeat_s: 5,
  level: 0,
  frame_hz: 10,
  pose_hz: 10,
  event_seq: 0,
  publisher_online: true,
  resumed: false,
  ...extra,
});

async function flush() {
  for (let i = 0; i < 5; i++) await Promise.resolve();
}

function make(role, on = {}) {
  let n = 0;
  return new LiveClient({
    role,
    client: "test",
    wsUrl: "ws://x",
    WebSocketImpl: FakeWS,
    random: () => 0.5,
    getTicket: async () => ({ ticket: `t${++n}`, ws_path: "/ws/live/1" }),
    on,
  });
}

beforeEach(() => {
  FakeWS.all = [];
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
});

describe("LiveClient", () => {
  it("sends hello, goes live on welcome, answers pings", async () => {
    const statuses = [];
    const c = make("subscriber", { status: (s) => statuses.push(s) });
    c.start();
    await flush();
    const ws = FakeWS.all[0];
    expect(ws.url).toBe("ws://x/ws/live/1?ticket=t1");
    ws.open();
    expect(ws.json()[0]).toMatchObject({ type: "hello", contract_version: 1, role: "subscriber" });
    ws.server(welcome());
    expect(c.status).toBe("live");
    ws.server({ type: "ping", id: 4 });
    expect(ws.json().at(-1)).toEqual({ type: "pong", id: 4 });
    expect(statuses).toEqual(["connecting", "live"]);
    c.stop();
  });

  it("decodes binary frames and ignores events it already saw", async () => {
    const frames = [],
      events = [];
    const c = make("subscriber", {
      frame: (f) => frames.push(f),
      event: (e) => events.push(e.seq),
    });
    c.start();
    await flush();
    const ws = FakeWS.all[0];
    ws.open();
    ws.server(welcome());
    ws.server(encodeFrame({ timestamp: 1, joint_angle: 90, state: "COUNT", rep_count: 2 }));
    expect(frames[0]).toMatchObject({ joint_angle: 90, rep_count: 2, state: "COUNT" });
    for (const seq of [1, 2, 2, 1, 3])
      ws.server({ type: "event", seq, id: `e${seq}`, name: "rep_done", data: {} });
    expect(events).toEqual([1, 2, 3]);
    c.stop();
  });

  it("reconnects with a new ticket and resumes from the last event", async () => {
    const c = make("subscriber");
    c.start();
    await flush();
    const first = FakeWS.all[0];
    first.open();
    first.server(welcome());
    first.server({ type: "event", seq: 7, id: "e7", name: "rep_done", data: {} });
    first.drop(1006);
    expect(c.status).toBe("reconnecting");
    await vi.advanceTimersByTimeAsync(600); // first back-off step is 0.5 s
    const second = FakeWS.all[1];
    expect(second.url).toContain("ticket=t2");
    second.open();
    expect(second.json()[0].last_seq).toBe(7);
    c.stop();
  });

  it("stops retrying on a permanent refusal", async () => {
    const c = make("subscriber");
    c.start();
    await flush();
    FakeWS.all[0].open();
    FakeWS.all[0].drop(4403, "ticket is for another patient");
    expect(c.status).toBe("refused");
    await vi.advanceTimersByTimeAsync(20000);
    expect(FakeWS.all).toHaveLength(1);
  });

  it("a ticket refused with 403 means not assigned: no retry", async () => {
    const c = new LiveClient({
      role: "subscriber",
      wsUrl: "ws://x",
      WebSocketImpl: FakeWS,
      getTicket: async () => {
        const e = new Error("no");
        e.response = { status: 403, data: { detail: "Not assigned to this patient" } };
        throw e;
      },
    });
    const seen = [];
    c.on.status = (s, d) => seen.push([s, d]);
    c.start();
    await flush();
    expect(seen.at(-1)).toEqual(["refused", "Not assigned to this patient"]);
  });

  it("declares a silent link dead after 3 heartbeats and reconnects", async () => {
    const c = make("subscriber");
    c.start();
    await flush();
    const ws = FakeWS.all[0];
    ws.open();
    ws.server(welcome({ heartbeat_s: 1 }));
    await vi.advanceTimersByTimeAsync(3100);
    expect(c.status).toBe("reconnecting");
    c.stop();
  });

  it("publisher: events wait for an ack and are re-sent after a reconnect", async () => {
    const c = make("publisher");
    c.start();
    await flush();
    const a = FakeWS.all[0];
    a.open();
    a.server(welcome({ role: "publisher" }));
    const id1 = c.sendEvent("rep_done", { rep_count: 1 });
    const id2 = c.sendEvent("rep_done", { rep_count: 2 });
    a.server({ type: "ack", id: id1, seq: 1, duplicate: false });
    expect([...c.unacked.keys()]).toEqual([id2]);
    a.drop();
    c.sendEvent("rep_done", { rep_count: 3 }); // made while offline: kept
    await vi.advanceTimersByTimeAsync(600);
    const b = FakeWS.all[1];
    b.open();
    b.server(welcome({ role: "publisher" }));
    const resent = b
      .json()
      .filter((m) => m.type === "event")
      .map((m) => m.data.rep_count);
    expect(resent).toEqual([2, 3]);
    c.stop();
  });

  it("publisher: newest frame only when the socket is backed up", async () => {
    const c = make("publisher");
    c.start();
    await flush();
    const ws = FakeWS.all[0];
    ws.open();
    ws.server(welcome({ role: "publisher" }));
    const frame = (n) => ({ timestamp: n, joint_angle: n, state: "COUNT", rep_count: n });
    vi.advanceTimersByTime(200);
    expect(c.sendFrame(frame(1))).toBe(true);
    ws.bufferedAmount = 1e6; // slow link: socket full
    for (let n = 2; n <= 5; n++) {
      vi.advanceTimersByTime(110);
      c.sendFrame(frame(n));
    }
    expect(c.dropped).toBe(3); // 2, 3, 4 replaced by newer frames
    ws.bufferedAmount = 0;
    await vi.advanceTimersByTimeAsync(60);
    const binaries = ws.sent.filter((s) => s instanceof ArrayBuffer);
    expect(binaries).toHaveLength(2); // frame 1, then only frame 5
    c.stop();
  });

  it("publisher: sends fewer frames at a lower quality level", async () => {
    const c = make("publisher");
    c.start();
    await flush();
    const ws = FakeWS.all[0];
    ws.open();
    ws.server(welcome({ role: "publisher" }));
    ws.server({ type: "level", level: 3, frame_hz: 1, pose_hz: 0 });
    let sent = 0;
    for (let i = 0; i < 100; i++) {
      vi.advanceTimersByTime(100);
      if (c.sendFrame({ timestamp: i, joint_angle: 1, rep_count: 0 })) sent += 1;
    }
    expect(sent).toBeGreaterThanOrEqual(9); // 10 s at 1 frame a second
    expect(sent).toBeLessThanOrEqual(12);
    expect(c.sendPose([[12, 0.5, 0.5]])).toBe(false); // no skeleton at level 3
    c.stop();
  });
});

describe("Pacer", () => {
  it("lets a jittery 10 Hz source through and caps a lower rate", async () => {
    const { Pacer } = await import("@/live/liveClient.js");
    let p = new Pacer(),
      sent = 0,
      t = 0,
      seed = 1;
    const rnd = () => {
      seed = (seed * 16807) % 2147483647;
      return seed / 2147483647;
    };
    for (let i = 0; i < 600; i++) {
      t += 100 + (rnd() * 40 - 20);
      if (p.ready(t, 10)) sent += 1;
    }
    expect(sent).toBeGreaterThanOrEqual(585); // >= 97.5% of a jittery source
    p = new Pacer();
    sent = 0;
    t = 0;
    for (let i = 0; i < 600; i++) {
      t += 100;
      if (p.ready(t, 1)) sent += 1;
    }
    expect(sent).toBeGreaterThanOrEqual(59);
    expect(sent).toBeLessThanOrEqual(62);
  });
});
