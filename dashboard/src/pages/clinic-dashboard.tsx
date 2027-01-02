import { isPendingReview } from "@/lib/review-state";
import { useRef, useState } from "react";
import { Link } from "@tanstack/react-router";
import {
  Activity,
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  BarChart3,
  CalendarDays,
  CheckCircle2,
  ChevronDown,
  ClipboardCheck,
  ListChecks,
  UserCheck,
  Users,
} from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { EXERCISE_LABELS, getPhysio, type Session } from "@/api";
import { loadPatientSummaries } from "@/lib/clinic-data";
import { useMockData } from "@/hooks/use-mock-data";
import { Meter, MiniBars, SegmentBar, dailyCounts, localDayKey } from "@/components/mini-charts";
import {
  Avatar,
  DemoLabel,
  EmptyState,
  MetricCard,
  PageHeader,
  QueryState,
  StatusBadge,
  formatDate,
} from "@/components/shared";
import { Button, buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";

const QUEUE_PREVIEW = 5;

function greeting() {
  const hour = new Date().getHours();
  return hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening";
}

function coachingBadge(status: Session["insights"]["coaching"]["status"]) {
  return status === "approved" ? (
    <StatusBadge tone="good" label="Approved" />
  ) : status === "rejected" ? (
    <StatusBadge tone="neutral" label="Rejected" />
  ) : (
    <StatusBadge tone="warning" label="Pending review" />
  );
}

export function ClinicDashboardPage() {
  const query = useMockData(async () => {
    const [summaries, physio] = await Promise.all([loadPatientSummaries(), getPhysio()]);
    return { summaries, physio };
  });
  const [showAllPending, setShowAllPending] = useState(false);
  const queueRef = useRef<HTMLElement>(null);
  const focusQueue = () => {
    queueRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    queueRef.current?.focus({ preventScroll: true });
  };

  return (
    <div className="page-enter">
      <QueryState query={query}>
        {({ summaries, physio }) => {
          const attention = summaries
            .filter((s) => s.attention)
            .sort((a, b) => b.urgency - a.urgency);
          const sessions = summaries.flatMap((s) => s.sessions);
          const pending = sessions
            .filter(isPendingReview)
            .sort((a, b) => b.date.localeCompare(a.date));
          const approved = sessions.filter((s) => s.insights.coaching.status === "approved").length;
          const rejected = sessions.filter((s) => s.insights.coaching.status === "rejected").length;
          const recent = [...sessions].sort((a, b) => b.date.localeCompare(a.date)).slice(0, 6);
          const active = summaries.filter((s) => s.prescription);
          const withSessions = active.filter((s) => s.sessions.length > 0);
          const meanAdherence = withSessions.length
            ? Math.round(
                withSessions.reduce((sum, s) => sum + s.adherence, 0) / withSessions.length,
              )
            : null;
          const todayKey = localDayKey(new Date());
          const todayCount = sessions.filter((s) => localDayKey(s.date) === todayKey).length;
          const last7 = dailyCounts(
            sessions.map((s) => s.date),
            7,
          );
          const last7Total = last7.reduce((sum, d) => sum + d.count, 0);
          const last14 = dailyCounts(
            sessions.map((s) => s.date),
            14,
          ).map((d) => ({
            day: d.date.toLocaleDateString("en-GB", { day: "numeric", month: "short" }),
            sessions: d.count,
          }));
          const last14Total = last14.reduce((sum, d) => sum + d.sessions, 0);
          const busiest = last14.reduce((best, d) => (d.sessions > best.sessions ? d : best), {
            day: "",
            sessions: 0,
          });
          const exerciseMix = (["elbow_flexion", "shoulder_abduction"] as const).map(
            (exercise) => ({
              exercise,
              count: active.filter((s) => s.prescription?.exercise === exercise).length,
            }),
          );
          const nameOf = (patientId: string) =>
            summaries.find((p) => p.patient.id === patientId)?.patient.name ?? patientId;
          const queue = showAllPending ? pending : pending.slice(0, QUEUE_PREVIEW);

          return (
            <>
              <PageHeader
                eyebrow={new Date().toLocaleDateString("en-GB", {
                  weekday: "long",
                  day: "numeric",
                  month: "long",
                  year: "numeric",
                })}
                title="Clinical overview"
                description={`${greeting()}, ${physio.name}. Here is what needs your attention today.`}
                action={
                  <>
                    <DemoLabel />
                    <Link
                      to="/clinic/patients"
                      className={buttonVariants({ variant: "outline", className: "group" })}
                    >
                      <Users />
                      All patients
                    </Link>
                  </>
                }
              />

              <div className="bento">
                {/* Row 1 — KPI cards */}
                <MetricCard
                  variant="visual"
                  className="self-stretch md:col-span-3 xl:col-span-3"
                  label="Total patients"
                  value={summaries.length}
                  icon={<Users />}
                  detail={`${active.length} with an active prescription`}
                  visual={
                    <SegmentBar
                      label="Patients by prescription status"
                      segments={[
                        { label: "Active", value: active.length, className: "bg-role" },
                        {
                          label: "Awaiting prescription",
                          value: summaries.length - active.length,
                          className: "bg-accent",
                        },
                      ]}
                    />
                  }
                />
                <MetricCard
                  variant="visual"
                  className="self-stretch md:col-span-3 xl:col-span-3"
                  label="Active patients"
                  value={active.length}
                  icon={<UserCheck />}
                  detail={
                    meanAdherence === null
                      ? "No recorded sessions yet, so adherence can’t be measured."
                      : `Mean repetition adherence across ${withSessions.length} ${withSessions.length === 1 ? "patient" : "patients"} with sessions`
                  }
                  visual={
                    meanAdherence === null ? null : (
                      <div>
                        <div className="mb-1.5 flex items-baseline justify-between text-xs font-semibold text-muted-foreground">
                          <span>Completed vs prescribed reps</span>
                          <span className="tabular text-sm text-heading">{meanAdherence}%</span>
                        </div>
                        <Meter value={meanAdherence} label="Mean repetition adherence" />
                      </div>
                    )
                  }
                />
                <MetricCard
                  variant="visual"
                  className="self-stretch md:col-span-3 xl:col-span-3"
                  label="Recorded sessions"
                  value={sessions.length}
                  icon={<Activity />}
                  detail={`${last7Total} in the last 7 days · ${todayCount} today`}
                  visual={
                    <MiniBars
                      data={last7}
                      label="Sessions recorded across all patients in the last 7 days"
                    />
                  }
                />

                {/* Action-oriented review card */}
                <section
                  aria-labelledby="kpi-pending"
                  className={cn(
                    "card-surface flex flex-col self-stretch p-5 sm:p-6 md:col-span-3 xl:col-span-3",
                    pending.length
                      ? "border-warning/35 bg-gradient-to-b from-warning-soft/70 to-card"
                      : "border-success/25 bg-gradient-to-b from-success-soft/60 to-card",
                  )}
                >
                  <div className="flex items-start gap-3.5">
                    <span
                      className={cn(
                        "icon-tile",
                        pending.length
                          ? "bg-warning-soft text-warning"
                          : "bg-success-soft text-success",
                      )}
                      aria-hidden="true"
                    >
                      {pending.length ? <ClipboardCheck /> : <CheckCircle2 />}
                    </span>
                    <div className="min-w-0 flex-1">
                      <h2
                        id="kpi-pending"
                        className="text-sm font-semibold leading-5 text-muted-foreground"
                      >
                        Pending coaching reviews
                      </h2>
                      <p className="tabular mt-1 text-[2rem] font-bold leading-none tracking-tight text-heading sm:text-[2.25rem]">
                        {pending.length}
                      </p>
                    </div>
                  </div>
                  <div className="mt-3">
                    <StatusBadge
                      tone={pending.length ? "warning" : "good"}
                      label={pending.length ? "Action needed" : "All reviewed"}
                    />
                  </div>
                  <p className="mt-3 text-sm leading-6 text-muted-foreground">
                    {pending.length
                      ? "AI-drafted guidance stays hidden from patients until you approve it."
                      : "Every drafted message has been reviewed."}
                  </p>
                  {pending.length ? (
                    <Button
                      variant="outline"
                      size="sm"
                      className="group mt-auto w-full border-warning/40 bg-card"
                      onClick={focusQueue}
                    >
                      Go to review queue
                      <ArrowRight className="arrow-nudge size-4" aria-hidden="true" />
                    </Button>
                  ) : null}
                </section>

                {/* Row 2 — Review queue (7) and patients needing attention (5) */}
                <section
                  ref={queueRef}
                  id="pending-reviews"
                  tabIndex={-1}
                  className="card-surface overflow-hidden scroll-mt-24 focus-visible:outline-offset-4 md:col-span-6 xl:col-span-7"
                  aria-labelledby="pending-title"
                >
                  <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border bg-surface-soft/70 px-5 py-4 sm:px-6">
                    <div className="flex min-w-0 items-center gap-3">
                      <span className="icon-tile" aria-hidden="true">
                        <ListChecks />
                      </span>
                      <div>
                        <h2 id="pending-title" className="text-lg font-semibold">
                          Coaching review queue
                        </h2>
                        <p className="text-sm text-muted-foreground">
                          Nothing reaches a patient until you approve it.
                        </p>
                      </div>
                    </div>
                    <StatusBadge
                      tone={pending.length ? "warning" : "good"}
                      label={pending.length ? `${pending.length} waiting` : "All reviewed"}
                    />
                  </div>
                  {pending.length ? (
                    <>
                      <ul className="divide-y divide-border">
                        {queue.map((s) => {
                          const flagged = s.insights.review.needsPhysioAttention;
                          return (
                            <li
                              key={s.id}
                              className="row-hover flex min-h-[5rem] items-center gap-4 px-5 py-3.5 sm:px-6"
                            >
                              <Avatar name={nameOf(s.patientId)} className="hidden sm:grid" />
                              <div className="min-w-0 flex-1">
                                <p className="font-semibold text-heading">{nameOf(s.patientId)}</p>
                                <p className="text-sm text-muted-foreground">
                                  {EXERCISE_LABELS[s.exercise]} ·{" "}
                                  {formatDate(s.date, { day: "numeric", month: "short" })} ·{" "}
                                  <span className="tabular">{s.id}</span>
                                </p>
                                <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                                  <StatusBadge tone="warning" label="Pending review" />
                                  {flagged ? <StatusBadge tone="danger" label="Risk flag" /> : null}
                                </div>
                              </div>
                              <Link
                                to="/clinic/sessions/$sessionId"
                                params={{ sessionId: s.id }}
                                className={buttonVariants({
                                  size: "sm",
                                  className: "group shrink-0",
                                })}
                                aria-label={`Review session for ${nameOf(s.patientId)}`}
                              >
                                Review
                                <ArrowRight className="arrow-nudge size-4" aria-hidden="true" />
                              </Link>
                            </li>
                          );
                        })}
                      </ul>
                      {pending.length > QUEUE_PREVIEW ? (
                        <div className="border-t border-border px-5 py-3 sm:px-6">
                          <Button
                            variant="ghost"
                            size="sm"
                            aria-expanded={showAllPending}
                            onClick={() => setShowAllPending((v) => !v)}
                          >
                            <ChevronDown
                              className={cn(
                                "size-4 transition-transform",
                                showAllPending && "rotate-180",
                              )}
                              aria-hidden="true"
                            />
                            {showAllPending
                              ? "Show fewer"
                              : `Show all ${pending.length} pending reviews`}
                          </Button>
                        </div>
                      ) : null}
                    </>
                  ) : (
                    <div className="p-5">
                      <EmptyState
                        icon={<CheckCircle2 />}
                        title="All caught up"
                        message="New AI-drafted coaching appears here after patients save sessions."
                      />
                    </div>
                  )}
                </section>

                <section
                  className="card-surface overflow-hidden md:col-span-6 xl:col-span-5"
                  aria-labelledby="attention-title"
                >
                  <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border bg-surface-soft/70 px-5 py-4 sm:px-6">
                    <div className="flex min-w-0 items-center gap-3">
                      <span className="icon-tile bg-warning-soft text-warning" aria-hidden="true">
                        <AlertTriangle />
                      </span>
                      <div>
                        <h2 id="attention-title" className="text-lg font-semibold">
                          Patients needing attention
                        </h2>
                        <p className="text-sm text-muted-foreground">Highest urgency first.</p>
                      </div>
                    </div>
                    {attention.length ? (
                      <StatusBadge
                        tone="neutral"
                        label={`${attention.length} ${attention.length === 1 ? "patient" : "patients"}`}
                      />
                    ) : null}
                  </div>
                  {attention.length ? (
                    <ul className="divide-y divide-border">
                      {attention.map((s) => {
                        const high = s.urgency >= 3;
                        return (
                          <li key={s.patient.id}>
                            <Link
                              to="/clinic/patients/$patientId"
                              params={{ patientId: s.patient.id }}
                              className="group row-hover relative flex items-start gap-3.5 px-5 py-4 sm:px-6"
                              aria-label={`View ${s.patient.name}: ${high ? "high urgency" : "check in"}, ${s.attention}`}
                            >
                              <span
                                className={cn(
                                  "absolute inset-y-3 left-0 w-1 rounded-r-full",
                                  high ? "bg-danger" : "bg-warning",
                                )}
                                aria-hidden="true"
                              />
                              <span
                                className={cn(
                                  "mt-0.5 grid size-9 shrink-0 place-items-center rounded-full",
                                  high
                                    ? "bg-danger-soft text-danger"
                                    : "bg-warning-soft text-warning",
                                )}
                                aria-hidden="true"
                              >
                                {high ? (
                                  <AlertCircle className="size-[1.15rem]" />
                                ) : (
                                  <AlertTriangle className="size-[1.15rem]" />
                                )}
                              </span>
                              <div className="min-w-0 flex-1">
                                <div className="flex flex-wrap items-center gap-2">
                                  <p className="font-semibold text-heading">{s.patient.name}</p>
                                  <StatusBadge
                                    tone={high ? "danger" : "warning"}
                                    label={high ? "High urgency" : "Check in"}
                                  />
                                </div>
                                {/* Full reason, never truncated */}
                                <p className="mt-1 text-sm leading-6 text-foreground">
                                  {s.attention}
                                </p>
                                <p className="mt-0.5 text-xs text-muted-foreground">
                                  {s.prescription
                                    ? EXERCISE_LABELS[s.prescription.exercise]
                                    : "No prescription"}
                                  {s.latest
                                    ? ` · last session ${formatDate(s.latest.date, { day: "numeric", month: "short" })}`
                                    : ""}
                                </p>
                              </div>
                              <span
                                className="mt-1 hidden items-center gap-1 text-sm font-semibold text-role sm:flex"
                                aria-hidden="true"
                              >
                                View
                                <ArrowRight className="arrow-nudge size-4" />
                              </span>
                            </Link>
                          </li>
                        );
                      })}
                    </ul>
                  ) : (
                    <div className="p-5">
                      <EmptyState
                        icon={<CheckCircle2 />}
                        title="No attention flags"
                        message="No patients currently have review flags or missed sessions."
                      />
                    </div>
                  )}
                </section>

                {/* Row 3 — derived activity information from existing session data */}
                <section
                  className="card-surface p-5 sm:p-6 md:col-span-6 xl:col-span-7"
                  aria-labelledby="activity-title"
                >
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="flex items-center gap-3">
                      <span className="icon-tile" aria-hidden="true">
                        <BarChart3 />
                      </span>
                      <div>
                        <h2 id="activity-title" className="text-lg font-semibold">
                          Session activity
                        </h2>
                        <p className="text-sm text-muted-foreground">
                          Sessions recorded per day, all patients, last 14 days.
                        </p>
                      </div>
                    </div>
                    <p className="tabular text-sm text-muted-foreground">
                      <span className="text-xl font-bold text-heading">{last14Total}</span> sessions
                    </p>
                  </div>
                  <div className="mt-4 h-48" aria-hidden="true">
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={last14} margin={{ top: 6, right: 4, left: -24, bottom: 0 }}>
                        <CartesianGrid stroke="var(--color-border)" vertical={false} />
                        <XAxis
                          dataKey="day"
                          tick={{ fill: "var(--color-muted-foreground)", fontSize: 11 }}
                          tickLine={false}
                          axisLine={{ stroke: "var(--color-border)" }}
                          interval="preserveStartEnd"
                          minTickGap={18}
                        />
                        <YAxis
                          allowDecimals={false}
                          tick={{ fill: "var(--color-muted-foreground)", fontSize: 11 }}
                          tickLine={false}
                          axisLine={false}
                        />
                        <Tooltip
                          cursor={{ fill: "var(--color-role-soft)" }}
                          contentStyle={{
                            background: "var(--color-card)",
                            border: "1px solid var(--color-border)",
                            borderRadius: 12,
                            fontSize: 13,
                            boxShadow: "var(--shadow-raised)",
                          }}
                          formatter={(value) => [value, "Sessions"]}
                        />
                        <Bar
                          dataKey="sessions"
                          fill="var(--color-role)"
                          radius={[6, 6, 0, 0]}
                          maxBarSize={26}
                          isAnimationActive={false}
                        />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                  <p className="mt-3 text-sm leading-6 text-muted-foreground">
                    <span className="font-semibold text-heading">Summary: </span>
                    {last14Total
                      ? `${last14Total} sessions in the last 14 days; most on ${busiest.day} (${busiest.sessions}). ${todayCount} recorded today.`
                      : "No sessions recorded in the last 14 days."}
                  </p>
                </section>

                <section
                  className="card-surface flex flex-col gap-6 p-5 sm:p-6 md:col-span-6 xl:col-span-5"
                  aria-labelledby="coaching-status-title"
                >
                  <div>
                    <h2 id="coaching-status-title" className="text-lg font-semibold">
                      Coaching decisions
                    </h2>
                    <p className="text-sm text-muted-foreground">
                      Status of AI-drafted guidance across all recorded sessions.
                    </p>
                    <SegmentBar
                      className="mt-4"
                      label="Coaching decisions"
                      segments={[
                        { label: "Approved", value: approved, className: "bg-success" },
                        { label: "Pending", value: pending.length, className: "bg-warning" },
                        { label: "Rejected", value: rejected, className: "bg-input" },
                      ]}
                    />
                  </div>
                  <div className="border-t border-border pt-5">
                    <h3 className="text-sm font-semibold text-heading">
                      Active prescriptions by exercise
                    </h3>
                    <ul className="mt-3 space-y-3">
                      {exerciseMix.map((item) => (
                        <li key={item.exercise}>
                          <div className="mb-1.5 flex items-baseline justify-between text-sm">
                            <span>{EXERCISE_LABELS[item.exercise]}</span>
                            <span className="tabular font-semibold text-heading">
                              {item.count} {item.count === 1 ? "patient" : "patients"}
                            </span>
                          </div>
                          <Meter
                            value={active.length ? (item.count / active.length) * 100 : 0}
                            label={`${EXERCISE_LABELS[item.exercise]}: ${item.count} of ${active.length} active patients`}
                          />
                        </li>
                      ))}
                    </ul>
                  </div>
                </section>

                {/* Row 4 — Recent sessions */}
                <section
                  className="card-surface overflow-hidden md:col-span-6 xl:col-span-12"
                  aria-labelledby="recent-title"
                >
                  <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border px-5 py-4 sm:px-6">
                    <div className="flex items-center gap-3">
                      <span className="icon-tile" aria-hidden="true">
                        <CalendarDays />
                      </span>
                      <h2 id="recent-title" className="text-lg font-semibold">
                        Recent sessions
                      </h2>
                    </div>
                    <span className="text-sm text-muted-foreground">
                      Today: {todayCount} {todayCount === 1 ? "session" : "sessions"} recorded
                    </span>
                  </div>
                  {/* Desktop / tablet table */}
                  <div className="relative hidden overflow-x-auto xl:block">
                    <table className="w-full text-left text-[0.95rem]">
                      <caption className="sr-only">Most recently recorded sessions</caption>
                      <thead className="bg-role-soft/60 text-[0.8125rem] font-semibold text-role-soft-foreground">
                        <tr>
                          <th scope="col" className="px-6 py-3 font-semibold">
                            Patient
                          </th>
                          <th scope="col" className="px-4 py-3 font-semibold">
                            Exercise
                          </th>
                          <th scope="col" className="px-4 py-3 font-semibold">
                            Date
                          </th>
                          <th scope="col" className="px-4 py-3 text-right font-semibold">
                            Repetitions
                          </th>
                          <th scope="col" className="px-4 py-3 text-right font-semibold">
                            Measured range
                          </th>
                          <th scope="col" className="px-4 py-3 font-semibold">
                            Coaching
                          </th>
                          <th scope="col" className="px-6 py-3 text-right">
                            <span className="sr-only">Actions</span>
                          </th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border">
                        {recent.map((s) => (
                          <tr key={s.id} className="row-hover">
                            <td className="px-6 py-3.5">
                              <div className="flex items-center gap-3">
                                <Avatar name={nameOf(s.patientId)} className="size-8 text-xs" />
                                <span className="font-medium text-heading">
                                  {nameOf(s.patientId)}
                                </span>
                              </div>
                            </td>
                            <td className="px-4 py-3.5">{EXERCISE_LABELS[s.exercise]}</td>
                            <td className="tabular px-4 py-3.5 text-muted-foreground">
                              {formatDate(s.date, { day: "numeric", month: "short" })}
                            </td>
                            <td className="tabular px-4 py-3.5 text-right">{s.totalReps}</td>
                            <td className="tabular px-4 py-3.5 text-right font-medium">
                              {s.meanRom}°
                            </td>
                            <td className="px-4 py-3.5">
                              {coachingBadge(s.insights.coaching.status)}
                            </td>
                            <td className="px-6 py-2.5 text-right">
                              <Link
                                to="/clinic/sessions/$sessionId"
                                params={{ sessionId: s.id }}
                                className={buttonVariants({
                                  variant: "outline",
                                  size: "sm",
                                  className: "group",
                                })}
                                aria-label={`Open session ${s.id} for ${nameOf(s.patientId)}`}
                              >
                                Open
                                <ArrowRight className="arrow-nudge size-4" aria-hidden="true" />
                              </Link>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  {/* Mobile stacked cards */}
                  <ul className="divide-y divide-border md:grid md:grid-cols-2 md:divide-y-0 md:gap-px md:bg-border xl:hidden">
                    {recent.map((s) => (
                      <li key={s.id}>
                        <Link
                          to="/clinic/sessions/$sessionId"
                          params={{ sessionId: s.id }}
                          className="group row-hover block h-full bg-card px-5 py-4"
                        >
                          <div className="flex items-center gap-3">
                            <Avatar name={nameOf(s.patientId)} className="size-9 text-xs" />
                            <div className="min-w-0 flex-1">
                              <p className="font-semibold text-heading">{nameOf(s.patientId)}</p>
                              <p className="text-sm text-muted-foreground">
                                {EXERCISE_LABELS[s.exercise]} ·{" "}
                                {formatDate(s.date, { day: "numeric", month: "short" })}
                              </p>
                            </div>
                            <ArrowRight
                              className="arrow-nudge size-5 text-muted-foreground"
                              aria-hidden="true"
                            />
                          </div>
                          <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
                            <span className="tabular">
                              <span className="text-muted-foreground">Reps </span>
                              <span className="font-semibold text-heading">{s.totalReps}</span>
                            </span>
                            <span className="tabular">
                              <span className="text-muted-foreground">Range </span>
                              <span className="font-semibold text-heading">{s.meanRom}°</span>
                            </span>
                            {coachingBadge(s.insights.coaching.status)}
                          </div>
                        </Link>
                      </li>
                    ))}
                  </ul>
                </section>
              </div>
            </>
          );
        }}
      </QueryState>
    </div>
  );
}
