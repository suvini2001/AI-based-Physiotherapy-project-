/**
 * liveFrame.js — the 20-byte live frame, JavaScript side.
 * Mirror of network/live_frame.py. Layout (little-endian), see Formats.md:
 *
 *   0  uint8   version (1)      1  float32 timestamp (s)    5  float32 joint_angle (NaN = none)
 *   9  uint8   state            10 uint16  rep_count        12 uint8   fault
 *   13 uint32  seq (0 = unset)  17 uint8   level (0-3)      18 2 bytes reserved
 *
 * contracts/fixtures/live_frame_roundtrip.json is written by Python; the unit
 * test checks this file decodes it and encodes back to the same bytes.
 */
export const FRAME_SIZE = 20;
export const FRAME_VERSION = 1;

export const STATE = {
  READY: 0,
  CALIB: 1,
  COUNT: 2,
  COMPLETE: 3,
  TRACKING_LOST: 4,
  CALIBRATION_FAILED: 5,
};
export const FAULT = { none: 0, elbow_too_low: 1, body_sway: 2, incomplete_rom: 3, other: 255 };

const STATE_NAMES = Object.fromEntries(Object.entries(STATE).map(([k, v]) => [v, k]));
const FAULT_NAMES = Object.fromEntries(Object.entries(FAULT).map(([k, v]) => [v, k]));

/** Fault name (or free text from the pipeline) -> code. Same rule as Python fault_code(). */
export function faultCode(fault) {
  if (fault == null || fault === "" || fault === "none") return 0;
  if (typeof fault === "number") return fault & 0xff;
  const key = String(fault).trim().toLowerCase().replaceAll(" ", "_");
  return key in FAULT && key !== "none" && key !== "other" ? FAULT[key] : FAULT.other;
}

function stateCode(state) {
  if (typeof state === "number") return state & 0xff;
  return STATE[state] ?? STATE.READY;
}

/**
 * Encode one frame. Accepts names or codes:
 *   { timestamp, joint_angle (null ok), state: 'COUNT' | 2, rep_count, fault: 'body_sway' | 2, seq, level }
 * Returns an ArrayBuffer of 20 bytes.
 */
export function encodeFrame(f) {
  const buf = new ArrayBuffer(FRAME_SIZE);
  const dv = new DataView(buf);
  const angle = f.joint_angle == null ? NaN : Number(f.joint_angle);
  dv.setUint8(0, FRAME_VERSION);
  dv.setFloat32(1, Number(f.timestamp ?? 0), true);
  dv.setFloat32(5, angle, true);
  dv.setUint8(9, stateCode(f.state ?? "READY"));
  dv.setUint16(10, Math.max(0, Math.min(65535, f.rep_count | 0)), true);
  dv.setUint8(12, faultCode(f.fault ?? f.fault_code));
  dv.setUint32(13, (f.seq ?? 0) >>> 0, true);
  dv.setUint8(17, Math.max(0, Math.min(3, f.level | 0)));
  return buf;
}

// Same result as Python's round(x, d) except on exact decimal ties, which
// float32 angles and timestamps practically never hit.
const pyRound = (v, d) => Number(v.toFixed(d));

/** Decode 20 bytes (ArrayBuffer, Uint8Array or DataView). Throws on a bad frame. */
export function decodeFrame(data) {
  const bytes =
    data instanceof DataView
      ? new Uint8Array(data.buffer, data.byteOffset, data.byteLength)
      : data instanceof ArrayBuffer
        ? new Uint8Array(data)
        : data;
  if (!bytes || bytes.byteLength < FRAME_SIZE)
    throw new Error(`Frame too short: ${bytes?.byteLength ?? 0} bytes`);
  const dv = new DataView(bytes.buffer, bytes.byteOffset, FRAME_SIZE);
  const version = dv.getUint8(0);
  if (version !== FRAME_VERSION) throw new Error(`Unknown frame version: ${version}`);
  const angle = dv.getFloat32(5, true);
  const fcode = dv.getUint8(12);
  return {
    version,
    timestamp: pyRound(dv.getFloat32(1, true), 3),
    joint_angle: Number.isNaN(angle) ? null : pyRound(angle, 2),
    state: STATE_NAMES[dv.getUint8(9)] ?? "READY",
    rep_count: dv.getUint16(10, true),
    fault: fcode === 0 ? null : (FAULT_NAMES[fcode] ?? null),
    seq: dv.getUint32(13, true),
    level: dv.getUint8(17),
  };
}

export function toHex(buf) {
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

export function fromHex(hex) {
  const out = new Uint8Array(hex.length / 2);
  for (let i = 0; i < out.length; i++) out[i] = parseInt(hex.slice(i * 2, i * 2 + 2), 16);
  return out.buffer;
}
