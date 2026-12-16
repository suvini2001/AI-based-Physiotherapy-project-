/**
 * quality.js — quality levels of the live channel (mirror of network/quality.py).
 * The SERVER decides the level for each connection; this file only describes
 * what each level means so the screens can say it in plain words.
 * backend/tests/test_contracts.py checks these numbers match the Python table.
 */
export const LEVELS = {
  0: { frameHz: 10, poseHz: 10 },
  1: { frameHz: 10, poseHz: 5 },
  2: { frameHz: 5, poseHz: 0 },
  3: { frameHz: 1, poseHz: 0 },
};

export const LEVEL_LABEL = {
  0: "Full quality",
  1: "Reduced skeleton",
  2: "Numbers only",
  3: "Minimum (weak network)",
};

/** Connection badge: one word + a colour for the current link. */
export function badgeFor({ status, level, publisherOnline }) {
  if (status === "offline") return { text: "Offline", tone: "bad" };
  if (status === "connecting") return { text: "Connecting…", tone: "wait" };
  if (status === "reconnecting") return { text: "Reconnecting…", tone: "wait" };
  if (publisherOnline === false) return { text: "Patient not streaming", tone: "idle" };
  if (level >= 3) return { text: "Weak network", tone: "bad" };
  if (level >= 1) return { text: "Slow network", tone: "warn" };
  return { text: "Live", tone: "good" };
}

export const TONE_CLASS = {
  good: "bg-emerald-100 text-emerald-800 border-emerald-300",
  warn: "bg-amber-100 text-amber-800 border-amber-300",
  bad: "bg-red-100 text-red-800 border-red-300",
  wait: "bg-sky-100 text-sky-800 border-sky-300",
  idle: "bg-slate-100 text-slate-700 border-slate-300",
};
