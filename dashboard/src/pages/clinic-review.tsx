import { useEffect, useState } from "react";
import { Link } from "@tanstack/react-router";
import {
  AlertTriangle,
  Bot,
  Check,
  CheckCircle2,
  ChevronDown,
  Eye,
  EyeOff,
  Pencil,
  Send,
  ShieldCheck,
  UserRoundCheck,
  X,
} from "lucide-react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { toast } from "sonner";
import {
  EXERCISE_LABELS,
  FAULT_LABELS,
  getPatient,
  getPreviousSession,
  getSession,
  logAudit,
  sendSessionFeedback,
  updateCoaching,
  type Session,
} from "@/api";
import { useMockData } from "@/hooks/use-mock-data";
import {
  BackLink,
  DemoLabel,
  InlineNotice,
  MetricCard,
  QualityLabel,
  QueryState,
  StatusBadge,
  Toggle,
  TrendBadge,
  formatDate,
} from "@/components/shared";
import { cn } from "@/lib/utils";
import { Button, inputStyles, labelStyles } from "@/components/ui/button";
import { Modal } from "@/components/modal";

export function ClinicSessionReview({ sessionId }: { sessionId: string }) {
  const query = useMockData(async () => {
    const [session, previous] = await Promise.all([
      getSession(sessionId),
      getPreviousSession(sessionId),
    ]);
    const patient = await getPatient(session.patientId);
    return { session, previous, patient };
  }, [sessionId]);
  useEffect(() => {
    void logAudit("", `Viewed session ${sessionId}`);
  }, [sessionId]);
  return (
    <QueryState query={query}>
      {({ session, previous, patient }) => (
        <ReviewContent
          key={`${session.id}-${session.insights.coaching.status}`}
          session={session}
          previous={previous}
          patientName={patient.name}
          refresh={query.retry}
        />
      )}
    </QueryState>
  );
}
function ReviewContent({
  session,
  previous,
  patientName,
  refresh,
}: {
  session: Session;
  previous: Session | null;
  patientName: string;
  refresh: () => void;
}) {
  const [selected, setSelected] = useState(1);
  const [compare, setCompare] = useState(false);
  const [draft, setDraft] = useState(session.insights.coaching.patientMessage);
  const [editing, setEditing] = useState(false);
  const [rejectOpen, setRejectOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [nextReps, setNextReps] = useState("");
  const [noteError, setNoteError] = useState("");
  const [sending, setSending] = useState(false);
  const rep = session.reps.find((r) => r.repNumber === selected) ?? session.reps[0];
  const priorRep = previous?.reps.find((r) => r.repNumber === selected);
  const chart =
    rep?.angles.map((angle, index) => ({
      time: (index * (rep.durationSec / 24)).toFixed(1),
      angle,
      previous: priorRep?.angles[index],
    })) ?? [];
  const act = async (action: "approved" | "rejected" | "escalated") => {
    if (action === "rejected" && !reason.trim()) {
      setError("Give a reason before rejecting the draft.");
      return;
    }
    if (action === "approved" && !draft.trim()) {
      setError("Enter a patient message before approving.");
      return;
    }
    setBusy(true);
    try {
      await updateCoaching(session.id, action, draft, reason);
      toast.success(
        action === "approved"
          ? "Approved. The message is now visible to the patient."
          : action === "rejected"
            ? "Draft rejected. It stays hidden from the patient."
            : "Session escalated and flagged for attention.",
      );
      setRejectOpen(false);
      refresh();
    } catch (r) {
      toast.error(r instanceof Error ? r.message : "Could not update review");
    } finally {
      setBusy(false);
    }
  };
  const sendNote = async () => {
    const text = note.trim();
    const reps = nextReps.trim() === "" ? null : Number(nextReps);
    if (!text) {
      setNoteError("Write a message before sending.");
      return;
    }
    if (text.length > 1000) {
      setNoteError("Keep the message under 1000 characters.");
      return;
    }
    if (reps !== null && (!Number.isInteger(reps) || reps < 1 || reps > 50)) {
      setNoteError("Next target must be a whole number from 1 to 50, or left empty.");
      return;
    }
    setNoteError("");
    setSending(true);
    try {
      await sendSessionFeedback(session.id, text, reps);
      toast.success(
        reps
          ? `Sent. ${patientName}’s target is now ${reps} reps.`
          : `Sent to ${patientName}’s Messages.`,
      );
      setNote("");
      setNextReps("");
      refresh();
    } catch (r) {
      toast.error(r instanceof Error ? r.message : "Could not send the message");
    } finally {
      setSending(false);
    }
  };
  const insights = session.insights;
  const status = insights.coaching.status;
  const faultCounts = new Map<string, number>();
  session.reps
    .flatMap((r) => r.faults)
    .forEach((f) => faultCounts.set(f, (faultCounts.get(f) ?? 0) + 1));
  return (
    <div className="page-enter">
      <BackLink to="/clinic/patients/$patientId" params={{ patientId: session.patientId }}>
        Back to {patientName}
      </BackLink>
      <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <p className="text-sm font-semibold text-role">
            Session review · <span className="tabular">{session.id}</span>
          </p>
          <h1 className="mt-1 text-[1.75rem] font-bold tracking-tight">
            {patientName} · {EXERCISE_LABELS[session.exercise]}
          </h1>
          <p className="mt-1 text-muted-foreground">
            {new Date(session.date).toLocaleString("en-GB", {
              weekday: "long",
              day: "numeric",
              month: "long",
              year: "numeric",
              hour: "2-digit",
              minute: "2-digit",
            })}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <StatusBadge
            tone={status === "approved" ? "good" : status === "rejected" ? "neutral" : "warning"}
            label={
              status === "approved"
                ? "Guidance approved"
                : status === "rejected"
                  ? "Draft rejected"
                  : "Awaiting your decision"
            }
          />
          <DemoLabel label="Simulated AI output" />
        </div>
      </div>

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_26rem]">
        <div className="min-w-0 space-y-5">
          <ReviewSection n={1} title="Recorded session summary">
            <div className="grid gap-3 sm:grid-cols-3">
              <MetricCard size="compact" label="Completed repetitions" value={session.totalReps} />
              <MetricCard
                size="compact"
                label="Average range"
                value={`${session.meanRom}°`}
                detail={previous ? `Previous session: ${previous.meanRom}°` : "No previous session"}
              />
              <MetricCard
                size="compact"
                label="Movement quality"
                value={`${session.meanQuality}%`}
                detail="Simulated posture measurement"
              />
            </div>
          </ReviewSection>

          <ReviewSection n={2} title="Repetition-level measurements" flush>
            <div className="relative overflow-x-auto">
              <table className="w-full min-w-[640px] text-left text-sm">
                <caption className="sr-only">
                  Measurements for each repetition. Select a repetition to view its angle curve.
                </caption>
                <thead className="border-y border-border bg-surface-soft text-muted-foreground">
                  <tr>
                    {[
                      "Rep",
                      "Max",
                      "Min",
                      "Range",
                      "Duration",
                      "Quality",
                      "Posture observations",
                    ].map((h) => (
                      <th key={h} scope="col" className="px-4 py-2.5 font-medium">
                        {h}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {session.reps.map((r) => (
                    <tr
                      key={r.repNumber}
                      className={cn(
                        "transition-colors",
                        r.repNumber === selected ? "bg-role-soft" : "hover:bg-surface-soft",
                      )}
                    >
                      <td className="px-3 py-1.5">
                        <Button
                          size="sm"
                          variant={r.repNumber === selected ? "secondary" : "ghost"}
                          className="min-w-11"
                          aria-label={`Show angle curve for repetition ${r.repNumber}`}
                          aria-pressed={r.repNumber === selected}
                          onClick={() => setSelected(r.repNumber)}
                        >
                          {r.repNumber}
                        </Button>
                      </td>
                      <td className="tabular px-4 py-2">{r.maxAngle}°</td>
                      <td className="tabular px-4 py-2">{r.minAngle}°</td>
                      <td className="tabular px-4 py-2 font-medium">{r.rom}°</td>
                      <td className="tabular px-4 py-2">{r.durationSec}s</td>
                      <td className="px-4 py-2">
                        <span className="tabular flex items-center gap-1.5">
                          {r.qualityScore >= 82 ? (
                            <CheckCircle2 className="size-4 text-success" aria-hidden="true" />
                          ) : (
                            <AlertTriangle className="size-4 text-warning" aria-hidden="true" />
                          )}
                          {r.qualityScore}%
                          <span className="sr-only">
                            {r.qualityScore >= 82 ? " good" : " review"}
                          </span>
                        </span>
                      </td>
                      <td className="px-4 py-2 text-muted-foreground">
                        {r.faults.length ? r.faults.map((f) => FAULT_LABELS[f]).join(", ") : "None"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="p-5">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <h3 className="font-semibold">Angle over time · repetition {selected}</h3>
              </div>
              <Toggle
                label="Compare with previous session"
                description={
                  previous
                    ? `Previous session: ${formatDate(previous.date)}`
                    : "No previous session available"
                }
                checked={compare}
                onChange={(v) => setCompare(Boolean(previous) && v)}
              />
              <div
                className="h-60"
                role="img"
                aria-label={`Angle over time for repetition ${selected}: peak ${rep?.maxAngle ?? 0} degrees over ${rep?.durationSec ?? 0} seconds.`}
              >
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={chart} margin={{ top: 8, right: 12, left: -12 }}>
                    <CartesianGrid
                      stroke="var(--color-border)"
                      strokeDasharray="3 5"
                      vertical={false}
                    />
                    <XAxis
                      dataKey="time"
                      unit="s"
                      tick={{ fontSize: 12, fill: "var(--color-muted-foreground)" }}
                      tickLine={false}
                    />
                    <YAxis
                      unit="°"
                      domain={[0, 180]}
                      ticks={[0, 45, 90, 135, 180]}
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
                    <Line
                      dataKey="angle"
                      name="This session"
                      stroke="var(--color-role)"
                      strokeWidth={3}
                      dot={false}
                    />
                    {compare ? (
                      <Line
                        dataKey="previous"
                        name="Previous session"
                        stroke="var(--navy)"
                        strokeWidth={2}
                        strokeDasharray="6 5"
                        dot={false}
                      />
                    ) : null}
                  </LineChart>
                </ResponsiveContainer>
              </div>
              {compare ? (
                <p className="mt-2 text-sm text-muted-foreground">
                  Solid line: this session. Dashed line: previous session.
                </p>
              ) : null}
            </div>
          </ReviewSection>

          <div className="grid gap-5 lg:grid-cols-2">
            <ReviewSection n={3} title="Assessment and posture observations" source="automatic">
              <QualityLabel score={session.meanQuality} />
              <p className="mt-3 text-[0.95rem] leading-7 text-muted-foreground">
                {insights.assessment.summary}
              </p>
              {faultCounts.size ? (
                <ul className="mt-3 space-y-1.5 text-[0.95rem]">
                  {[...faultCounts.entries()].map(([f, c]) => (
                    <li
                      key={f}
                      className="flex justify-between gap-3 border-b border-border pb-1.5"
                    >
                      <span>{FAULT_LABELS[f as keyof typeof FAULT_LABELS]}</span>
                      <span className="tabular font-medium">
                        {c} {c === 1 ? "rep" : "reps"}
                      </span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="mt-3 text-sm text-muted-foreground">
                  No posture observations recorded.
                </p>
              )}
            </ReviewSection>
            <ReviewSection n={4} title="Progress observations" source="automatic">
              <TrendBadge trend={insights.progress.trend} />
              <p className="mt-3 text-[0.95rem] leading-7 text-muted-foreground">
                {insights.progress.summary}
              </p>
            </ReviewSection>
          </div>

          <ReviewSection n={5} title="Risk flags" source="automatic">
            {insights.review.flags.length ? (
              <ul className="space-y-2">
                {insights.review.flags.map((f) => (
                  <li
                    key={f}
                    className="flex items-start gap-2 rounded-lg border border-warning/30 bg-warning-soft p-3 text-[0.95rem]"
                  >
                    <AlertTriangle
                      className="mt-0.5 size-4 shrink-0 text-warning"
                      aria-hidden="true"
                    />
                    <span>
                      <span className="sr-only">Risk flag: </span>
                      {f}
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <StatusBadge tone="good" label="No risk flags recorded" />
            )}
          </ReviewSection>
        </div>

        <div className="space-y-5 xl:sticky xl:top-6 xl:self-start">
          <ReviewSection n={6} title="Drafted patient guidance" source="automatic">
            <div
              className={cn(
                "rounded-xl border-2 border-dashed p-4",
                status === "approved"
                  ? "border-success/40 bg-success-soft/40"
                  : "border-input/60 bg-surface-soft",
              )}
            >
              <p className="mb-2 flex items-center gap-1.5 text-sm font-medium text-muted-foreground">
                {status === "approved" ? (
                  <>
                    <Eye className="size-4" aria-hidden="true" />
                    Approved · visible to patient
                  </>
                ) : (
                  <>
                    <EyeOff className="size-4" aria-hidden="true" />
                    AI draft · hidden from patient
                  </>
                )}
              </p>
              {editing ? (
                <>
                  <label htmlFor="draft-message" className="sr-only">
                    Edit drafted patient message
                  </label>
                  <textarea
                    id="draft-message"
                    className={cn(inputStyles, "min-h-36")}
                    value={draft}
                    onChange={(e) => setDraft(e.target.value)}
                  />
                </>
              ) : (
                <p className="text-[1.0625rem] leading-7">{draft}</p>
              )}
            </div>
            <details className="group mt-4 rounded-xl border border-border">
              <summary className="flex min-h-12 cursor-pointer list-none items-center gap-2 px-4 text-sm font-semibold">
                <ShieldCheck className="size-4 text-role" aria-hidden="true" />
                How this draft was produced
                <ChevronDown
                  className="ml-auto size-4 transition-transform group-open:rotate-180"
                  aria-hidden="true"
                />
              </summary>
              <ol className="space-y-3 px-4 pb-4">
                {insights.agentTrace.map((step, i) => (
                  <li key={step.step} className="flex items-start gap-3">
                    <span className="grid size-6 shrink-0 place-items-center rounded-full bg-role-soft text-xs font-semibold text-role-soft-foreground">
                      {i + 1}
                    </span>
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm font-semibold">{step.step}</span>
                        <span className="tabular text-xs text-muted-foreground">{step.time}</span>
                        <StatusBadge
                          tone={
                            step.status === "complete"
                              ? "good"
                              : step.status === "blocked"
                                ? "neutral"
                                : "warning"
                          }
                          label={
                            step.status === "complete"
                              ? "Complete"
                              : step.status === "blocked"
                                ? "Insufficient data"
                                : "Needs review"
                          }
                        />
                      </div>
                      <p className="mt-0.5 text-xs leading-5 text-muted-foreground">
                        {step.detail}
                      </p>
                    </div>
                  </li>
                ))}
              </ol>
            </details>
          </ReviewSection>

          <ReviewSection n={7} title="Your decision" source="clinician">
            <ul className="mb-4 space-y-1.5 text-sm leading-6 text-muted-foreground">
              <li>
                <strong className="font-semibold text-foreground">Approve</strong> — the message
                above is sent to {patientName}’s Messages.
              </li>
              <li>
                <strong className="font-semibold text-foreground">Reject</strong> — the draft stays
                hidden; a reason is recorded in the audit log.
              </li>
              <li>
                <strong className="font-semibold text-foreground">Escalate</strong> — flags{" "}
                {patientName} for attention and leaves a note for clinicians only. The patient is
                not told.
              </li>
            </ul>
            {error ? (
              <p
                role="alert"
                className="mb-3 rounded-lg bg-danger-soft p-3 text-sm font-medium text-danger"
              >
                {error}
              </p>
            ) : null}
            <div className="grid gap-2">
              <Button size="lg" loading={busy} onClick={() => void act("approved")}>
                <Check />
                {editing ? "Approve edited message" : "Approve and send to patient"}
              </Button>
              <div className="grid grid-cols-2 gap-2">
                <Button
                  variant="outline"
                  onClick={() => setEditing((v) => !v)}
                  aria-pressed={editing}
                >
                  <Pencil />
                  {editing ? "Done editing" : "Edit message"}
                </Button>
                <Button
                  variant="outline"
                  onClick={() => {
                    setError("");
                    setRejectOpen(true);
                  }}
                >
                  <X />
                  Reject
                </Button>
              </div>
              <Button variant="ghost" loading={busy} onClick={() => void act("escalated")}>
                <AlertTriangle />
                Escalate for attention
              </Button>
            </div>
          </ReviewSection>

          <ReviewSection n={8} title="Write your own feedback" source="clinician">
            <p className="mb-4 text-sm leading-6 text-muted-foreground">
              Works with or without the AI draft. The message goes straight to {patientName}’s
              Messages.
            </p>
            <label htmlFor="own-feedback" className={labelStyles}>
              Message to {patientName}
            </label>
            <textarea
              id="own-feedback"
              className={cn(inputStyles, "min-h-28")}
              value={note}
              maxLength={1000}
              onChange={(e) => setNote(e.target.value)}
              aria-invalid={Boolean(noteError)}
              aria-describedby={noteError ? "own-feedback-error" : undefined}
            />
            <label htmlFor="next-reps" className={cn(labelStyles, "mt-4")}>
              Next time, reps (optional)
            </label>
            <input
              id="next-reps"
              type="number"
              inputMode="numeric"
              min={1}
              max={50}
              className={cn(inputStyles, "max-w-32")}
              value={nextReps}
              onChange={(e) => setNextReps(e.target.value)}
              aria-describedby="next-reps-help"
            />
            <p id="next-reps-help" className="mt-1.5 text-sm text-muted-foreground">
              If filled in, this becomes the new target in {patientName}’s prescription.
            </p>
            {noteError ? (
              <p
                id="own-feedback-error"
                role="alert"
                className="mt-3 rounded-lg bg-danger-soft p-3 text-sm font-medium text-danger"
              >
                {noteError}
              </p>
            ) : null}
            <Button className="mt-4" loading={sending} onClick={() => void sendNote()}>
              <Send />
              Send to patient
            </Button>
          </ReviewSection>
        </div>
      </div>

      {rejectOpen ? (
        <Modal
          tone="danger"
          title="Reject this coaching draft?"
          description="The message will stay hidden from the patient. Your reason is recorded in the audit log."
          onClose={() => setRejectOpen(false)}
        >
          <label htmlFor="reject-reason" className={labelStyles}>
            Reason for rejection
          </label>
          <textarea
            id="reject-reason"
            className={cn(inputStyles, "min-h-28")}
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            aria-invalid={Boolean(error)}
          />
          {error ? (
            <p role="alert" className="mt-3 text-sm font-medium text-danger">
              {error}
            </p>
          ) : null}
          <div className="mt-4 flex flex-col gap-2">
            <Button variant="danger" loading={busy} onClick={() => void act("rejected")}>
              Reject draft
            </Button>
            <Button variant="outline" onClick={() => setRejectOpen(false)}>
              Cancel
            </Button>
          </div>
        </Modal>
      ) : null}
    </div>
  );
}

function ReviewSection({
  n,
  title,
  source,
  flush = false,
  children,
}: {
  n: number;
  title: string;
  source?: "automatic" | "clinician";
  flush?: boolean;
  children: React.ReactNode;
}) {
  return (
    <section
      className={cn("card-clinical", flush ? "overflow-hidden" : "p-5 sm:p-6")}
      aria-labelledby={`review-section-${n}`}
    >
      <div
        className={cn(
          "flex flex-wrap items-center justify-between gap-2",
          flush ? "px-5 pb-4 pt-5 sm:px-6" : "mb-4",
        )}
      >
        <h2
          id={`review-section-${n}`}
          className="flex items-center gap-2.5 text-lg font-semibold text-heading"
        >
          <span
            className="grid size-7 place-items-center rounded-full bg-role-soft text-sm font-semibold text-role"
            aria-hidden="true"
          >
            {n}
          </span>
          {title}
        </h2>
        {source === "automatic" ? (
          <span className="inline-flex items-center gap-1.5 text-sm text-muted-foreground">
            <Bot className="size-4" aria-hidden="true" />
            AI-generated
          </span>
        ) : source === "clinician" ? (
          <span className="inline-flex items-center gap-1.5 text-sm font-medium text-role">
            <UserRoundCheck className="size-4" aria-hidden="true" />
            Clinician
          </span>
        ) : null}
      </div>
      {children}
    </section>
  );
}
