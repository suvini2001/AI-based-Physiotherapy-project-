/**
 * Real API for the PhysioAI dashboard.
 *
 * Same function names and return types as the old mock API, so the pages do not
 * change. Every function now calls the FastAPI backend (VITE_API_URL) and turns
 * its JSON into the types in ./types.ts.
 *
 * Kept only on this device (the server has no endpoint for them): patient
 * settings, which messages were read, and the clinician's extra notes.
 */
import {
  DEFAULT_SETTINGS,
  type AgentInsights,
  type AuthSession,
  type AuditLogEntry,
  type Exercise,
  type FaultCode,
  type Language,
  type Patient,
  type PatientMessage,
  type PatientSettings,
  type Physio,
  type Prescription,
  type Rep,
  type Role,
  type Session,
} from "./types";
import { SETUP_KEY } from "@/lib/setup-choice";

export type {
  AgentInsights,
  AuthSession,
  AuditLogEntry,
  Exercise,
  FaultCode,
  Language,
  Patient,
  PatientMessage,
  PatientSettings,
  Physio,
  Prescription,
  Rep,
  Role,
  Session,
  SessionFeedback,
} from "./types";
export { DEFAULT_SETTINGS, EXERCISE_LABELS, FAULT_LABELS } from "./types";

// ---------------------------------------------------------------------------
// HTTP
// ---------------------------------------------------------------------------
export const BASE: string = (
  (import.meta.env["VITE_API_URL"] as string | undefined) ?? "http://localhost:8000"
).replace(/\/$/, "");

const AUTH_KEY = "physioai.auth.v1";
const CLINIC_TOKEN_KEY = "physio_token"; // same keys as the old dashboard
const PATIENT_TOKEN_KEY = "patient_token";
const DRAFT_KEY = "physioai.unsaved-session.v1";
const SETTINGS_KEY = "physioai.settings.v1";
const READ_KEY = "physioai.read-messages.v1";
const NOTES_KEY = "physioai.local-notes.v1";

const browser = typeof window !== "undefined";

function readJson<T>(storage: Storage | undefined, key: string, fallback: T): T {
  if (!storage) return fallback;
  try {
    const raw = storage.getItem(key);
    return raw ? (JSON.parse(raw) as T) : fallback;
  } catch {
    return fallback;
  }
}
function writeJson(storage: Storage | undefined, key: string, value: unknown) {
  storage?.setItem(key, JSON.stringify(value));
}
const local = () => (browser ? window.localStorage : undefined);
const sessionStore = () => (browser ? window.sessionStorage : undefined);

function tokenFor(role: Role): string | null {
  if (!browser) return null;
  return role === "clinic"
    ? window.localStorage.getItem(CLINIC_TOKEN_KEY)
    : window.sessionStorage.getItem(PATIENT_TOKEN_KEY);
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

type Body = BodyInit | Record<string, unknown> | unknown[] | null;

async function request<T>(
  path: string,
  options: {
    method?: string;
    body?: Body;
    role?: Role;
    /** Public endpoint: send no sign-in token at all. */
    noAuth?: boolean;
    timeoutMs?: number;
    headers?: Record<string, string>;
  } = {},
): Promise<T> {
  const role = options.noAuth ? null : (options.role ?? currentRole());
  const headers: Record<string, string> = { ...(options.headers ?? {}) };
  const token = role ? tokenFor(role) : null;
  if (token) headers["Authorization"] = `Bearer ${token}`;

  let body: BodyInit | null = null;
  const raw = options.body ?? null;
  if (raw instanceof Blob || raw instanceof URLSearchParams || raw instanceof FormData) {
    body = raw;
  } else if (raw !== null) {
    body = JSON.stringify(raw);
    headers["Content-Type"] = "application/json";
  }

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), options.timeoutMs ?? 15000);
  let response: Response;
  try {
    response = await fetch(`${BASE}${path}`, {
      method: options.method ?? (body ? "POST" : "GET"),
      headers,
      body,
      signal: controller.signal,
    });
  } catch {
    throw new ApiError("Cannot reach the PhysioAI server. Check your internet connection.", 0);
  } finally {
    clearTimeout(timer);
  }

  if (response.status === 401 && token) {
    clearAuth();
    // Tell the open page (RequireRole) to go to the sign-in screen.
    if (browser) window.dispatchEvent(new CustomEvent("physioai-signed-out", { detail: role }));
    throw new ApiError("Your sign-in has expired. Please sign in again.", 401);
  }
  if (!response.ok) {
    let detail = `Request failed (${response.status}).`;
    try {
      const data = (await response.json()) as { detail?: unknown };
      if (typeof data.detail === "string") detail = data.detail;
    } catch {
      /* not JSON */
    }
    throw new ApiError(detail, response.status);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

// ---------------------------------------------------------------------------
// Backend JSON shapes (only the fields used here)
// ---------------------------------------------------------------------------
interface RawPatientRow {
  id: number;
  patient_id: string | null;
  name: string;
  dob: string | null;
  notes: string | null;
  prescription: { exercise: Exercise; target_reps: number; target_rom: number | null } | null;
  assigned_to_me: boolean;
  needs_attention?: boolean;
  attention_reasons?: string[];
}
interface RawPatientMe {
  id: number;
  patient_id: string | null;
  name: string;
  email?: string | null;
}
interface RawPrescription {
  id: number;
  version: number;
  exercise: Exercise;
  target_reps: number;
  target_rom: number | null;
  prescribed_by: string | null;
  created_at: string | null;
}
interface RawSessionRow {
  id: number;
  exercise: Exercise;
  total_reps: number;
  mean_rom: number | null;
  mean_quality: number | null;
  date: string;
  practice?: boolean;
  review_state?: Session["reviewState"];
  needs_attention?: boolean;
}
interface RawRep {
  rep_number: number;
  max_angle: number | null;
  min_angle: number | null;
  rom: number | null;
  duration_s: number | null;
  quality_score: number | null;
  faults?: string[];
}
interface RawInsights {
  id: number;
  session_id: number;
  coaching_status: "pending_review" | "approved" | "needs_physio_rewrite" | string;
  needs_attention?: boolean;
  assessment?: { quality_band?: string; summary_for_physio?: string };
  progress?: { trend?: string; summary_for_physio?: string };
  review?: {
    needs_physio_attention?: boolean;
    flags?: (string | { code?: string; severity?: string; evidence?: string })[];
  };
  coaching?: { patient_message?: string; approved_message?: string; cue_ids?: string[] };
  agent_trace?: { from?: string; to?: string; message?: unknown; reply_summary?: string }[];
}
interface RawFeedback {
  id: number;
  session_id: number;
  physio_id: string;
  message: string;
  next_target_reps: number | null;
  internal?: boolean;
  created_at: string | null;
  session?: { date: string; exercise: string; total_reps: number; mean_rom: number | null } | null;
}

/** Newest first. Times are compared as instants, so "…Z" and "…+05:30" sort correctly. */
const newestFirst = (a: PatientMessage, b: PatientMessage): number =>
  (Date.parse(b.createdAt) || 0) - (Date.parse(a.createdAt) || 0);

// ---------------------------------------------------------------------------
// Converters
// ---------------------------------------------------------------------------
/** Quality arrives as 0-1 or 0-100; the pages show 0-100. */
const pct = (value: number | null | undefined): number =>
  value == null ? 0 : Math.round(value <= 1 ? value * 100 : value);
const round = (value: number | null | undefined): number => Math.round(value ?? 0);

/** The server stores fault sentences; the pages use codes (same rules as agents_integration.py). */
const FAULT_RULES: [string[], FaultCode][] = [
  [["slow down", "too fast"], "TOO_FAST"],
  [["shoulders level"], "ASYMMETRY"],
  [["shoulder down", "shrug"], "SHOULDER_HIKE"],
  [["back straight", "leaning"], "TRUNK_LEAN"],
  [["bend your elbow", "incomplete flexion"], "ROM_INCOMPLETE_FLEX"],
  [["raise your arm", "a little higher"], "ROM_INCOMPLETE_RAISE"],
  [["incomplete extension", "straighten your arm"], "ROM_INCOMPLETE_EXTEND"],
  [["lower your arm"], "ROM_INCOMPLETE_LOWER"],
];
function faultCode(text: string): FaultCode | null {
  const t = text.trim().toLowerCase();
  if (!t || t === "ok") return null;
  for (const [needles, code] of FAULT_RULES) if (needles.some((n) => t.includes(n))) return code;
  return "OTHER";
}

function toPatient(row: RawPatientRow | RawPatientMe, me = ""): Patient {
  const full = row as Partial<RawPatientRow>;
  const extra = readJson<Record<string, string[]>>(local(), NOTES_KEY, {})[String(row.id)] ?? [];
  const patient: Patient = {
    id: String(row.id),
    name: row.name,
    dob: full.dob ?? "",
    notes: [full.notes ?? "", ...extra].filter(Boolean).join("\n"),
    assignedPhysioId: full.assigned_to_me ? me : "",
    language: readSettings(String(row.id)).language,
  };
  if (row.patient_id) patient.code = row.patient_id;
  if (full.attention_reasons?.includes("escalated_by_clinician")) patient.escalated = true;
  return patient;
}

function toPrescription(row: RawPrescription, patientId: string): Prescription {
  return {
    id: String(row.id),
    patientId,
    exercise: row.exercise,
    targetReps: row.target_reps,
    targetRom: row.target_rom ?? 0,
    notes: "",
    createdAt: row.created_at ?? "",
  };
}

function toRep(row: RawRep): Rep {
  const minAngle = round(row.min_angle);
  const maxAngle = round(row.max_angle);
  const faults = (row.faults ?? [])
    .map(faultCode)
    .filter((code): code is FaultCode => code !== null);
  return {
    repNumber: row.rep_number,
    minAngle,
    maxAngle,
    rom: round(row.rom ?? maxAngle - minAngle),
    durationSec: Math.round((row.duration_s ?? 0) * 10) / 10,
    qualityScore: pct(row.quality_score),
    faults: [...new Set(faults)],
    // The server keeps no per-rep angle curve; draw start -> peak -> end.
    angles: [minAngle, maxAngle, minAngle],
  };
}

function noInsights(sessionId: string): AgentInsights {
  return {
    sessionId,
    assessment: {
      qualityBand: "fair",
      summary: "The agents have not reported on this session yet.",
    },
    progress: { trend: "insufficient_history", summary: "Not available yet." },
    review: { needsPhysioAttention: false, flags: [] },
    coaching: { patientMessage: "", cueIds: [], status: "pending_review" },
    agentTrace: [],
  };
}

function toInsights(raw: RawInsights): AgentInsights {
  const band = raw.assessment?.quality_band;
  const trend = raw.progress?.trend;
  const status: AgentInsights["coaching"]["status"] =
    raw.coaching_status === "approved"
      ? "approved"
      : raw.coaching_status === "needs_physio_rewrite"
        ? "rejected"
        : "pending_review";
  return {
    sessionId: String(raw.session_id),
    insightId: raw.id,
    assessment: {
      qualityBand: band === "good" || band === "poor" ? band : "fair",
      summary: raw.assessment?.summary_for_physio ?? "",
    },
    progress: {
      trend:
        trend === "improving" || trend === "stable" || trend === "declining"
          ? trend
          : "insufficient_history",
      summary: raw.progress?.summary_for_physio ?? "",
    },
    review: {
      needsPhysioAttention: Boolean(raw.review?.needs_physio_attention ?? raw.needs_attention),
      flags: (raw.review?.flags ?? []).map((flag) =>
        typeof flag === "string"
          ? flag
          : `${flag.code ?? "FLAG"}${flag.severity ? ` (${flag.severity})` : ""}${flag.evidence ? `: ${flag.evidence}` : ""}`,
      ),
    },
    coaching: {
      patientMessage: raw.coaching?.approved_message ?? raw.coaching?.patient_message ?? "",
      cueIds: raw.coaching?.cue_ids ?? [],
      status,
    },
    agentTrace: (raw.agent_trace ?? []).map((t) => ({
      step: `${t.from ?? ""} → ${t.to ?? ""}`,
      status: "complete" as const,
      time: "",
      detail: t.reply_summary ?? "",
    })),
  };
}

function toSession(
  row: RawSessionRow,
  patientId: string,
  reps: Rep[] = [],
  insights?: AgentInsights,
): Session {
  const id = String(row.id);
  const base = insights ?? noInsights(id);
  const state = row.review_state;
  return {
    id,
    patientId,
    exercise: row.exercise,
    date: row.date,
    totalReps: row.total_reps,
    meanRom: round(row.mean_rom),
    meanQuality: pct(row.mean_quality),
    reps,
    // The list carries the review outcome and the AI risk flag, so lists and counts are
    // right without loading every session's full insights.
    insights: insights
      ? base
      : {
          ...base,
          review: { ...base.review, needsPhysioAttention: Boolean(row.needs_attention) },
          coaching: {
            ...base.coaching,
            status:
              state === "approved"
                ? "approved"
                : state === "rejected"
                  ? "rejected"
                  : "pending_review",
          },
        },
    ...(state ? { reviewState: state } : {}),
  };
}

// ---------------------------------------------------------------------------
// Passwords (rules for new patient accounts; the server checks again)
// ---------------------------------------------------------------------------
export function validatePassword(password: string): string | null {
  if (password.length < 12) return "Use at least 12 characters.";
  if (!/[a-zA-Z]/.test(password) || !/\d/.test(password))
    return "Include both letters and numbers.";
  return null;
}

export function passwordStrength(password: string): { score: number; label: string } {
  let score = 0;
  if (password.length >= 12) score += 1;
  if (password.length >= 16) score += 1;
  if (/\d/.test(password) && /[a-zA-Z]/.test(password)) score += 1;
  if (/[^a-zA-Z0-9]/.test(password)) score += 1;
  return {
    score,
    label: ["Not enough detail", "Fair", "Good", "Strong", "Very strong"][score] ?? "Fair",
  };
}

// ---------------------------------------------------------------------------
// Sign-in
// ---------------------------------------------------------------------------
// Patient list, kept 5 s so one page load does not fetch it many times.
// Cleared on every sign-in and sign-out (another user may use this browser).
let patientRowsCache: { at: number; rows: RawPatientRow[] } | null = null;

function currentRole(): Role | null {
  return readJson<AuthSession | null>(local(), AUTH_KEY, null)?.role ?? null;
}

function saveAuth(session: AuthSession, token: string): AuthSession {
  patientRowsCache = null;
  if (!browser) return session;
  if (session.role === "clinic") {
    window.localStorage.setItem(CLINIC_TOKEN_KEY, token);
    // the old dashboard's offline cache reads this
    window.localStorage.setItem(
      "physio_user",
      JSON.stringify({ id: session.userId, name: session.name }),
    );
  } else {
    window.sessionStorage.setItem(PATIENT_TOKEN_KEY, token);
  }
  writeJson(local(), AUTH_KEY, session);
  return session;
}

function clearAuth() {
  patientRowsCache = null;
  if (!browser) return;
  window.localStorage.removeItem(AUTH_KEY);
  window.localStorage.removeItem(CLINIC_TOKEN_KEY);
  window.localStorage.removeItem("physio_user");
  window.sessionStorage.removeItem(PATIENT_TOKEN_KEY);
  window.sessionStorage.removeItem(SETUP_KEY); // the next patient must agree for themselves
}

export async function signInPatient(identifier: string, password: string): Promise<AuthSession> {
  if (!identifier.trim() || !password) throw new Error("Enter your patient ID and password.");
  const data = await request<{ access_token: string; patient: RawPatientMe }>(
    "/patient/login-secure",
    {
      body: { patient_id: identifier.trim().toUpperCase(), password },
      role: "patient",
    },
  );
  return saveAuth(
    {
      role: "patient",
      userId: String(data.patient.id),
      name: data.patient.name,
      ...(data.patient.patient_id ? { code: data.patient.patient_id } : {}),
    },
    data.access_token,
  );
}

export async function signInPhysio(id: string, password: string): Promise<AuthSession> {
  if (!id.trim() || !password) throw new Error("Enter your ID and password.");
  const form = new URLSearchParams({ username: id.trim(), password });
  const data = await request<{ access_token: string; physio: { id: string; name: string } }>(
    "/auth/login",
    {
      body: form,
      role: "clinic",
    },
  );
  return saveAuth(
    { role: "clinic", userId: data.physio.id, name: data.physio.name },
    data.access_token,
  );
}

/** Open clinician sign-up. The server makes a new ID (DR + 6 digits) and signs the clinician in. */
export async function registerPhysio(
  name: string,
  password: string,
  specialty = "",
): Promise<{ id: string; name: string; specialty: string; auth: AuthSession }> {
  if (name.trim().length < 2) throw new Error("Enter your full name.");
  const problem = validatePassword(password);
  if (problem) throw new Error(problem);
  const body: Record<string, string> = { name: name.trim(), password };
  if (specialty.trim()) body["specialty"] = specialty.trim();
  const data = await request<{
    access_token: string;
    physio: { id: string; name: string; specialty: string };
  }>("/auth/register", { body, role: "clinic" });
  const auth = saveAuth(
    { role: "clinic", userId: data.physio.id, name: data.physio.name },
    data.access_token,
  );
  return { ...data.physio, auth };
}

/** The real system has no demo accounts. Remove the demo buttons from the sign-in pages. */
export async function demoSignIn(_role: "patient" | "clinic"): Promise<AuthSession> {
  throw new Error("Demo sign-in is not available. Sign in with your own ID and password.");
}

/** "120°", or "No target angle" when the prescription has none (stored as 0). */
export function formatTarget(targetRom: number | null | undefined): string {
  return targetRom && targetRom > 0 ? `${targetRom}°` : "No target angle";
}

export function validateEmail(email: string): string | null {
  return /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email.trim())
    ? null
    : "Enter a valid email address. It is used to reset your password.";
}

export async function registerPatient(
  name: string,
  password: string,
  language: Language,
  email: string,
): Promise<{ patient: Patient; auth: AuthSession }> {
  if (name.trim().length < 2) throw new Error("Enter your full name.");
  const emailProblem = validateEmail(email);
  if (emailProblem) throw new Error(emailProblem);
  const problem = validatePassword(password);
  if (problem) throw new Error(problem);
  const data = await request<{ access_token: string; patient: RawPatientMe }>(
    "/patient/register-secure",
    {
      body: { name: name.trim(), password, email: email.trim() },
      noAuth: true,
    },
  );
  const id = String(data.patient.id);
  writeSettings(id, { ...readSettings(id), language });
  const auth = saveAuth(
    {
      role: "patient",
      userId: id,
      name: data.patient.name,
      ...(data.patient.patient_id ? { code: data.patient.patient_id } : {}),
    },
    data.access_token,
  );
  return { patient: toPatient(data.patient), auth };
}

export async function getAuth(): Promise<AuthSession | null> {
  const session = readJson<AuthSession | null>(local(), AUTH_KEY, null);
  if (!session) return null;
  // A patient token lives only for this browser tab; without it the sign-in is gone.
  return tokenFor(session.role) ? session : null;
}

export async function signOut(): Promise<void> {
  clearAuth();
}

// ---------------------------------------------------------------------------
// People
// ---------------------------------------------------------------------------
async function patientRows(): Promise<RawPatientRow[]> {
  if (patientRowsCache && Date.now() - patientRowsCache.at < 5000) return patientRowsCache.rows;
  const rows = await request<RawPatientRow[]>("/api/patients", { role: "clinic" });
  patientRowsCache = { at: Date.now(), rows };
  return rows;
}

export async function getPatient(id: string): Promise<Patient> {
  if (currentRole() === "patient") {
    return toPatient(await request<RawPatientMe>("/patient/me", { role: "patient" }));
  }
  const auth = await getAuth();
  const row = (await patientRows()).find((p) => String(p.id) === id);
  if (!row) throw new Error("Patient not found.");
  return toPatient(row, auth?.userId ?? "");
}

export async function getPhysio(id = ""): Promise<Physio> {
  if (currentRole() !== "clinic") {
    return { id: id || "", name: "Your physiotherapist", specialty: "" };
  }
  const me = await request<{ id: string; name: string; specialty?: string }>("/auth/me", {
    role: "clinic",
  });
  return { id: me.id, name: me.name, specialty: me.specialty ?? "" };
}

export async function listPatients(): Promise<Patient[]> {
  const auth = await getAuth();
  return (await patientRows()).map((row) => toPatient(row, auth?.userId ?? ""));
}

/** Add a patient to this clinician's list with the one-time code the patient
 * made in their Settings. Clinicians cannot create patient accounts or passwords. */
export async function linkPatient(
  code: string,
): Promise<{ id: string; code: string; name: string }> {
  const clean = code.trim();
  if (clean.replace(/[^a-z0-9]/gi, "").length < 8) throw new Error("Enter the 8-character code.");
  const data = await request<{ id: number; patient_id: string; name: string }>(
    "/api/patients/link",
    { body: { code: clean }, role: "clinic" },
  );
  patientRowsCache = null;
  return { id: String(data.id), code: data.patient_id, name: data.name };
}

// ---------------------------------------------------------------------------
// The patient's own account: password reset, email, sharing
// ---------------------------------------------------------------------------

/** Sends a reset link to the account's email. The answer is the same whether
 * or not the account exists, so the message is always the same too. */
export async function requestPasswordReset(identifier: string): Promise<string> {
  if (!identifier.trim()) throw new Error("Enter your patient ID or email address.");
  const data = await request<{ detail: string }>("/auth/patient/forgot-password", {
    body: { identifier: identifier.trim() },
    noAuth: true,
  });
  return data.detail;
}

export async function resetPassword(token: string, newPassword: string): Promise<string> {
  const problem = validatePassword(newPassword);
  if (problem) throw new Error(problem);
  if (!token)
    throw new Error("This reset link is not complete. Open the link from the email again.");
  const data = await request<{ patient_id: string }>("/auth/patient/reset-password", {
    body: { token, new_password: newPassword },
    noAuth: true,
  });
  return data.patient_id;
}

export interface MyAccount {
  code: string;
  name: string;
  email: string;
}

export async function getMyAccount(): Promise<MyAccount> {
  const me = await request<RawPatientMe>("/patient/me", { role: "patient" });
  return { code: me.patient_id ?? "", name: me.name, email: me.email ?? "" };
}

export async function changeMyEmail(email: string, password: string): Promise<string> {
  const problem = validateEmail(email);
  if (problem) throw new Error(problem);
  if (!password) throw new Error("Enter your password to confirm.");
  const data = await request<{ email: string }>("/patient/me/email", {
    method: "PUT",
    body: { email: email.trim(), password },
    role: "patient",
  });
  return data.email;
}

export async function changeMyPassword(current: string, next: string): Promise<void> {
  const problem = validatePassword(next);
  if (problem) throw new Error(problem);
  const data = await request<{ access_token: string }>("/patient/me/password", {
    method: "PUT",
    body: { current_password: current, new_password: next },
    role: "patient",
  });
  // The old sign-in ended with the change; keep the patient signed in with the new one.
  if (browser) window.sessionStorage.setItem(PATIENT_TOKEN_KEY, data.access_token);
}

export async function createShareCode(): Promise<{ code: string; expiresAt: string }> {
  const data = await request<{ code: string; expires_at: string }>("/patient/me/share-code", {
    method: "POST",
    role: "patient",
  });
  return { code: data.code, expiresAt: data.expires_at };
}

export interface LinkedPhysio {
  id: string;
  name: string;
  specialty: string | null;
  linkedAt: string | null;
}

export async function listMyPhysios(): Promise<LinkedPhysio[]> {
  const rows = await request<
    { id: string; name: string; specialty: string | null; linked_at: string | null }[]
  >("/patient/me/physios", { role: "patient" });
  return rows.map((r) => ({
    id: r.id,
    name: r.name,
    specialty: r.specialty,
    linkedAt: r.linked_at,
  }));
}

export async function removeMyPhysio(physioId: string): Promise<void> {
  await request<unknown>(`/patient/me/physios/${encodeURIComponent(physioId)}`, {
    method: "DELETE",
    role: "patient",
  });
}

/** Take a patient off this clinician's list. Their account and records stay:
 * only the patient can delete those. */
export async function unlinkPatient(patientId: string): Promise<void> {
  await request<void>(`/api/patients/${encodeURIComponent(patientId)}/link`, {
    method: "DELETE",
    role: "clinic",
  });
  patientRowsCache = null;
}

// ---------------------------------------------------------------------------
// Prescriptions
// ---------------------------------------------------------------------------
export async function getPrescription(patientId: string): Promise<Prescription | null> {
  if (currentRole() === "patient") {
    const data = await request<{ prescription: RawPrescription | null }>(
      "/patient/me/prescription",
      {
        role: "patient",
      },
    );
    return data.prescription ? toPrescription(data.prescription, patientId) : null;
  }
  // The clinic list already carries each current prescription. (The full history
  // endpoint writes an audit entry, so it is used only on the patient's page.)
  const row = (await patientRows()).find((p) => String(p.id) === patientId);
  if (!row?.prescription) return null;
  return {
    id: `current-${patientId}`,
    patientId,
    exercise: row.prescription.exercise,
    targetReps: row.prescription.target_reps,
    targetRom: row.prescription.target_rom ?? 0,
    notes: "",
    createdAt: "",
  };
}

export async function getPrescriptionHistory(patientId: string): Promise<Prescription[]> {
  const data = await request<{ prescriptions: RawPrescription[] }>(
    `/api/patients/${encodeURIComponent(patientId)}/prescriptions`,
    { role: "clinic" },
  );
  return data.prescriptions.map((row) => toPrescription(row, patientId));
}

export async function savePrescription(
  input: Omit<Prescription, "id" | "createdAt">,
): Promise<Prescription> {
  if (input.targetReps < 1 || input.targetReps > 50)
    throw new Error("Target repetitions must be between 1 and 50.");
  if (input.targetRom < 10 || input.targetRom > 180)
    throw new Error("Target range must be between 10 and 180 degrees.");
  await request("/api/prescriptions", {
    body: {
      patient_id: Number(input.patientId),
      exercise: input.exercise,
      target_reps: input.targetReps,
      target_rom: input.targetRom,
    },
    role: "clinic",
  });
  patientRowsCache = null;
  const [latest] = await getPrescriptionHistory(input.patientId);
  // The server does not store prescription notes yet.
  return latest
    ? { ...latest, notes: input.notes }
    : { ...input, id: "", createdAt: new Date().toISOString() };
}

// ---------------------------------------------------------------------------
// Sessions
// ---------------------------------------------------------------------------
export async function getPatientSessions(patientId: string): Promise<Session[]> {
  if (currentRole() === "patient") {
    // Needs GET /patient/me/sessions on the server (see the guide); until then the
    // patient sees only the last session.
    try {
      const rows = await request<RawSessionRow[]>("/patient/me/sessions", { role: "patient" });
      return rows.map((row) => toSession(row, patientId));
    } catch (error) {
      if (!(error instanceof ApiError) || error.status !== 404) throw error;
      const last = await request<{
        total_reps: number;
        mean_rom: number | null;
        date: string | null;
      }>("/patient/me/last-session", { role: "patient" });
      if (!last.date) return [];
      const prescription = await getPrescription(patientId);
      return [
        toSession(
          {
            id: 0,
            exercise: prescription?.exercise ?? "elbow_flexion",
            total_reps: last.total_reps,
            mean_rom: last.mean_rom,
            mean_quality: null,
            date: last.date,
          },
          patientId,
        ),
      ];
    }
  }
  const rows = await request<RawSessionRow[]>(
    `/api/patients/${encodeURIComponent(patientId)}/sessions`,
    { role: "clinic" },
  );
  return rows.map((row) => toSession(row, patientId)).sort((a, b) => b.date.localeCompare(a.date));
}

export async function getAllSessions(): Promise<Session[]> {
  const patients = await patientRows();
  const lists = await Promise.all(patients.map((p) => getPatientSessions(String(p.id))));
  return lists.flat();
}

async function getInsights(sessionId: string): Promise<AgentInsights> {
  try {
    return toInsights(
      await request<RawInsights>(`/api/sessions/${encodeURIComponent(sessionId)}/insights`, {
        role: "clinic",
      }),
    );
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return noInsights(sessionId);
    throw error;
  }
}

export async function getSession(sessionId: string): Promise<Session> {
  const header = (await getAllSessions()).find((s) => s.id === sessionId);
  if (!header) throw new Error("Session not found.");
  const [reps, insights] = await Promise.all([
    request<RawRep[]>(`/api/sessions/${encodeURIComponent(sessionId)}/reps`, { role: "clinic" }),
    getInsights(sessionId),
  ]);
  return { ...header, reps: reps.map(toRep), insights };
}

export async function getPreviousSession(sessionId: string): Promise<Session | null> {
  const all = await getAllSessions();
  const current = all.find((s) => s.id === sessionId);
  if (!current) return null;
  const previous = all
    .filter(
      (s) =>
        s.patientId === current.patientId &&
        s.exercise === current.exercise &&
        s.date < current.date,
    )
    .sort((a, b) => b.date.localeCompare(a.date))[0];
  return previous ? getSession(previous.id) : null;
}

// ---------------------------------------------------------------------------
// Live exercise with the server AI (used by the patient exercise page)
//
//   startAiSession()   -> camera on, then for every frame: sendAiFrame(jpeg)
//   createDraftSession -> when the patient stops: results shown, nothing saved yet
//   saveDraftSession   -> server saves the session and sends it to the agents
//   discardDraftSession-> server throws the session away
// ---------------------------------------------------------------------------
export interface AiFrameResult {
  phase: "READY" | "CALIB" | "COUNT" | "COMPLETE" | "CALIBRATION_FAILED" | "TRACKING_LOST" | string;
  joint_angle: number | null;
  tracking: boolean;
  rep_count: number;
  target_reps: number;
  feedback: string;
  calibrated: boolean;
  landmarks: [number, number, number][];
  joint_ids?: number[];
  last_rep: RawRep | null;
  /** Goes up by one for each movement that was not counted (too fast, not far enough). */
  attempt_seq?: number;
  /** Why the latest not-counted movement was not counted. */
  attempt_msg?: string | null;
}

interface Draft {
  aiSessionId: string;
  session: Session;
}
const liveReps = new Map<number, RawRep>();
let liveAiSessionId: string | null = null;

export async function startAiSession(
  options: { side?: "left" | "right"; exercise?: Exercise; targetReps?: number } = {},
) {
  const body: Record<string, unknown> = { side: options.side ?? "right" };
  // Exercise/target only for self-selected practice; a prescribed session uses the prescription.
  if (options.exercise) {
    body["exercise"] = options.exercise;
    body["target_reps"] = options.targetReps ?? 5;
  }
  const data = await request<{ session_id: string }>("/patient/me/ai-sessions", {
    body,
    role: "patient",
    timeoutMs: 120000, // the first start loads the model
  });
  abortAiSession(); // a previous run that was never finished
  liveAiSessionId = data.session_id;
  liveReps.clear();
  return data;
}

/** Ends the running server session without saving (leaving the page, starting over). */
export function abortAiSession(): void {
  const id = liveAiSessionId;
  liveAiSessionId = null;
  liveReps.clear();
  const token = tokenFor("patient");
  if (!id || !token) return;
  // keepalive: still sent when the page is closing.
  void fetch(`${BASE}/patient/me/ai-sessions/${id}`, {
    method: "DELETE",
    headers: { Authorization: `Bearer ${token}` },
    keepalive: true,
  }).catch(() => {});
}

export async function sendAiFrame(jpeg: Blob): Promise<AiFrameResult> {
  if (!liveAiSessionId) throw new Error("No exercise session is running.");
  const result = await request<AiFrameResult>(`/patient/me/ai-sessions/${liveAiSessionId}/frame`, {
    body: jpeg,
    headers: { "Content-Type": "image/jpeg" },
    role: "patient",
    timeoutMs: 25000,
  });
  if (result.last_rep) liveReps.set(result.last_rep.rep_number, result.last_rep);
  return result;
}

export async function createDraftSession(
  patientId: string,
  exercise: Exercise,
  _completedReps?: number,
): Promise<Session> {
  if (!liveAiSessionId) throw new Error("No exercise session is running.");
  const reps = [...liveReps.values()].sort((a, b) => a.rep_number - b.rep_number).map(toRep);
  const session: Session = {
    id: `unsaved-${liveAiSessionId}`,
    patientId,
    exercise,
    date: new Date().toISOString(),
    totalReps: reps.length,
    meanRom: reps.length ? Math.round(reps.reduce((s, r) => s + r.rom, 0) / reps.length) : 0,
    meanQuality: reps.length
      ? Math.round(reps.reduce((s, r) => s + r.qualityScore, 0) / reps.length)
      : 0,
    reps,
    insights: noInsights(`unsaved-${liveAiSessionId}`),
  };
  writeJson(local(), DRAFT_KEY, { aiSessionId: liveAiSessionId, session } satisfies Draft);
  return session;
}

export async function getDraftSession(): Promise<Session | null> {
  return readJson<Draft | null>(local(), DRAFT_KEY, null)?.session ?? null;
}

export async function saveDraftSession(): Promise<Session> {
  const draft = readJson<Draft | null>(local(), DRAFT_KEY, null);
  if (!draft) throw new Error("This unsaved session has expired or was already discarded.");
  const result = await request<{
    saved: boolean;
    reason?: string;
    session_id?: number;
    summary?: {
      total_reps: number;
      mean_rom: number | null;
      mean_quality: number | null;
      reps: RawRep[];
    };
  }>(`/patient/me/ai-sessions/${draft.aiSessionId}/finish`, {
    method: "POST",
    role: "patient",
    timeoutMs: 30000,
  });
  if (!result.saved || result.session_id == null || !result.summary) {
    throw new Error(result.reason ?? "The session could not be saved.");
  }
  local()?.removeItem(DRAFT_KEY);
  liveAiSessionId = null;
  const id = String(result.session_id);
  return {
    ...draft.session,
    id,
    totalReps: result.summary.total_reps,
    meanRom: round(result.summary.mean_rom),
    meanQuality: pct(result.summary.mean_quality),
    reps: result.summary.reps.map(toRep),
    insights: noInsights(id),
  };
}

export async function discardDraftSession(): Promise<void> {
  const draft = readJson<Draft | null>(local(), DRAFT_KEY, null);
  local()?.removeItem(DRAFT_KEY);
  const id = draft?.aiSessionId ?? liveAiSessionId;
  liveAiSessionId = null;
  if (!id) return;
  try {
    await request(`/patient/me/ai-sessions/${id}`, { method: "DELETE", role: "patient" });
  } catch {
    /* already ended on the server */
  }
}

// ---------------------------------------------------------------------------
// Messages and coaching review
// ---------------------------------------------------------------------------
export async function getPatientMessages(patientId: string): Promise<PatientMessage[]> {
  if (currentRole() === "clinic") return clinicianViewOfMessages(patientId);
  const [coaching, history] = await Promise.all([
    request<{ message: string | null; session_id?: number }>("/patient/me/coaching", {
      role: "patient",
    }),
    // Every message the physiotherapist has written (escalation notes are never included)
    request<{ feedback: RawFeedback[] }>("/patient/me/feedback/history", { role: "patient" }),
  ]);
  const read = new Set(readJson<string[]>(local(), `${READ_KEY}.${patientId}`, []));
  const messages: PatientMessage[] = [];
  if (coaching.message) {
    const id = `coaching-${coaching.session_id ?? ""}`;
    messages.push({
      id,
      sessionId: String(coaching.session_id ?? ""),
      physioId: "",
      physioName: "Your physiotherapist",
      message: coaching.message,
      createdAt: "",
      read: read.has(id),
    });
  }
  for (const f of history.feedback ?? []) {
    if (f.internal) continue;
    const id = `feedback-${f.id}`;
    messages.push({
      id,
      sessionId: String(f.session_id),
      physioId: f.physio_id,
      physioName: "Your physiotherapist",
      message: f.message,
      createdAt: f.created_at ?? "",
      read: read.has(id),
      nextTargetReps: f.next_target_reps,
    });
  }
  return messages.sort(newestFirst);
}

/** What the patient has been sent, seen from the clinician's side: every written
 * feedback and every approved coaching message, newest first. The /patient/me/*
 * endpoints only accept the patient's own token, so the clinician reads the
 * per-session endpoints instead. A session that cannot be read is skipped. */
async function clinicianViewOfMessages(patientId: string): Promise<PatientMessage[]> {
  const sessions = (await getPatientSessions(patientId)).slice(0, 20);
  const perSession = await Promise.all(
    sessions.map(async (session) => {
      const [feedback, insights] = await Promise.all([
        request<RawFeedback[]>(`/api/sessions/${encodeURIComponent(session.id)}/feedback`, {
          role: "clinic",
        }).catch(() => [] as RawFeedback[]),
        getInsights(session.id).catch(() => null),
      ]);
      const out: PatientMessage[] = feedback.map((f) => ({
        id: `feedback-${f.id}`,
        sessionId: String(f.session_id),
        physioId: f.physio_id,
        physioName: f.physio_id,
        message: f.message,
        createdAt: f.created_at ?? session.date,
        read: true,
        internal: Boolean(f.internal),
        nextTargetReps: f.next_target_reps,
      }));
      if (insights?.insightId && insights.coaching.status === "approved") {
        out.push({
          id: `coaching-${session.id}`,
          sessionId: session.id,
          physioId: "",
          physioName: "Approved AI coaching",
          message: insights.coaching.patientMessage,
          createdAt: session.date,
          read: true,
        });
      }
      return out;
    }),
  );
  return perSession.flat().sort(newestFirst);
}

/** A clinician's own written feedback on a session, sent to the patient. A next target,
 * if given, also becomes the patient's new prescription on the server. */
export async function sendSessionFeedback(
  sessionId: string,
  message: string,
  nextTargetReps: number | null = null,
): Promise<void> {
  await request(`/api/sessions/${encodeURIComponent(sessionId)}/feedback`, {
    body: { message, next_target_reps: nextTargetReps },
    role: "clinic",
  });
}

export async function markMessageRead(patientId: string, messageId: string): Promise<void> {
  const key = `${READ_KEY}.${patientId}`;
  const read = new Set(readJson<string[]>(local(), key, []));
  read.add(messageId);
  writeJson(local(), key, [...read]);
}

export async function updateCoaching(
  sessionId: string,
  action: "approved" | "rejected" | "escalated",
  message: string,
  reason = "",
): Promise<Session> {
  const insights = await getInsights(sessionId);
  if (action === "escalated") {
    // An internal note: clinicians see it and the patient is flagged for attention,
    // but it is never sent to the patient.
    await request(`/api/sessions/${encodeURIComponent(sessionId)}/feedback`, {
      body: { message: `Escalated for follow-up${reason ? `: ${reason}` : ""}`, internal: true },
      role: "clinic",
    });
    return getSession(sessionId);
  }
  if (insights.insightId == null)
    throw new Error("The agents have not reported on this session yet.");
  await request(`/api/insights/${insights.insightId}/review`, {
    body:
      action === "approved"
        ? { status: "approve", edited_message: message }
        : { status: "reject", reason },
    role: "clinic",
  });
  return getSession(sessionId);
}

// ---------------------------------------------------------------------------
// Notes, audit, settings, data export
// ---------------------------------------------------------------------------
export async function getPatientNotes(patientId: string): Promise<string> {
  return (await getPatient(patientId)).notes;
}

/** The server has no notes endpoint yet: extra notes are kept on this device only. */
export async function addPatientNote(patientId: string, note: string): Promise<Patient> {
  if (!note.trim()) throw new Error("Write a note before saving.");
  const all = readJson<Record<string, string[]>>(local(), NOTES_KEY, {});
  all[patientId] = [
    ...(all[patientId] ?? []),
    `${new Date().toLocaleDateString("en-GB")}: ${note.trim()}`,
  ];
  writeJson(local(), NOTES_KEY, all);
  return getPatient(patientId);
}

export async function listAudit(): Promise<AuditLogEntry[]> {
  const auth = await getAuth();
  const rows = await request<
    {
      id: number;
      action: string;
      patient_id: number | null;
      detail: string | null;
      created_at: string;
    }[]
  >("/api/audit-log?limit=200", { role: "clinic" });
  return rows.map((row) => ({
    id: String(row.id),
    physioId: auth?.userId ?? "",
    action: row.detail ? `${row.action}: ${row.detail}` : row.action,
    patientId: row.patient_id == null ? "" : String(row.patient_id),
    createdAt: row.created_at,
  }));
}

/** The server writes its own audit entries for every clinician read and change. */
export async function logAudit(_patientId: string, _action: string): Promise<void> {}

function readSettings(patientId: string): PatientSettings {
  return {
    ...DEFAULT_SETTINGS,
    ...readJson<Record<string, PatientSettings>>(local(), SETTINGS_KEY, {})[patientId],
  };
}
function writeSettings(patientId: string, settings: PatientSettings) {
  const all = readJson<Record<string, PatientSettings>>(local(), SETTINGS_KEY, {});
  all[patientId] = settings;
  writeJson(local(), SETTINGS_KEY, all);
}

export async function getSettings(patientId: string): Promise<PatientSettings> {
  return readSettings(patientId);
}

export async function updateSettings(
  patientId: string,
  settings: PatientSettings,
): Promise<PatientSettings> {
  writeSettings(patientId, settings);
  return settings;
}

export async function exportPatientData(patientId: string): Promise<string> {
  const [me, prescription, sessions, messages] = await Promise.all([
    request<RawPatientMe>("/patient/me", { role: "patient" }),
    getPrescription(patientId),
    getPatientSessions(patientId),
    getPatientMessages(patientId),
  ]);
  return JSON.stringify(
    {
      exportedAt: new Date().toISOString(),
      patient: me,
      prescription,
      sessions,
      messages,
      settings: readSettings(patientId),
    },
    null,
    2,
  );
}

/** The patient deletes their own account and everything recorded about them. */
export async function deleteMyData(_patientId: string, password = ""): Promise<void> {
  if (!password) throw new Error("Enter your password to confirm.");
  await request<void>("/patient/me/delete", { body: { password }, role: "patient" });
  clearAuth();
}

// ---------------------------------------------------------------------------
// Live monitor (clinician). Polls the server; the WebSocket live view comes in step 3.
// ---------------------------------------------------------------------------
export async function getLiveMonitor(patientId: string): Promise<{
  phase: string;
  reps: number;
  targetReps: number;
  angle: number;
  targetRom: number;
  tracking: string;
  updatedAt: string;
}> {
  const [live, prescription] = await Promise.all([
    request<{
      active: boolean;
      age_seconds?: number | null;
      measurement: {
        phase?: string;
        rep_count?: number;
        target_reps?: number;
        joint_angle?: number | null;
        tracking?: boolean;
        feedback?: string;
      } | null;
    }>(`/api/patients/${encodeURIComponent(patientId)}/ai-live`, {
      role: "clinic",
      timeoutMs: 5000,
    }),
    getPrescription(patientId),
  ]);
  const m = live.measurement;
  const ageMs = (live.age_seconds ?? 0) * 1000;
  return {
    phase: live.active ? (m?.phase ?? "WAITING") : "NOT_EXERCISING",
    reps: m?.rep_count ?? 0,
    targetReps: m?.target_reps ?? prescription?.targetReps ?? 0,
    angle: Math.round(m?.joint_angle ?? 0),
    targetRom: prescription?.targetRom ?? 0,
    tracking: !live.active
      ? "The patient is not exercising right now"
      : m?.tracking
        ? `Person detected${m.feedback ? ` · ${m.feedback}` : ""}`
        : (m?.feedback ?? "Not tracking"),
    updatedAt: new Date(Date.now() - ageMs).toISOString(),
  };
}

/** One-use ticket for the clinician's live WebSocket (used by src/live/liveClient.js). */
export async function getLiveTicket(
  patientId: string,
): Promise<{ ticket: string; ws_path: string }> {
  return request("/api/ws-ticket", { body: { patient_id: Number(patientId) }, role: "clinic" });
}

/** Clears this device's copies (sign-in, unsaved session, settings, read flags). */
export function resetMockData(): void {
  clearAuth();
  local()?.removeItem(DRAFT_KEY);
}
