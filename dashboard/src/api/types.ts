// Types the pages use. Started as a copy of src/mock/types.ts, extended for the real backend.
export type Role = "patient" | "clinic";
export type Exercise = "elbow_flexion" | "shoulder_abduction";
export type Language = "English" | "Sinhala" | "Tamil";
export type FaultCode =
  | "TRUNK_LEAN"
  | "SHOULDER_HIKE"
  | "SHOULDER_ELEVATION"
  | "TOO_FAST"
  | "ROM_INCOMPLETE_FLEX"
  | "ROM_INCOMPLETE_EXTEND"
  | "ROM_INCOMPLETE_RAISE"
  | "ROM_INCOMPLETE_LOWER"
  | "ASYMMETRY"
  | "OTHER";

export interface Patient {
  id: string;
  name: string;
  dob: string;
  notes: string;
  assignedPhysioId: string;
  language: Language;
  /** Sign-in ID such as PT123456 (Patient.id is the server's numeric id as text). */
  code?: string;
  /** A clinician escalated one of this patient's sessions in the last 30 days. */
  escalated?: boolean;
}

export interface Physio {
  id: string;
  name: string;
  specialty: string;
}

export interface Prescription {
  id: string;
  patientId: string;
  exercise: Exercise;
  targetReps: number;
  targetRom: number;
  notes: string;
  createdAt: string;
}

export interface Rep {
  repNumber: number;
  maxAngle: number;
  minAngle: number;
  rom: number;
  durationSec: number;
  qualityScore: number;
  faults: FaultCode[];
  angles: number[];
}

export interface AgentInsights {
  sessionId: string;
  /** Server id of the insights row; needed to approve or reject. Absent = no report yet. */
  insightId?: number;
  assessment: { qualityBand: "good" | "fair" | "poor"; summary: string };
  progress: {
    trend: "improving" | "stable" | "declining" | "insufficient_history";
    summary: string;
  };
  review: { needsPhysioAttention: boolean; flags: string[] };
  coaching: {
    patientMessage: string;
    cueIds: string[];
    status: "pending_review" | "approved" | "rejected";
  };
  agentTrace: {
    step: string;
    status: "complete" | "review" | "blocked";
    time: string;
    detail: string;
  }[];
}

export interface Session {
  id: string;
  patientId: string;
  exercise: Exercise;
  date: string;
  totalReps: number;
  meanRom: number;
  meanQuality: number;
  reps: Rep[];
  insights: AgentInsights;
  /** What the clinician has done with the session (from the server's session list). */
  reviewState?: "pending" | "approved" | "feedback_sent" | "rejected" | "escalated";
}

export interface SessionFeedback {
  id: string;
  sessionId: string;
  physioId: string;
  message: string;
  nextTargetReps: number;
  createdAt: string;
  read?: boolean;
}

export interface AuditLogEntry {
  id: string;
  physioId: string;
  action: string;
  patientId: string;
  createdAt: string;
}

export interface PatientSettings {
  language: Language;
  textLarge: boolean;
  highContrast: boolean;
  reduceMotion: boolean;
  voiceGuidance: boolean;
  darkMode: boolean;
  reminderTime: string;
}

export interface AuthSession {
  role: Role;
  userId: string;
  name: string;
  /** The patient's sign-in ID (PT…), shown instead of the database number. */
  code?: string;
}

export interface PatientMessage {
  id: string;
  sessionId: string;
  physioId: string;
  physioName: string;
  message: string;
  createdAt: string;
  read: boolean;
  /** A note for clinicians only (an escalation). The patient never receives these. */
  internal?: boolean;
  /** "Next time, N reps" sent with the message, if any. */
  nextTargetReps?: number | null;
}

export interface MockDatabase {
  physios: Physio[];
  patients: Patient[];
  prescriptions: Prescription[];
  sessions: Session[];
  feedback: SessionFeedback[];
  audit: AuditLogEntry[];
  settings: Record<string, PatientSettings>;
}

export const FAULT_LABELS: Record<FaultCode, string> = {
  TRUNK_LEAN: "Leaning your body",
  SHOULDER_HIKE: "Shoulder rising",
  SHOULDER_ELEVATION: "Shrugging",
  TOO_FAST: "Moving too fast",
  ROM_INCOMPLETE_FLEX: "Not bending fully",
  ROM_INCOMPLETE_EXTEND: "Not straightening fully",
  ROM_INCOMPLETE_RAISE: "Not raising fully",
  ROM_INCOMPLETE_LOWER: "Not lowering fully",
  ASYMMETRY: "Uneven movement",
  OTHER: "Other form issue",
};

export const EXERCISE_LABELS: Record<Exercise, string> = {
  elbow_flexion: "Elbow flexion",
  shoulder_abduction: "Shoulder abduction",
};

export const DEFAULT_SETTINGS: PatientSettings = {
  language: "English",
  textLarge: false,
  highContrast: false,
  reduceMotion: false,
  voiceGuidance: true,
  darkMode: false,
  reminderTime: "09:00",
};
