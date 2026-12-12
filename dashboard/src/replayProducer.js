/**
 * replayProducer.js — Person B, Week 1 (updated for the live channel, Week 4).
 * Replays recorded "sessions" as a stream of 20-byte live frames, so the live
 * channel and dashboard can be built and tested without a real phone.
 * Frames use the shared encoder in live/liveFrame.js (Formats.md layout).
 *
 * Switches let you simulate a bad network:
 *   drop   — fraction of frames thrown away (0..1)
 *   pause  — pauseFor(ms) freezes the stream, mimicking a stall
 *   jitter — +/- ms randomness added to the 100ms (10 Hz) frame interval
 *
 * Usage (browser or Node):
 *   const p = new ReplayProducer(MOCK_SESSIONS[0], { drop: 0.1, jitter: 40 });
 *   p.onFrame = (buf, fields) => client.sendFrame(buf);   // buf is a 20-byte ArrayBuffer
 *   p.onPose = (landmarks) => client.sendPose(landmarks);  // synthetic right arm + torso
 *   p.onRep = (repCount, fault) => client.sendEvent('rep_done', { rep_count: repCount, fault })
 *   p.start();  ...  p.pauseFor(2000);  ...  p.stop();
 */
import { encodeFrame as encode, STATE, FAULT } from './live/liveFrame'

export { STATE, FAULT }

/** Encode one frame to the 20-byte layout in Formats.md (kept for old callers). */
export function encodeFrame(fields) {
  return encode(fields)
}

/** A few synthetic sessions: a clean rep stream, one with a fault, one short. */
export function makeMockSessions() {
  const repWave = (n, peak, fault) => {
    const frames = []
    for (let r = 0; r < n; r++) {
      for (let k = 0; k < 20; k++) {                   // 20 frames per rep ≈ 2s at 10Hz
        // Elbow angle: 160 (arm straight) -> 160-peakFlex -> 160
        const flex = (peak - 40) * Math.sin((k / 20) * Math.PI)
        frames.push({
          joint_angle: Math.round(160 - flex),
          state: STATE.COUNT,
          rep_count: k === 19 ? r + 1 : r,
          fault_code: fault && r >= n - 2 ? fault : FAULT.none,
        })
      }
    }
    return frames
  }
  return [
    { id: 'clean', frames: repWave(10, 150, FAULT.none) },
    { id: 'shoulder_hike', frames: repWave(10, 150, FAULT.body_sway) },
    { id: 'shallow', frames: repWave(6, 110, FAULT.incomplete_rom) },
  ]
}
export const MOCK_SESSIONS = makeMockSessions()

/**
 * Synthetic landmarks [index, x, y] for a person facing the camera, right arm
 * (landmarks 12 shoulder, 14 elbow, 16 wrist) bending to `angle` degrees.
 */
export function poseFor(angle) {
  const sh = [0.42, 0.35], el = [0.40, 0.52]
  const upper = Math.atan2(el[1] - sh[1], el[0] - sh[0])
  const fore = upper + Math.PI - (angle * Math.PI) / 180       // interior angle at the elbow
  const wr = [el[0] + 0.16 * Math.cos(fore), el[1] + 0.16 * Math.sin(fore)]
  const clamp = v => Math.min(1, Math.max(0, Math.round(v * 1e4) / 1e4))
  const pts = {
    11: [0.58, 0.35], 12: sh, 13: [0.60, 0.52], 14: el, 15: [0.61, 0.68], 16: wr,
    23: [0.55, 0.70], 24: [0.45, 0.70],
  }
  return Object.entries(pts).map(([i, [x, y]]) => [Number(i), clamp(x), clamp(y)])
}

export class ReplayProducer {
  constructor(session, opts = {}) {
    this.frames = session.frames
    this.drop = opts.drop ?? 0        // 0..1
    this.jitter = opts.jitter ?? 0    // ms
    this.hz = opts.hz ?? 10
    this.loop = opts.loop ?? false
    this.i = 0
    this._timer = null
    this._pausedUntil = 0
    this.onFrame = () => {}           // override: (20-byte ArrayBuffer, fields)
    this.onPose = () => {}            // override: (landmarks)
    this.onRep = () => {}             // override: (rep_count, fault code)
    this.onEnd = () => {}
    this.t0 = null
    this._lastRep = 0
  }
  _interval() {
    const base = 1000 / this.hz
    return base + (this.jitter ? (Math.random() * 2 - 1) * this.jitter : 0)
  }
  _tick() {
    if (this.i >= this.frames.length) {
      if (!this.loop) { this.stop(); this.onEnd(); return }
      this.i = 0; this._lastRep = 0
    }
    const now = Date.now()
    if (now >= this._pausedUntil) {
      const f = this.frames[this.i++]
      if (this.t0 == null) this.t0 = now
      if (f.rep_count > this._lastRep) {               // events are sent even if the frame is dropped
        this._lastRep = f.rep_count
        this.onRep(f.rep_count, f.fault_code)
      }
      if (Math.random() >= this.drop) {                // else: frame dropped
        const fields = { timestamp: (now - this.t0) / 1000, ...f, fault: f.fault_code }
        this.onFrame(encode(fields), fields)
        this.onPose(poseFor(f.joint_angle))
      }
    }
    this._timer = setTimeout(() => this._tick(), Math.max(1, this._interval()))
  }
  start() { if (!this._timer) { this.t0 = null; this._tick() } return this }
  stop() { clearTimeout(this._timer); this._timer = null; return this }
  pauseFor(ms) { this._pausedUntil = Date.now() + ms; return this }   // simulate a stall
}
