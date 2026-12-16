import type {
  AgentInsights,
  AuditLogEntry,
  Exercise,
  FaultCode,
  MockDatabase,
  Patient,
  Prescription,
  Rep,
  Session,
  SessionFeedback,
} from "./types";
import { DEFAULT_SETTINGS } from "./types";

const NOW = new Date("2026-12-09T10:30:00.000Z");
const isoDaysAgo = (days: number, hour = 8) => {
  const date = new Date(NOW);
  date.setUTCDate(date.getUTCDate() - days);
  date.setUTCHours(hour, 15, 0, 0);
  return date.toISOString();
};

const patients: Patient[] = [
  {
    id: "PT1042",
    name: "Nimali Fernando",
    dob: "1988-04-17",
    notes: "Prefers morning sessions. Uses the left arm for the prescribed programme.",
    assignedPhysioId: "DR001",
    language: "English",
  },
  {
    id: "PT1043",
    name: "Ruwan Perera",
    dob: "1976-11-02",
    notes: "Review movement quality before updating any targets.",
    assignedPhysioId: "DR001",
    language: "Sinhala",
  },
  {
    id: "PT1044",
    name: "Ayesha Cader",
    dob: "1994-06-23",
    notes: "Works remotely and usually exercises after lunch.",
    assignedPhysioId: "DR001",
    language: "English",
  },
  {
    id: "PT1045",
    name: "Sivam Rajadurai",
    dob: "1968-02-11",
    notes: "New to the service. More history is needed before describing a trend.",
    assignedPhysioId: "DR001",
    language: "Tamil",
  },
  {
    id: "PT1046",
    name: "Dilshan Jayawardena",
    dob: "1982-09-30",
    notes: "No recent sessions; a friendly check-in may be useful.",
    assignedPhysioId: "DR001",
    language: "Sinhala",
  },
  {
    id: "PT1047",
    name: "Fathima Riyas",
    dob: "1990-12-08",
    notes: "Consistent attendance with steady measured range.",
    assignedPhysioId: "DR001",
    language: "English",
  },
  {
    id: "PT1048",
    name: "Kavya Selvanathan",
    dob: "2001-03-19",
    notes: "Uses voice guidance and large text.",
    assignedPhysioId: "DR001",
    language: "Tamil",
  },
  {
    id: "PT1049",
    name: "Nimasha Bandara",
    dob: "1997-07-14",
    notes: "Registration complete. Waiting for an initial prescription.",
    assignedPhysioId: "DR001",
    language: "Sinhala",
  },
];

const prescriptionSpecs: Array<[string, Exercise, number, number]> = [
  ["PT1042", "elbow_flexion", 10, 120],
  ["PT1043", "shoulder_abduction", 8, 110],
  ["PT1044", "elbow_flexion", 10, 115],
  ["PT1045", "shoulder_abduction", 8, 90],
  ["PT1046", "elbow_flexion", 10, 110],
  ["PT1047", "shoulder_abduction", 8, 105],
  ["PT1048", "elbow_flexion", 10, 120],
];

const prescriptions: Prescription[] = prescriptionSpecs.map(
  ([patientId, exercise, targetReps, targetRom], index) => ({
    id: `RX${2001 + index}`,
    patientId,
    exercise,
    targetReps,
    targetRom,
    notes: "Complete at a comfortable pace. Stop if you feel pain.",
    createdAt: isoDaysAgo(28 - index, 4),
  }),
);

const trendConfigs = [
  {
    patientId: "PT1042",
    exercise: "elbow_flexion" as const,
    count: 8,
    rom: 91,
    step: 5.2,
    targetReps: 10,
    trend: "improving" as const,
  },
  {
    patientId: "PT1043",
    exercise: "shoulder_abduction" as const,
    count: 6,
    rom: 132,
    step: -7,
    targetReps: 8,
    trend: "declining" as const,
  },
  {
    patientId: "PT1044",
    exercise: "elbow_flexion" as const,
    count: 5,
    rom: 111,
    step: 0.8,
    targetReps: 10,
    trend: "stable" as const,
  },
  {
    patientId: "PT1045",
    exercise: "shoulder_abduction" as const,
    count: 1,
    rom: 78,
    step: 0,
    targetReps: 8,
    trend: "insufficient_history" as const,
  },
  {
    patientId: "PT1046",
    exercise: "elbow_flexion" as const,
    count: 3,
    rom: 103,
    step: 0.5,
    targetReps: 10,
    trend: "stable" as const,
  },
  {
    patientId: "PT1047",
    exercise: "shoulder_abduction" as const,
    count: 7,
    rom: 101,
    step: 1.1,
    targetReps: 8,
    trend: "stable" as const,
  },
  {
    patientId: "PT1048",
    exercise: "elbow_flexion" as const,
    count: 10,
    rom: 83,
    step: 4,
    targetReps: 10,
    trend: "improving" as const,
  },
];

function makeReps(config: (typeof trendConfigs)[number], sessionIndex: number): Rep[] {
  const completed = Math.max(5, config.targetReps - ((config.count - sessionIndex) % 3));
  const meanRom = Math.max(45, config.rom + config.step * sessionIndex);
  return Array.from({ length: completed }, (_, repIndex) => {
    const minAngle = 12 + ((repIndex * 3 + sessionIndex) % 11);
    const rom = Math.round(meanRom + ((repIndex % 3) - 1) * 4);
    const maxAngle = minAngle + rom;
    const qualityScore = Math.max(
      48,
      Math.min(
        98,
        Math.round(
          68 +
            sessionIndex *
              (config.trend === "improving" ? 2.2 : config.trend === "declining" ? -2 : 0.4) +
            (repIndex % 4) * 3,
        ),
      ),
    );
    const faults: FaultCode[] = [];
    if (qualityScore < 78 && repIndex % 2 === 0)
      faults.push(config.exercise === "elbow_flexion" ? "TRUNK_LEAN" : "SHOULDER_HIKE");
    if (repIndex % 5 === 3) faults.push("TOO_FAST");
    if (config.trend === "declining" && repIndex % 3 === 1) faults.push("ROM_INCOMPLETE_FLEX");
    const angles = Array.from({ length: 25 }, (_, point) =>
      Math.round(minAngle + (rom / 2) * (1 - Math.cos((point / 24) * Math.PI * 2))),
    );
    return {
      repNumber: repIndex + 1,
      maxAngle,
      minAngle,
      rom,
      durationSec: Number((3.4 + ((repIndex + sessionIndex) % 5) * 0.45).toFixed(1)),
      qualityScore,
      faults,
      angles,
    };
  });
}

function makeInsights(
  sessionId: string,
  reps: Rep[],
  config: (typeof trendConfigs)[number],
  sessionIndex: number,
): AgentInsights {
  const meanQuality = Math.round(
    reps.reduce((sum, rep) => sum + rep.qualityScore, 0) / reps.length,
  );
  const qualityBand = meanQuality >= 82 ? "good" : meanQuality >= 68 ? "fair" : "poor";
  const isLatest = sessionIndex === config.count - 1;
  const needsAttention = config.patientId === "PT1043" && sessionIndex >= config.count - 2;
  const status =
    isLatest && ["PT1042", "PT1043", "PT1045"].includes(config.patientId)
      ? "pending_review"
      : "approved";
  const trend = config.trend;
  const patientMessage =
    trend === "declining"
      ? "Move slowly and keep your shoulder relaxed. Your physiotherapist has reviewed this session and will guide your next steps."
      : trend === "insufficient_history"
        ? "Thank you for completing your first recorded session. More sessions are needed before your progress can be described."
        : "Keep your trunk upright and move at a steady, comfortable pace. Stop if you feel pain.";
  return {
    sessionId,
    assessment: {
      qualityBand,
      summary: `${meanQuality}% average movement quality across ${reps.length} recorded repetitions. This describes movement data only, not a diagnosis.`,
    },
    progress: {
      trend,
      summary:
        trend === "insufficient_history"
          ? "Insufficient history: at least three sessions are needed before a trend can be described."
          : trend === "declining"
            ? "Measured range has decreased across the last three sessions. Physiotherapist review is recommended."
            : trend === "improving"
              ? "Measured range is higher across recent sessions. This is a movement trend, not a recovery claim."
              : "Measured range is broadly steady across recent sessions.",
    },
    review: {
      needsPhysioAttention: needsAttention,
      flags: needsAttention ? ["ROM down 3 sessions in a row", "Repeated incomplete bending"] : [],
    },
    coaching: { patientMessage, cueIds: ["TRUNK_LEAN", "TOO_FAST"], status },
    agentTrace: [
      {
        step: "Assessment",
        status: "complete",
        time: "0.8 s",
        detail: "Summarised repetition quality and recorded range.",
      },
      {
        step: "Progress",
        status: trend === "insufficient_history" ? "blocked" : "complete",
        time: "0.5 s",
        detail:
          trend === "insufficient_history"
            ? "Stopped: not enough comparable sessions."
            : "Compared the latest three eligible sessions.",
      },
      {
        step: "Coaching",
        status: "complete",
        time: "0.7 s",
        detail: "Drafted one concise movement cue.",
      },
      {
        step: "Safety",
        status: needsAttention ? "review" : "complete",
        time: "0.4 s",
        detail: needsAttention
          ? "Added a review flag for the physiotherapist."
          : "No additional safety rule was triggered.",
      },
      {
        step: "Final safety gate",
        status: "review",
        time: "0.2 s",
        detail: "Held the draft for physiotherapist approval.",
      },
    ],
  };
}

const sessions: Session[] = trendConfigs.flatMap((config, patientIndex) =>
  Array.from({ length: config.count }, (_, sessionIndex) => {
    const id = `S${config.patientId.slice(2)}-${String(sessionIndex + 1).padStart(2, "0")}`;
    const reps = makeReps(config, sessionIndex);
    const daysAgo = (config.count - 1 - sessionIndex) * 2 + (config.patientId === "PT1046" ? 8 : 0);
    return {
      id,
      patientId: config.patientId,
      exercise: config.exercise,
      date: isoDaysAgo(daysAgo, 7 + (patientIndex % 4)),
      totalReps: reps.length,
      meanRom: Math.round(reps.reduce((sum, rep) => sum + rep.rom, 0) / reps.length),
      meanQuality: Math.round(reps.reduce((sum, rep) => sum + rep.qualityScore, 0) / reps.length),
      reps,
      insights: makeInsights(id, reps, config, sessionIndex),
    };
  }),
);

const feedback: SessionFeedback[] = sessions
  .filter((session) => session.insights.coaching.status === "approved")
  .map((session, index) => ({
    id: `MSG${3001 + index}`,
    sessionId: session.id,
    physioId: "DR001",
    message: session.insights.coaching.patientMessage,
    nextTargetReps:
      prescriptions.find((item) => item.patientId === session.patientId)?.targetReps ?? 10,
    createdAt: new Date(new Date(session.date).getTime() + 3600000).toISOString(),
    read: index % 4 !== 0,
  }));

const audit: AuditLogEntry[] = [
  {
    id: "AU9001",
    physioId: "DR001",
    action: "Approved coaching for session S1043-05",
    patientId: "PT1043",
    createdAt: isoDaysAgo(1, 9),
  },
  {
    id: "AU9002",
    physioId: "DR001",
    action: "Viewed patient overview",
    patientId: "PT1042",
    createdAt: isoDaysAgo(0, 8),
  },
  {
    id: "AU9003",
    physioId: "DR001",
    action: "Updated prescription notes",
    patientId: "PT1044",
    createdAt: isoDaysAgo(0, 7),
  },
  {
    id: "AU9004",
    physioId: "DR001",
    action: "Exported a progress report",
    patientId: "PT1047",
    createdAt: isoDaysAgo(2, 10),
  },
  {
    id: "AU9005",
    physioId: "DR001",
    action: "Marked a safety flag for review",
    patientId: "PT1043",
    createdAt: isoDaysAgo(2, 9),
  },
];

export function createSeedDatabase(): MockDatabase {
  return structuredClone({
    physios: [
      { id: "DR001", name: "Dr. Anushka Wijeratne", specialty: "Musculoskeletal rehabilitation" },
    ],
    patients,
    prescriptions,
    sessions,
    feedback,
    audit,
    settings: Object.fromEntries(
      patients.map((patient) => [
        patient.id,
        { ...DEFAULT_SETTINGS, language: patient.language, textLarge: patient.id === "PT1048" },
      ]),
    ),
  });
}
