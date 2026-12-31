import {
  getAllSessions,
  getPrescription,
  listPatients,
  type Patient,
  type Prescription,
  type Session,
} from "@/api";
export interface PatientSummary {
  patient: Patient;
  sessions: Session[];
  prescription: Prescription | null;
  latest: Session | null;
  adherence: number;
  trend: "improving" | "stable" | "declining" | "insufficient_history";
  attention: string | null;
  urgency: number;
}
export async function loadPatientSummaries(): Promise<PatientSummary[]> {
  const [patients, sessions] = await Promise.all([listPatients(), getAllSessions()]);
  return Promise.all(
    patients.map(async (patient) => {
      const history = sessions
        .filter((s) => s.patientId === patient.id)
        .sort((a, b) => b.date.localeCompare(a.date));
      const latest = history[0] ?? null;
      const prescription = await getPrescription(patient.id);
      const daysAgo = latest
        ? Math.floor((Date.now() - new Date(latest.date).getTime()) / 86400000)
        : null;
      const trend =
        history.length < 3
          ? "insufficient_history"
          : (latest?.insights.progress.trend ?? "insufficient_history");
      const flagged = Boolean(latest?.insights.review.needsPhysioAttention);
      const attention = patient.escalated
        ? "Escalated for follow-up"
        : flagged
          ? "ROM down 3 sessions in a row"
          : daysAgo !== null && daysAgo >= 7
            ? "No session in 7 days"
            : null;
      return {
        patient,
        sessions: history,
        prescription,
        latest,
        trend,
        attention,
        urgency: patient.escalated ? 4 : flagged ? 3 : attention ? 2 : 0,
        adherence:
          prescription && history.length
            ? Math.min(
                100,
                Math.round(
                  (history.slice(0, 7).reduce((sum, s) => sum + s.totalReps, 0) /
                    (Math.min(7, history.length) * prescription.targetReps)) *
                    100,
                ),
              )
            : 0,
      };
    }),
  );
}
