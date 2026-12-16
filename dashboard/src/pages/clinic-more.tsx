import { useEffect, useState } from "react";
import { Activity, Download, Printer, Radio, Search } from "lucide-react";
import { toast } from "sonner";
import {
  formatTarget,
  EXERCISE_LABELS,
  getPatient,
  getPatientSessions,
  getPhysio,
  getPrescription,
  listAudit,
  listPatients,
  logAudit,
} from "@/api";
import { useMockData } from "@/hooks/use-mock-data";
import { AngleGauge } from "@/components/angle-gauge";
import {
  BRAND,
  DemoLabel,
  EmptyState,
  InlineNotice,
  LogoMark,
  MetricCard,
  PageHeader,
  QueryState,
  StatusBadge,
  formatDate,
  type StatusTone,
} from "@/components/shared";
import { useLiveChannel } from "@/live/useLiveChannel";
import { badgeFor, LEVEL_LABEL } from "@/live/quality.js";
import { Button, inputStyles } from "@/components/ui/button";
import { ProgressCharts, rangeSummary } from "@/components/progress-charts";
import { downloadText } from "@/pages/patient-more";
import { ARM_JOINTS, armLabel, isTrackedBone, trackedJoints, UPPER_BONES } from "@/lib/skeleton";
import { cn } from "@/lib/utils";

/* -------------------------------------------------------------------------
 * Live monitor: the clinician watches a patient's exercise over the live
 * channel (WebSocket). Measurements and a stick figure only, never video.
 * ---------------------------------------------------------------------- */

const phaseLabels: Record<string, string> = {
  READY: "Getting ready",
  CALIB: "Calibrating",
  COUNT: "Counting repetitions",
  COMPLETE: "Complete",
  TRACKING_LOST: "Tracking lost",
  CALIBRATION_FAILED: "Calibration failed",
};
const BADGE_TONE: Record<string, StatusTone> = {
  good: "good",
  warn: "warning",
  bad: "danger",
  wait: "info",
  idle: "neutral",
};
export function ClinicMonitorPage() {
  const patients = useMockData(listPatients);
  const [selected, setSelected] = useState<string | null>(null);
  const mine = (patients.data ?? []).filter((p) => p.assignedPhysioId);
  useEffect(() => {
    if (!selected && mine[0]) setSelected(mine[0].id);
  }, [mine, selected]);
  const prescription = useMockData(
    () => (selected ? getPrescription(selected) : Promise.resolve(null)),
    [selected],
  );
  const live = useLiveChannel(selected);
  const badge = badgeFor(live) as { text: string; tone: string };
  const targetRom = prescription.data?.targetRom ?? 0;
  const frame = live.latest;
  const angle = frame?.joint_angle == null ? null : Math.round(frame.joint_angle);

  return (
    <div className="page-enter">
      <PageHeader
        eyebrow="Remote session view"
        title="Live monitor"
        description="Joint angle, repetitions and a stick figure, sent live while the patient exercises. No video is streamed or stored. Only patients assigned to you can be watched."
        action={<StatusBadge tone={BADGE_TONE[badge.tone] ?? "neutral"} label={badge.text} />}
      />
      <QueryState query={patients}>
        {() =>
          mine.length ? (
            <div className="grid gap-6 lg:grid-cols-[18rem_minmax(0,1fr)]">
              <div>
                <label htmlFor="monitor-patient" className="mb-2 block text-sm font-semibold">
                  Patient
                </label>
                <select
                  id="monitor-patient"
                  className={inputStyles}
                  value={selected ?? ""}
                  onChange={(e) => setSelected(e.target.value)}
                >
                  {mine.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                      {p.code ? ` · ${p.code}` : ""}
                    </option>
                  ))}
                </select>
                <InlineNotice tone="neutral" className="mt-4">
                  Only the patient can stop their exercise. Review movement data without inferring
                  pain or a diagnosis.
                </InlineNotice>
                <dl className="mt-4 space-y-1 text-sm text-muted-foreground">
                  <div>
                    Link quality:{" "}
                    {LEVEL_LABEL[live.level as 0 | 1 | 2 | 3] ?? `Level ${live.level}`}
                  </div>
                  {live.frameAgeMs != null ? <div>Delay: about {live.frameAgeMs} ms</div> : null}
                  {live.status === "refused" && live.detail ? <div>{live.detail}</div> : null}
                </dl>
              </div>
              <div className="space-y-5">
                <div className="flex flex-wrap items-center gap-3">
                  <StatusBadge
                    tone={live.publisherOnline ? "good" : "neutral"}
                    label={
                      live.publisherOnline ? "Patient exercising now" : "Patient not exercising"
                    }
                    icon={
                      live.publisherOnline ? (
                        <Activity className="live-dot size-3.5" aria-hidden="true" />
                      ) : undefined
                    }
                  />
                </div>
                <div className="grid gap-4 sm:grid-cols-3">
                  <MetricCard
                    size="compact"
                    label="Session state"
                    value={frame ? (phaseLabels[frame.state] ?? frame.state) : "–"}
                  />
                  <MetricCard
                    size="compact"
                    label="Repetitions"
                    value={frame ? String(frame.rep_count) : "–"}
                    detail={
                      prescription.data ? `Target ${prescription.data.targetReps}` : undefined
                    }
                  />
                  <MetricCard
                    size="compact"
                    label="Current joint angle"
                    value={angle == null ? "–" : `${angle}°`}
                    detail={targetRom ? `Target ${targetRom}°` : undefined}
                  />
                </div>
                <div className="grid gap-5 md:grid-cols-2">
                  <section className="card-surface p-6" aria-labelledby="angle-title">
                    <h2 id="angle-title" className="text-lg font-semibold">
                      Joint angle
                    </h2>
                    <p className="text-sm text-muted-foreground">
                      Last {live.angles.length} readings
                    </p>
                    <div className="mt-4">
                      <AngleGauge angle={angle ?? 0} target={targetRom} />
                    </div>
                    <AngleTrace points={live.angles.map((p) => p.angle)} target={targetRom} />
                  </section>
                  <section className="card-surface p-6" aria-labelledby="tracking-title">
                    <h2
                      id="tracking-title"
                      className="flex items-center gap-2 text-lg font-semibold"
                    >
                      <Radio className="size-5 text-role" aria-hidden="true" />
                      Stick figure
                    </h2>
                    <PoseView pose={live.pose} jointIds={live.jointIds} />
                    <h3 className="mt-4 text-sm font-semibold">Recent events</h3>
                    <ul className="mt-2 space-y-1 text-sm text-muted-foreground">
                      {live.events.slice(0, 6).map((e, i) => (
                        <li key={`${e.name}-${i}`}>
                          {e.name.replaceAll("_", " ")}
                          {e.data?.faults?.length ? ` · ${e.data.faults.join(", ")}` : ""}
                        </li>
                      ))}
                      {!live.events.length ? <li>No events yet.</li> : null}
                    </ul>
                  </section>
                </div>
              </div>
            </div>
          ) : (
            <EmptyState
              title="No patients to monitor"
              message="Only patients assigned to you can be watched. Add a patient or a prescription first."
            />
          )
        }
      </QueryState>
    </div>
  );
}

/** Angle over the last readings, with the target as a dashed line. */
function AngleTrace({ points, target }: { points: number[]; target: number }) {
  if (points.length < 2) return null;
  const w = 320;
  const h = 80;
  const max = 180;
  const x = (i: number) => (i / (points.length - 1)) * w;
  const y = (v: number) => h - (Math.max(0, Math.min(max, v)) / max) * h;
  const d = points.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
  return (
    <svg
      viewBox={`0 0 ${w} ${h}`}
      className="mt-4 w-full"
      role="img"
      aria-label="Joint angle over time"
    >
      {target ? (
        <line
          x1={0}
          x2={w}
          y1={y(target)}
          y2={y(target)}
          stroke="currentColor"
          strokeDasharray="4 4"
          className="text-muted-foreground"
        />
      ) : null}
      <path d={d} fill="none" stroke="var(--color-role, #2563eb)" strokeWidth={2} />
    </svg>
  );
}

/** Stick figure from the live pose (landmarks normalised 0-1 in a 640x480 frame). */
function PoseView({ pose, jointIds }: { pose: [number, number, number][]; jointIds: number[] }) {
  if (!pose.length)
    return (
      <p className="mt-4 text-sm text-muted-foreground">
        No skeleton yet (weak links send numbers only).
      </p>
    );
  const at = new Map(pose.map(([i, x, y]) => [i, { x: x * 640, y: y * 480 }]));
  const { side, joints } = trackedJoints(jointIds);
  const arm = UPPER_BONES.filter((bone) => isTrackedBone(bone, joints));
  const rest = UPPER_BONES.filter((bone) => !isTrackedBone(bone, joints));
  const line = (bone: [number, number], tracked: boolean) => {
    const [a, b] = bone;
    const p = at.get(a);
    const q = at.get(b);
    return p && q ? (
      <line
        key={`${a}-${b}`}
        x1={p.x}
        y1={p.y}
        x2={q.x}
        y2={q.y}
        strokeLinecap="round"
        strokeWidth={tracked ? 12 : 6}
        stroke={tracked ? "var(--color-role, #1d4f99)" : "var(--muted-foreground, #596980)"}
        strokeOpacity={tracked ? 1 : 0.45}
      />
    ) : null;
  };
  // Label the measured arm beside its elbow, on the outer side of the body.
  // The view is not mirrored, so the patient's right arm is on the viewer's left.
  const anchor = side ? (at.get(ARM_JOINTS[side][1]) ?? at.get(ARM_JOINTS[side][0])) : undefined;
  const l = at.get(11);
  const r = at.get(12);
  const outward = anchor && l && r ? (anchor.x >= (l.x + r.x) / 2 ? 1 : -1) : 1;
  return (
    <>
      <svg
        viewBox="0 0 640 480"
        className="mt-4 w-full rounded-lg bg-surface-soft"
        role="img"
        aria-label={
          side
            ? `Patient stick figure, ${armLabel(side).toLowerCase()} highlighted`
            : "Patient stick figure"
        }
      >
        {rest.map((bone) => line(bone, false))}
        {arm.map((bone) => line(bone, true))}
        {[...at].map(([i, p]) =>
          joints.has(i) ? (
            <circle
              key={i}
              cx={p.x}
              cy={p.y}
              r={10}
              fill="var(--color-role, #1d4f99)"
              stroke="var(--card, #ffffff)"
              strokeWidth={3}
            />
          ) : (
            <circle
              key={i}
              cx={p.x}
              cy={p.y}
              r={5}
              fill="var(--muted-foreground, #596980)"
              fillOpacity={0.6}
            />
          ),
        )}
        {side && anchor ? (
          <text
            x={Math.min(Math.max(anchor.x + outward * 22, 8), 632)}
            y={Math.min(anchor.y + 34, 470)}
            textAnchor={outward > 0 ? "start" : "end"}
            fontSize={26}
            fontWeight={600}
            fill="var(--color-role, #1d4f99)"
            stroke="var(--surface-soft, #f7fafe)"
            strokeWidth={6}
            paintOrder="stroke"
          >
            {armLabel(side)}
          </text>
        ) : null}
      </svg>
      {side ? (
        <p className="mt-2 flex items-center gap-2 text-sm text-muted-foreground">
          <span aria-hidden="true" className="h-1.5 w-5 rounded-full bg-role" />
          Measured: patient&rsquo;s {armLabel(side).toLowerCase()}
        </p>
      ) : null}
    </>
  );
}

/* -------------------------------------------------------------------------
 * Audit log
 * ---------------------------------------------------------------------- */

export function ClinicAuditPage() {
  const query = useMockData(listAudit);
  const [filter, setFilter] = useState("");
  const [action, setAction] = useState("all");
  const matches = (e: { action: string; patientId: string; physioId: string }) =>
    `${e.action} ${e.patientId} ${e.physioId}`
      .toLowerCase()
      .includes(filter.toLowerCase().trim()) &&
    (action === "all" || e.action.toLowerCase().includes(action));
  const exportCsv = () => {
    const rows = (query.data ?? []).filter(matches);
    const quote = (s: string) => `"${s.replaceAll('"', '""')}"`;
    downloadText(
      "Physio,Action,Patient,Date\n" +
        rows
          .map((e) => [e.physioId, e.action, e.patientId, e.createdAt].map(quote).join(","))
          .join("\n"),
      "physioai-audit.csv",
      "text/csv",
    );
    toast.success("Audit export downloaded");
  };
  return (
    <div className="page-enter">
      <PageHeader
        eyebrow="Accountability"
        title="Audit log"
        description="Every view and change to a patient record, with who did it and when."
        action={
          <Button variant="outline" onClick={exportCsv}>
            <Download />
            Export CSV
          </Button>
        }
      />
      <div className="card-surface mb-5 flex flex-col gap-3 p-4 sm:flex-row sm:items-end">
        <div className="relative min-w-0 flex-1">
          <label
            htmlFor="audit-search"
            className="mb-1.5 block text-sm font-medium text-muted-foreground"
          >
            Search
          </label>
          <Search
            className="pointer-events-none absolute left-4 top-[2.55rem] size-5 text-muted-foreground"
            aria-hidden="true"
          />
          <input
            id="audit-search"
            type="search"
            className={cn(inputStyles, "pl-12")}
            placeholder="Patient ID, clinician or action"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          />
        </div>
        <div>
          <label
            htmlFor="audit-action"
            className="mb-1.5 block text-sm font-medium text-muted-foreground"
          >
            Action type
          </label>
          <select
            id="audit-action"
            className={cn(inputStyles, "sm:w-56")}
            value={action}
            onChange={(e) => setAction(e.target.value)}
          >
            <option value="all">All actions</option>
            <option value="viewed">Viewed records</option>
            <option value="approved">Approved coaching</option>
            <option value="rejected">Rejected coaching</option>
            <option value="prescri">Prescriptions</option>
            <option value="note">Clinical notes</option>
            <option value="export">Exports</option>
          </select>
        </div>
      </div>
      <QueryState query={query}>
        {(data) => {
          const rows = data.filter(matches);
          return rows.length ? (
            <section className="card-clinical overflow-hidden">
              <div className="relative overflow-x-auto">
                <table className="w-full min-w-[640px] text-left text-[0.95rem]">
                  <caption className="sr-only">Audit entries ({rows.length})</caption>
                  <thead className="border-b border-border bg-surface-soft text-sm text-heading">
                    <tr>
                      {["When", "Physiotherapist", "Action", "Patient"].map((h) => (
                        <th key={h} scope="col" className="px-5 py-3.5 font-semibold">
                          {h}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {rows.map((e) => (
                      <tr key={e.id} className="transition-colors hover:bg-role-soft/35">
                        <td className="tabular whitespace-nowrap px-5 py-3 text-sm text-muted-foreground">
                          {new Date(e.createdAt).toLocaleString("en-GB", {
                            day: "numeric",
                            month: "short",
                            year: "numeric",
                            hour: "2-digit",
                            minute: "2-digit",
                          })}
                        </td>
                        <td className="tabular px-5 py-3 font-medium">{e.physioId}</td>
                        <td className="px-5 py-3">{e.action}</td>
                        <td className="tabular px-5 py-3">{e.patientId || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="border-t border-border px-5 py-3 text-sm text-muted-foreground">
                Showing {rows.length} of {data.length} entries
              </p>
            </section>
          ) : (
            <EmptyState
              title="No matching audit entries"
              message="Try a different search or choose “All actions”."
            />
          );
        }}
      </QueryState>
    </div>
  );
}

/* -------------------------------------------------------------------------
 * Reports (A4 printable)
 * ---------------------------------------------------------------------- */

export function ClinicReportsPage() {
  const patients = useMockData(listPatients);
  const [selected, setSelected] = useState("");
  useEffect(() => {
    const first = patients.data?.[0];
    if (!selected && first) setSelected(first.id);
  }, [patients.data, selected]);
  const report = useMockData(async () => {
    if (!selected) throw new Error("Choose a patient to prepare a report.");
    const [patient, sessions, prescription, physio] = await Promise.all([
      getPatient(selected),
      getPatientSessions(selected),
      getPrescription(selected),
      getPhysio(),
    ]);
    return { patient, sessions, prescription, physio };
  }, [selected]);
  const print = async () => {
    await logAudit(selected, "Exported a printable progress report");
    window.print();
  };
  return (
    <div className="page-enter">
      <div className="no-print">
        <PageHeader
          eyebrow="Patient reports"
          title="Progress reports"
          description="Prepare a printable A4 report. To save a PDF, choose “Save as PDF” in your browser’s print window."
          action={
            <Button onClick={() => void print()} disabled={report.loading || Boolean(report.error)}>
              <Printer />
              Print or save as PDF
            </Button>
          }
        />
        <QueryState query={patients}>
          {(data) => (
            <div className="mb-6 max-w-md">
              <label htmlFor="report-patient" className="mb-2 block text-sm font-semibold">
                Patient
              </label>
              <select
                id="report-patient"
                className={inputStyles}
                value={selected}
                onChange={(e) => setSelected(e.target.value)}
              >
                {data.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                    {p.code ? ` · ${p.code}` : ""}
                  </option>
                ))}
              </select>
            </div>
          )}
        </QueryState>
      </div>
      {!selected ? (
        <EmptyState
          title="No patient selected"
          message="Add a patient to prepare a progress report."
        />
      ) : (
        <QueryState query={report}>
          {({ patient, sessions, prescription, physio }) => (
            <article
              className="card-surface mx-auto max-w-[210mm] p-6 sm:p-10 print:max-w-none print:border-0 print:p-0"
              aria-label={`Progress report for ${patient.name}`}
            >
              <header className="flex flex-col gap-4 border-b border-border pb-6 sm:flex-row sm:items-start sm:justify-between">
                <div className="flex items-center gap-3">
                  <LogoMark className="size-11" />
                  <div>
                    <p className="text-lg font-bold tracking-tight text-navy">
                      Physio<span className="text-role">AI</span>
                    </p>
                    <p className="text-sm text-muted-foreground">{BRAND.tagline}</p>
                  </div>
                </div>
                <div className="text-sm text-muted-foreground sm:text-right">
                  <p>
                    Prepared{" "}
                    {formatDate(new Date().toISOString(), {
                      day: "numeric",
                      month: "long",
                      year: "numeric",
                    })}
                  </p>
                  <p>By {physio.name}</p>
                </div>
              </header>
              <div className="py-6">
                <h1 className="text-2xl font-bold tracking-tight">Movement progress report</h1>
                <dl className="mt-4 grid gap-x-8 gap-y-2 text-[0.95rem] sm:grid-cols-2">
                  <div className="flex gap-2">
                    <dt className="text-muted-foreground">Patient:</dt>
                    <dd className="font-semibold">{patient.name}</dd>
                  </div>
                  <div className="flex gap-2">
                    <dt className="text-muted-foreground">Patient ID:</dt>
                    <dd className="tabular font-semibold">{patient.id}</dd>
                  </div>
                  <div className="flex gap-2">
                    <dt className="text-muted-foreground">Date of birth:</dt>
                    <dd>{patient.dob ? formatDate(patient.dob) : "Not supplied"}</dd>
                  </div>
                  <div className="flex gap-2">
                    <dt className="text-muted-foreground">Preferred language:</dt>
                    <dd>{patient.language}</dd>
                  </div>
                </dl>
              </div>
              <div className="mb-6 grid gap-3 sm:grid-cols-3 print:grid-cols-3">
                <MetricCard size="compact" label="Recorded sessions" value={sessions.length} />
                <MetricCard
                  size="compact"
                  label="Latest measured range"
                  value={sessions[0] ? `${sessions[0].meanRom}°` : "No data"}
                />
                <MetricCard
                  size="compact"
                  label="Current prescription"
                  value={prescription ? formatTarget(prescription.targetRom) : "None"}
                  detail={
                    prescription
                      ? `${EXERCISE_LABELS[prescription.exercise]} · ${prescription.targetReps} reps`
                      : undefined
                  }
                />
              </div>
              {sessions.length ? (
                <ProgressCharts sessions={sessions} targetRom={prescription?.targetRom ?? 120} />
              ) : (
                <EmptyState
                  title="No recorded sessions"
                  message="There is no movement data to chart for this patient yet."
                />
              )}
              <section className="print-card mt-6 space-y-5 border-t border-border pt-6">
                <div>
                  <h2 className="text-lg font-semibold">Recorded session metrics</h2>
                  <p className="mt-1 text-[0.95rem] leading-7">
                    {rangeSummary(sessions, prescription?.targetRom ?? 120, "clinic")}
                  </p>
                </div>
                <div>
                  <h2 className="text-lg font-semibold">Recorded trend</h2>
                  <p className="mt-1 text-[0.95rem] leading-7">
                    {sessions.length < 3
                      ? "Insufficient history to describe a movement trend."
                      : sessions[0]?.insights.progress.summary}
                  </p>
                </div>
                <div>
                  <h2 className="text-lg font-semibold">Clinician notes</h2>
                  <p className="mt-1 whitespace-pre-line text-[0.95rem] leading-7">
                    {patient.notes || "No notes recorded."}
                  </p>
                </div>
                <div>
                  <h2 className="text-lg font-semibold">Current prescription notes</h2>
                  <p className="mt-1 text-[0.95rem] leading-7">
                    {prescription?.notes ?? "No prescription has been created."}
                  </p>
                </div>
              </section>
              <footer className="mt-8 border-t border-border pt-4 text-sm leading-6 text-muted-foreground">
                PhysioAI · {BRAND.disclosure} Fictional demonstration data. Measured movement trends
                do not diagnose a condition or establish recovery. Patient guidance is reviewed by a
                physiotherapist.
              </footer>
            </article>
          )}
        </QueryState>
      )}
    </div>
  );
}
