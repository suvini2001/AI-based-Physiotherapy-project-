import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { Link, useNavigate } from "@tanstack/react-router";
import {
  ArrowRight,
  Bot,
  ClipboardList,
  FileText,
  KeyRound,
  Plus,
  Save,
  Trash2,
  UserRoundPen,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { toast } from "sonner";
import {
  addPatientNote,
  deletePatient,
  EXERCISE_LABELS,
  FAULT_LABELS,
  getPatient,
  getPatientMessages,
  getPatientSessions,
  getPrescriptionHistory,
  logAudit,
  resetPatientLogin,
  savePrescription,
  type Exercise,
  type Prescription,
} from "@/api";
import { useMockData } from "@/hooks/use-mock-data";
import { ProgressCharts } from "@/components/progress-charts";
import { PoseDiagram } from "@/components/pose-diagram";
import {
  Avatar,
  BackLink,
  DemoLabel,
  EmptyState,
  InlineNotice,
  MetricCard,
  QualityLabel,
  QueryState,
  StatusBadge,
  TrendBadge,
  formatDate,
} from "@/components/shared";
import { Button, buttonVariants, inputStyles, labelStyles } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { Modal } from "@/components/modal";
import { LoginDetails } from "@/components/login-details";

const tabs = [
  "Overview",
  "Prescription",
  "Sessions",
  "Movement progress",
  "Posture observations",
  "Clinical notes",
  "Messages",
] as const;
type Tab = (typeof tabs)[number];
const faultColors = ["#2563B8", "#A16207", "#17365D", "#7FB0E8", "#B91C1C"];
const tabId = (t: string) => t.toLowerCase().replace(/\s+/g, "-");

function SourceTag({ kind }: { kind: "clinician" | "automatic" }) {
  return kind === "clinician" ? (
    <span className="inline-flex items-center gap-1.5 text-sm font-medium text-role">
      <UserRoundPen className="size-4" aria-hidden="true" />
      Entered by physiotherapist
    </span>
  ) : (
    <span className="inline-flex items-center gap-1.5 text-sm font-medium text-muted-foreground">
      <Bot className="size-4" aria-hidden="true" />
      Automatically generated · simulated
    </span>
  );
}

export function ClinicPatientDetail({ patientId }: { patientId: string }) {
  const [tab, setTab] = useState<Tab>("Overview");
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [resetOpen, setResetOpen] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [login, setLogin] = useState<{ code: string; password: string } | null>(null);
  const resetLogin = async () => {
    setResetting(true);
    try {
      const result = await resetPatientLogin(patientId);
      setLogin({ code: result.code, password: result.temporaryPassword });
      query.retry();
    } catch (r) {
      toast.error(r instanceof Error ? r.message : "Could not reset the sign-in");
    } finally {
      setResetting(false);
    }
  };
  const navigate = useNavigate();
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const removePatient = async () => {
    setDeleting(true);
    try {
      await deletePatient(patientId);
      toast.success("Patient profile deleted");
      await navigate({ to: "/clinic/patients" });
    } catch (r) {
      toast.error(r instanceof Error ? r.message : "Could not delete the patient");
      setDeleting(false);
    }
  };
  const tabRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  const query = useMockData(async () => {
    const [patient, sessions, history, messages] = await Promise.all([
      getPatient(patientId),
      getPatientSessions(patientId),
      getPrescriptionHistory(patientId),
      getPatientMessages(patientId),
    ]);
    return { patient, sessions, history, messages };
  }, [patientId]);
  useEffect(() => {
    void logAudit(patientId, "Viewed patient overview");
  }, [patientId]);
  const addNote = async () => {
    setSaving(true);
    try {
      await addPatientNote(patientId, note);
      setNote("");
      query.retry();
      toast.success("Clinical note saved");
    } catch (r) {
      toast.error(r instanceof Error ? r.message : "Could not save note");
    } finally {
      setSaving(false);
    }
  };
  const onTabKey = (event: KeyboardEvent<HTMLButtonElement>, index: number) => {
    const next =
      event.key === "ArrowRight"
        ? index + 1
        : event.key === "ArrowLeft"
          ? index - 1
          : event.key === "Home"
            ? 0
            : event.key === "End"
              ? tabs.length - 1
              : null;
    if (next === null) return;
    event.preventDefault();
    const target = tabs[(next + tabs.length) % tabs.length]!;
    setTab(target);
    tabRefs.current[target]?.focus();
  };
  return (
    <div className="page-enter">
      <BackLink to="/clinic/patients">All patients</BackLink>
      <QueryState query={query}>
        {({ patient, sessions, history, messages }) => {
          const prescription = history[0];
          const latest = sessions[0];
          const pending = sessions.filter((s) => s.insights.coaching.status === "pending_review");
          const activeFaults = (
            Object.keys(FAULT_LABELS) as Array<keyof typeof FAULT_LABELS>
          ).filter((fault) => sessions.some((s) => s.reps.some((r) => r.faults.includes(fault))));
          const faultData = [...sessions]
            .sort((a, b) => a.date.localeCompare(b.date))
            .map((s) => ({
              date: formatDate(s.date, { day: "numeric", month: "short" }),
              ...Object.fromEntries(
                activeFaults.map((fault) => [
                  fault,
                  s.reps.reduce(
                    (count, rep) => count + rep.faults.filter((item) => item === fault).length,
                    0,
                  ),
                ]),
              ),
            }));
          const faultTotals = activeFaults.map((fault) => ({
            fault,
            total: sessions.reduce(
              (sum, s) =>
                sum + s.reps.reduce((c, r) => c + r.faults.filter((f) => f === fault).length, 0),
              0,
            ),
          }));
          const trend =
            sessions.length < 3
              ? "insufficient_history"
              : (latest?.insights.progress.trend ?? "insufficient_history");
          const adherence =
            prescription && sessions.length
              ? `${Math.min(100, Math.round((sessions.reduce((sum, s) => sum + s.totalReps, 0) / (sessions.length * prescription.targetReps)) * 100))}%`
              : "No data";
          return (
            <>
              <div className="card-clinical mb-6 flex flex-col gap-4 p-5 sm:flex-row sm:items-center sm:justify-between sm:p-6">
                <div className="flex items-center gap-4">
                  <Avatar name={patient.name} className="size-14 text-lg" />
                  <div>
                    <h1 className="text-[1.75rem] font-bold tracking-tight text-heading">
                      {patient.name}
                    </h1>
                    <p className="text-[0.95rem] text-muted-foreground">
                      <span className="tabular font-medium text-foreground">
                        {patient.code ?? "No sign-in yet"}
                      </span>{" "}
                      · {patient.language} ·{" "}
                      {patient.dob
                        ? `Born ${formatDate(patient.dob)}`
                        : "Date of birth not supplied"}
                    </p>
                  </div>
                </div>
                <div className="flex flex-wrap gap-2.5">
                  {pending[0] ? (
                    <Link
                      to="/clinic/sessions/$sessionId"
                      params={{ sessionId: pending[0].id }}
                      className={buttonVariants()}
                    >
                      Review pending session
                      <ArrowRight />
                    </Link>
                  ) : null}
                  <Link to="/clinic/reports" className={buttonVariants({ variant: "outline" })}>
                    <FileText />
                    Progress report
                  </Link>
                  <Button
                    variant="outline"
                    onClick={() => {
                      setLogin(null);
                      setResetOpen(true);
                    }}
                  >
                    <KeyRound />
                    {patient.code ? "Reset sign-in" : "Create sign-in"}
                  </Button>
                  {resetOpen ? (
                    <Modal
                      title={patient.code ? "Reset the patient’s sign-in" : "Create a sign-in"}
                      description={
                        patient.code
                          ? "This makes a new temporary password. The old password stops working."
                          : "This gives the patient a patient ID and a temporary password."
                      }
                      onClose={() => setResetOpen(false)}
                    >
                      {login ? (
                        <div className="space-y-4">
                          <LoginDetails code={login.code} password={login.password} />
                          <Button className="w-full" onClick={() => setResetOpen(false)}>
                            Done
                          </Button>
                        </div>
                      ) : (
                        <div className="flex flex-col gap-3">
                          <Button loading={resetting} onClick={() => void resetLogin()}>
                            {patient.code ? "Make a new temporary password" : "Create sign-in"}
                          </Button>
                          <Button variant="outline" onClick={() => setResetOpen(false)}>
                            Cancel
                          </Button>
                        </div>
                      )}
                    </Modal>
                  ) : null}
                  <Button variant="danger-outline" onClick={() => setDeleteOpen(true)}>
                    <Trash2 />
                    Delete patient
                  </Button>
                  {deleteOpen ? (
                    <Modal
                      title={`Delete ${patient.name}?`}
                      description="This permanently removes the profile, sign-in, prescriptions and all recorded sessions. It cannot be undone."
                      onClose={() => setDeleteOpen(false)}
                    >
                      <div className="flex flex-col gap-3">
                        <Button
                          variant="danger"
                          loading={deleting}
                          onClick={() => void removePatient()}
                        >
                          Delete permanently
                        </Button>
                        <Button variant="outline" onClick={() => setDeleteOpen(false)}>
                          Cancel
                        </Button>
                      </div>
                    </Modal>
                  ) : null}
                </div>
              </div>

              <div className="mb-6 grid grid-cols-1 gap-5 lg:grid-cols-[1.35fr_1fr] [&>*]:min-w-0">
                <section
                  className="card-clinical flex gap-5 p-5 sm:p-6"
                  aria-labelledby="current-rx"
                >
                  {prescription ? (
                    <PoseDiagram
                      exercise={prescription.exercise}
                      target={prescription.targetRom}
                      className="hidden w-32 shrink-0 sm:block"
                      labelled={false}
                    />
                  ) : null}
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h2 id="current-rx" className="text-sm font-semibold text-muted-foreground">
                        Current prescription
                      </h2>
                      <SourceTag kind="clinician" />
                    </div>
                    {prescription ? (
                      <>
                        <p className="mt-1 text-xl font-semibold">
                          {EXERCISE_LABELS[prescription.exercise]}
                        </p>
                        <p className="tabular mt-1 text-[0.95rem]">
                          {prescription.targetReps} repetitions · target {prescription.targetRom}°
                        </p>
                        <p className="mt-2 text-sm leading-6 text-muted-foreground">
                          “{prescription.notes}” · since {formatDate(prescription.createdAt)}
                        </p>
                        <Button
                          variant="link"
                          className="-ml-2 mt-1"
                          onClick={() => setTab("Prescription")}
                        >
                          Update prescription
                          <ArrowRight className="size-4" />
                        </Button>
                      </>
                    ) : (
                      <>
                        <p className="mt-1 text-lg font-semibold">No prescription yet</p>
                        <Button className="mt-3" onClick={() => setTab("Prescription")}>
                          <Plus />
                          Create first prescription
                        </Button>
                      </>
                    )}
                  </div>
                </section>
                <div className="grid grid-cols-3 gap-3 self-start">
                  <MetricCard size="compact" label="Sessions" value={sessions.length} />
                  <MetricCard
                    size="compact"
                    label="Latest range"
                    value={latest ? `${latest.meanRom}°` : "—"}
                  />
                  <MetricCard size="compact" label="Adherence" value={adherence} />
                </div>
              </div>

              <div
                role="tablist"
                aria-label="Patient record sections"
                className="scrollbar-subtle mb-6 flex gap-1 overflow-x-auto border-b border-border"
              >
                {tabs.map((t, index) => (
                  <button
                    key={t}
                    ref={(el) => {
                      tabRefs.current[t] = el;
                    }}
                    role="tab"
                    id={`tab-${tabId(t)}`}
                    aria-selected={tab === t}
                    aria-controls={`panel-${tabId(t)}`}
                    tabIndex={tab === t ? 0 : -1}
                    onClick={() => setTab(t)}
                    onKeyDown={(e) => onTabKey(e, index)}
                    className={cn(
                      "relative min-h-12 shrink-0 whitespace-nowrap px-4 text-[0.95rem] font-medium transition-colors",
                      tab === t
                        ? "text-role after:absolute after:inset-x-3 after:-bottom-px after:h-0.5 after:rounded-full after:bg-role"
                        : "text-muted-foreground hover:text-foreground",
                    )}
                  >
                    {t}
                    {t === "Sessions" && pending.length ? (
                      <span className="ml-2 rounded-full bg-warning-soft px-2 py-0.5 text-xs font-semibold text-warning">
                        {pending.length} pending
                      </span>
                    ) : null}
                  </button>
                ))}
              </div>
              <div
                role="tabpanel"
                id={`panel-${tabId(tab)}`}
                aria-labelledby={`tab-${tabId(tab)}`}
                tabIndex={0}
                className="focus-visible:outline-offset-4"
              >
                {tab === "Overview" ? (
                  latest ? (
                    <div className="grid grid-cols-1 gap-5 lg:grid-cols-2 [&>*]:min-w-0">
                      <section className="card-surface p-5 sm:p-6">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <h2 className="text-lg font-semibold">Progress observation</h2>
                          <SourceTag kind="automatic" />
                        </div>
                        <div className="mt-3 flex flex-wrap gap-2">
                          <TrendBadge trend={trend} />
                          <QualityLabel score={latest.meanQuality} />
                        </div>
                        <p className="mt-3 leading-7 text-muted-foreground">
                          {latest.insights.progress.summary}
                        </p>
                        {latest.insights.review.flags.length ? (
                          <ul className="mt-4 space-y-2">
                            {latest.insights.review.flags.map((f) => (
                              <li key={f}>
                                <InlineNotice tone="warning">{f}</InlineNotice>
                              </li>
                            ))}
                          </ul>
                        ) : null}
                      </section>
                      <section className="card-surface p-5 sm:p-6">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <h2 className="text-lg font-semibold">Clinical notes</h2>
                          <SourceTag kind="clinician" />
                        </div>
                        <p className="mt-3 line-clamp-6 whitespace-pre-line leading-7">
                          {patient.notes || "No notes yet."}
                        </p>
                        <Button
                          variant="link"
                          className="-ml-2 mt-1"
                          onClick={() => setTab("Clinical notes")}
                        >
                          All notes
                          <ArrowRight className="size-4" />
                        </Button>
                      </section>
                      <section className="card-surface overflow-hidden lg:col-span-2">
                        <div className="flex items-center justify-between border-b border-border px-5 py-4">
                          <h2 className="text-lg font-semibold">Recent sessions</h2>
                          <Button variant="link" onClick={() => setTab("Sessions")}>
                            All sessions
                            <ArrowRight className="size-4" />
                          </Button>
                        </div>
                        <SessionsTable sessions={sessions.slice(0, 4)} />
                      </section>
                    </div>
                  ) : (
                    <EmptyState
                      title="No sessions yet"
                      message="Add a prescription if needed. Sessions appear after the patient completes and saves an exercise."
                    />
                  )
                ) : null}

                {tab === "Prescription" ? (
                  <div className="grid grid-cols-1 gap-5 xl:grid-cols-[1.2fr_.8fr] [&>*]:min-w-0">
                    <section className="card-surface p-5 sm:p-6">
                      <h2 className="mb-4 text-lg font-semibold">
                        {prescription ? "Update prescription" : "Create first prescription"}
                      </h2>
                      <PrescriptionForm
                        patientId={patientId}
                        initial={prescription ?? null}
                        onSaved={query.retry}
                      />
                    </section>
                    <section className="card-surface p-5 sm:p-6">
                      <h2 className="flex items-center gap-2 text-lg font-semibold">
                        <ClipboardList className="size-5 text-role" aria-hidden="true" />
                        Prescription history
                      </h2>
                      {history.length ? (
                        <ol className="mt-4 space-y-4">
                          {history.map((p, i) => (
                            <li key={p.id} className="border-l-2 border-border pl-4">
                              <div className="flex flex-wrap items-center gap-2">
                                <p className="font-semibold">{EXERCISE_LABELS[p.exercise]}</p>
                                {i === 0 ? <StatusBadge tone="brand" label="Current" /> : null}
                              </div>
                              <p className="tabular mt-0.5 text-sm">
                                {p.targetReps} repetitions · {p.targetRom}° target
                              </p>
                              <p className="mt-1 text-sm text-muted-foreground">
                                {formatDate(p.createdAt)} · {p.notes}
                              </p>
                            </li>
                          ))}
                        </ol>
                      ) : (
                        <p className="mt-4 text-sm text-muted-foreground">
                          No previous prescriptions.
                        </p>
                      )}
                    </section>
                  </div>
                ) : null}

                {tab === "Sessions" ? (
                  sessions.length ? (
                    <section className="card-surface overflow-hidden">
                      <SessionsTable sessions={sessions} />
                    </section>
                  ) : (
                    <EmptyState
                      title="No recorded sessions"
                      message="Sessions appear when this patient completes and saves a prescribed exercise."
                    />
                  )
                ) : null}

                {tab === "Movement progress" ? (
                  sessions.length ? (
                    <ProgressCharts
                      sessions={sessions}
                      targetRom={prescription?.targetRom ?? 120}
                    />
                  ) : (
                    <EmptyState
                      title="No movement data yet"
                      message="Charts appear after the first saved session."
                    />
                  )
                ) : null}

                {tab === "Posture observations" ? (
                  activeFaults.length ? (
                    <section className="card-surface p-5 sm:p-6">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <h2 className="text-lg font-semibold">Posture observations over time</h2>
                        <SourceTag kind="automatic" />
                      </div>
                      <p className="mt-1 text-sm text-muted-foreground">
                        Count of each observation per recorded session (simulated detection).
                      </p>
                      <div className="mt-5 h-80" aria-hidden="true">
                        <ResponsiveContainer width="100%" height="100%">
                          <BarChart data={faultData} margin={{ top: 10, right: 10, left: -16 }}>
                            <CartesianGrid
                              stroke="var(--color-border)"
                              strokeDasharray="3 5"
                              vertical={false}
                            />
                            <XAxis
                              dataKey="date"
                              tick={{ fontSize: 12, fill: "var(--color-muted-foreground)" }}
                              tickLine={false}
                            />
                            <YAxis
                              allowDecimals={false}
                              tick={{ fontSize: 12, fill: "var(--color-muted-foreground)" }}
                              tickLine={false}
                              axisLine={false}
                            />
                            <Tooltip
                              contentStyle={{
                                background: "var(--color-card)",
                                border: "1px solid var(--color-border)",
                                borderRadius: 12,
                              }}
                            />
                            <Legend wrapperStyle={{ fontSize: 13 }} />
                            {activeFaults.map((fault, index) => (
                              <Bar
                                key={fault}
                                dataKey={fault}
                                name={FAULT_LABELS[fault]}
                                stackId="faults"
                                fill={faultColors[index % faultColors.length]}
                                radius={index === activeFaults.length - 1 ? [5, 5, 0, 0] : 0}
                              />
                            ))}
                          </BarChart>
                        </ResponsiveContainer>
                      </div>
                      <table className="mt-4 w-full max-w-md text-left text-sm">
                        <caption className="mb-2 text-left font-medium">
                          Totals across all sessions
                        </caption>
                        <tbody className="divide-y divide-border">
                          {faultTotals.map((f) => (
                            <tr key={f.fault}>
                              <th scope="row" className="py-2 font-normal">
                                {FAULT_LABELS[f.fault]}
                              </th>
                              <td className="tabular py-2 text-right font-semibold">{f.total}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </section>
                  ) : (
                    <EmptyState
                      title="No posture observations"
                      message="There are no posture observations in the recorded sessions."
                    />
                  )
                ) : null}

                {tab === "Clinical notes" ? (
                  <section className="card-surface p-5 sm:p-6">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h2 className="text-lg font-semibold">Clinical notes</h2>
                      <SourceTag kind="clinician" />
                    </div>
                    <p className="mt-4 whitespace-pre-line rounded-xl bg-surface-soft p-4 leading-7 ring-1 ring-border">
                      {patient.notes || "No notes yet."}
                    </p>
                    <label htmlFor="clinical-note" className={cn(labelStyles, "mt-6")}>
                      Add a note
                    </label>
                    <textarea
                      id="clinical-note"
                      className={cn(inputStyles, "min-h-32")}
                      value={note}
                      onChange={(e) => setNote(e.target.value)}
                      placeholder="Write a fictional clinical note…"
                    />
                    <Button className="mt-4" loading={saving} onClick={() => void addNote()}>
                      <Save />
                      Save note
                    </Button>
                  </section>
                ) : null}

                {tab === "Messages" ? (
                  messages.length ? (
                    <div className="space-y-4">
                      {messages.map((m) => (
                        <section key={m.id} className="card-surface p-5">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <p className="text-sm font-semibold">
                              {m.physioName} · {formatDate(m.createdAt)}
                            </p>
                            <StatusBadge tone="good" label="Approved · visible to patient" />
                          </div>
                          <p className="mt-3 leading-7">{m.message}</p>
                        </section>
                      ))}
                    </div>
                  ) : (
                    <EmptyState
                      title="No approved messages"
                      message="Approve coaching in a session review to make it visible to this patient."
                    />
                  )
                ) : null}
              </div>
            </>
          );
        }}
      </QueryState>
    </div>
  );
}

function SessionsTable({ sessions }: { sessions: Awaited<ReturnType<typeof getPatientSessions>> }) {
  return (
    <div className="relative overflow-x-auto">
      <table className="w-full min-w-[680px] text-left text-[0.95rem]">
        <thead className="border-b border-border bg-surface-soft text-sm text-muted-foreground">
          <tr>
            {["Date", "Exercise", "Reps", "Range", "Quality (simulated)", "Coaching", ""].map(
              (h) => (
                <th key={h} scope="col" className="px-5 py-3 font-medium">
                  {h || <span className="sr-only">Actions</span>}
                </th>
              ),
            )}
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {sessions.map((s) => (
            <tr key={s.id} className="hover:bg-surface-soft">
              <td className="tabular px-5 py-3">{formatDate(s.date)}</td>
              <td className="px-5 py-3">{EXERCISE_LABELS[s.exercise]}</td>
              <td className="tabular px-5 py-3">{s.totalReps}</td>
              <td className="tabular px-5 py-3">{s.meanRom}°</td>
              <td className="px-5 py-3">
                <QualityLabel score={s.meanQuality} />
              </td>
              <td className="px-5 py-3">
                <StatusBadge
                  tone={
                    s.insights.coaching.status === "approved"
                      ? "good"
                      : s.insights.coaching.status === "rejected"
                        ? "neutral"
                        : "warning"
                  }
                  label={
                    s.insights.coaching.status === "approved"
                      ? "Approved"
                      : s.insights.coaching.status === "rejected"
                        ? "Rejected"
                        : "Pending review"
                  }
                />
              </td>
              <td className="px-5 py-2 text-right">
                <Link
                  to="/clinic/sessions/$sessionId"
                  params={{ sessionId: s.id }}
                  className={buttonVariants({ variant: "link" })}
                >
                  Review
                  <ArrowRight className="size-4" />
                </Link>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function PrescriptionForm({
  patientId,
  initial,
  onSaved,
}: {
  patientId: string;
  initial: Prescription | null;
  onSaved: () => void;
}) {
  const [exercise, setExercise] = useState<Exercise>(initial?.exercise ?? "elbow_flexion");
  const [reps, setReps] = useState(initial?.targetReps ?? 10);
  const [rom, setRom] = useState(initial?.targetRom ?? 120);
  const [notes, setNotes] = useState(
    initial?.notes ?? "Move at a comfortable pace. Stop if you feel pain.",
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await savePrescription({ patientId, exercise, targetReps: reps, targetRom: rom, notes });
      toast.success("Prescription saved");
      onSaved();
    } catch (r) {
      setError(r instanceof Error ? r.message : "Could not save");
    } finally {
      setBusy(false);
    }
  };
  return (
    <form className="space-y-4" onSubmit={(e) => void submit(e)}>
      <div>
        <label htmlFor="rx-exercise" className={labelStyles}>
          Exercise
        </label>
        <select
          id="rx-exercise"
          className={inputStyles}
          value={exercise}
          onChange={(e) => setExercise(e.target.value as Exercise)}
        >
          <option value="elbow_flexion">Elbow flexion</option>
          <option value="shoulder_abduction">Shoulder abduction</option>
        </select>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <label htmlFor="rx-reps" className={labelStyles}>
            Target reps per set
          </label>
          <input
            id="rx-reps"
            type="number"
            min="1"
            max="50"
            className={inputStyles}
            value={reps}
            onChange={(e) => setReps(Number(e.target.value))}
          />
        </div>
        <div>
          <label htmlFor="rx-rom" className={labelStyles}>
            Target ROM (degrees)
          </label>
          <input
            id="rx-rom"
            type="number"
            min="10"
            max="180"
            className={inputStyles}
            value={rom}
            onChange={(e) => setRom(Number(e.target.value))}
          />
        </div>
      </div>
      <div>
        <label htmlFor="rx-notes" className={labelStyles}>
          Patient-facing notes
        </label>
        <textarea
          id="rx-notes"
          className={`${inputStyles} min-h-28`}
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
        />
      </div>
      <p className="text-sm text-muted-foreground">
        Allowed ranges: 1–50 repetitions, 10–180 degrees.
      </p>
      <InlineNotice tone="brand">
        Saving is your clinical decision. PhysioAI never changes a prescription automatically.
      </InlineNotice>
      {error ? (
        <p role="alert" className="rounded-lg bg-danger-soft p-3 text-sm font-medium text-danger">
          {error}
        </p>
      ) : null}
      <Button type="submit" loading={busy}>
        <Save />
        {initial ? "Save updated prescription" : "Create prescription"}
      </Button>
    </form>
  );
}
