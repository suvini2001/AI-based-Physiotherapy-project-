import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "@tanstack/react-router";
import {
  ArrowRight,
  CheckCircle2,
  Clock3,
  Lightbulb,
  Repeat,
  Save,
  Sparkles,
  Target,
  Trash2,
  UserRoundCheck,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { toast } from "sonner";
import {
  discardDraftSession,
  FAULT_LABELS,
  formatTarget,
  getDraftSession,
  getPrescription,
  saveDraftSession,
  type Session,
} from "@/api";
import { useAuth } from "@/components/auth";
import { Button } from "@/components/ui/button";
import { DemoLabel, EmptyState, MetricCard, QueryState } from "@/components/shared";
import { Modal } from "@/components/modal";
import { useMockData } from "@/hooks/use-mock-data";
import { buttonVariants } from "@/components/ui/button";

export function PatientResultsPage() {
  const auth = useAuth();
  const query = useMockData(async () => {
    const [session, prescription] = await Promise.all([
      getDraftSession(),
      getPrescription(auth.userId),
    ]);
    return { session, prescription };
  }, [auth.userId]);
  return (
    <QueryState query={query}>
      {({ session, prescription }) =>
        session ? (
          <Results
            session={session}
            targetReps={prescription?.targetReps ?? session.totalReps}
            targetRom={prescription?.targetRom ?? session.meanRom}
          />
        ) : (
          <EmptyState
            title="No session waiting to be saved"
            message="Saved sessions appear in My progress. Unsaved results are removed after 60 seconds without activity."
            action={
              <Link to="/patient/progress" className={buttonVariants()}>
                Go to my progress
                <ArrowRight />
              </Link>
            }
          />
        )
      }
    </QueryState>
  );
}

function Results({
  session,
  targetReps,
  targetRom,
}: {
  session: Session;
  targetReps: number;
  targetRom: number;
}) {
  const navigate = useNavigate();
  const [secondsLeft, setSecondsLeft] = useState(60);
  const [discardOpen, setDiscardOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [expired, setExpired] = useState(false);
  useEffect(() => {
    const interval = window.setInterval(
      () => setSecondsLeft((value) => Math.max(0, value - 1)),
      1000,
    );
    const active = () => setSecondsLeft(60);
    window.addEventListener("pointerdown", active);
    window.addEventListener("keydown", active);
    return () => {
      window.clearInterval(interval);
      window.removeEventListener("pointerdown", active);
      window.removeEventListener("keydown", active);
    };
  }, []);
  useEffect(() => {
    if (secondsLeft === 0) {
      setExpired(true);
      void discardDraftSession();
    }
  }, [secondsLeft]);
  const topFault = useMemo(() => {
    const counts = new Map<string, number>();
    session.reps
      .flatMap((rep) => rep.faults)
      .forEach((fault) => counts.set(fault, (counts.get(fault) ?? 0) + 1));
    return [...counts.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] as
      keyof typeof FAULT_LABELS | undefined;
  }, [session]);
  const save = async () => {
    setSaving(true);
    try {
      await saveDraftSession();
      toast.success("Session saved. You can see it in My progress.");
      await navigate({ to: "/patient/progress" });
    } catch (reason) {
      toast.error(reason instanceof Error ? reason.message : "Could not save results");
    } finally {
      setSaving(false);
    }
  };
  const discard = async () => {
    await discardDraftSession();
    toast("Results discarded");
    await navigate({ to: "/patient" });
  };
  const totalDurationSec = useMemo(
    () => Math.round(session.reps.reduce((sum, r) => sum + (r.durationSec || 0), 0)),
    [session.reps],
  );
  if (expired)
    return (
      <EmptyState
        icon={<Clock3 />}
        title="These unsaved results have expired"
        message="To protect your privacy, unsaved results are removed after 60 seconds without activity. Your saved sessions are not affected. You can start the exercise again whenever you’re ready."
        action={
          <Link to="/patient" className={buttonVariants()}>
            Return home
          </Link>
        }
      />
    );
  const reachedTarget = session.totalReps >= targetReps;
  const lowRep = session.reps.reduce((min, rep) => Math.min(min, rep.rom), Infinity);
  const highRep = session.reps.reduce((max, rep) => Math.max(max, rep.rom), 0);
  return (
    <div className="page-enter mx-auto max-w-5xl space-y-6">
      <section className="card-surface border-success/25 bg-gradient-to-br from-success-soft/80 via-card to-role-soft/45 p-6 sm:p-8">
        <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
          <div className="flex items-start gap-4">
            <span
              className="grid size-13 shrink-0 place-items-center rounded-2xl bg-success-soft text-success ring-1 ring-success/20"
              aria-hidden="true"
            >
              <CheckCircle2 className="size-7" />
            </span>
            <div>
              <p className="text-sm font-semibold text-role">Session summary</p>
              <h1 className="mt-1 text-balance text-[1.75rem] font-bold tracking-tight text-heading sm:text-[2.125rem]">
                Well done. You’ve completed your session.
              </h1>
              <p className="mt-2 max-w-2xl leading-7 text-muted-foreground">
                Here is what was measured. This summary describes your movement only — it is not a
                diagnosis or a measure of recovery.
              </p>
            </div>
          </div>
          <DemoLabel className="self-start" />
        </div>
      </section>

      <div
        className={`flex flex-col gap-3 rounded-[18px] border p-4 sm:flex-row sm:items-center sm:justify-between sm:px-6 ${secondsLeft <= 15 ? "border-warning/40 bg-warning-soft" : "border-border bg-card shadow-[var(--shadow-card)]"}`}
      >
        <p className="flex items-start gap-3 text-[0.95rem] leading-6">
          <Clock3 className="mt-0.5 size-5 shrink-0 text-warning" aria-hidden="true" />
          <span>
            <strong className="font-semibold text-heading">Not saved yet.</strong> For your privacy,
            unsaved results are removed after 60 seconds without activity.{" "}
            <span className="tabular font-semibold text-heading">Time left: {secondsLeft}s</span>
          </span>
        </p>
        <Button onClick={() => void save()} loading={saving} className="shrink-0">
          <Save />
          Save session
        </Button>
      </div>
      {secondsLeft === 15 ? (
        <p className="sr-only" role="alert">
          15 seconds left to save your session.
        </p>
      ) : null}

      <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
        <MetricCard
          label="Completed repetitions"
          value={`${session.totalReps} of ${targetReps}`}
          detail={reachedTarget ? "You reached today’s target." : "Every repetition counts."}
          icon={<Repeat />}
        />
        <MetricCard
          label="Average measured range"
          value={`${session.meanRom}°`}
          detail={`Prescribed target: ${formatTarget(targetRom)}`}
          icon={<Target />}
        />
        <MetricCard
          label="Movement quality (simulated)"
          value={`${session.meanQuality}%`}
          detail="From simulated posture checks"
          icon={<Sparkles />}
        />
        <MetricCard
          label="Session duration"
          value={totalDurationSec > 0 ? `${totalDurationSec}s` : "—"}
          detail="Total active movement time"
          icon={<Clock3 />}
        />
      </div>

      <div className="mt-5 grid gap-5 lg:grid-cols-[1.25fr_.75fr]">
        <section className="card-surface p-5 sm:p-6" aria-labelledby="rep-chart-title">
          <h2 id="rep-chart-title" className="text-lg font-semibold">
            Range for each repetition
          </h2>
          <p className="text-sm text-muted-foreground">
            Degrees measured per repetition. The dashed line is your target.
          </p>
          <div className="mt-5 h-60" aria-hidden="true">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={session.reps} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
                <CartesianGrid
                  vertical={false}
                  stroke="var(--color-border)"
                  strokeDasharray="3 5"
                />
                <XAxis
                  dataKey="repNumber"
                  tick={{ fill: "var(--color-muted-foreground)", fontSize: 12 }}
                  tickLine={false}
                  axisLine={{ stroke: "var(--color-border)" }}
                />
                <YAxis
                  unit="°"
                  domain={[0, 180]}
                  ticks={[0, 45, 90, 135, 180]}
                  tick={{ fill: "var(--color-muted-foreground)", fontSize: 12 }}
                  tickLine={false}
                  axisLine={false}
                />
                <Tooltip
                  cursor={{ fill: "var(--color-role-soft)" }}
                  contentStyle={{
                    background: "var(--color-card)",
                    border: "1px solid var(--color-border)",
                    borderRadius: 12,
                  }}
                  formatter={(value) => [`${value}°`, "Range"]}
                  labelFormatter={(label) => `Repetition ${label}`}
                />
                <ReferenceLine y={targetRom} stroke="var(--navy)" strokeDasharray="6 5" />
                <Bar
                  dataKey="rom"
                  name="Range (degrees)"
                  fill="var(--color-role)"
                  radius={[6, 6, 0, 0]}
                  maxBarSize={32}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
          <p className="mt-3 text-sm leading-6 text-muted-foreground">
            <span className="font-medium text-foreground">Summary: </span>
            {session.reps.length} repetitions, ranging from {lowRep}° to {highRep}°. Target:{" "}
            {targetRom}°.
          </p>
        </section>
        <div className="flex flex-col gap-5">
          <section className="card-surface p-5 sm:p-6" aria-labelledby="improve-title">
            <span
              className="grid size-11 place-items-center rounded-xl bg-role-soft text-role"
              aria-hidden="true"
            >
              <Lightbulb className="size-5" />
            </span>
            {topFault ? (
              <>
                <h2 id="improve-title" className="mt-4 text-sm font-semibold text-muted-foreground">
                  One movement to improve
                </h2>
                <p className="mt-1 text-xl font-semibold">{FAULT_LABELS[topFault]}</p>
                <p className="mt-2 leading-7 text-muted-foreground">
                  Try moving a little more slowly and keep your upper body steady. This observation
                  comes from simulated checks.
                </p>
              </>
            ) : (
              <>
                <h2 id="improve-title" className="mt-4 text-sm font-semibold text-muted-foreground">
                  Movement observations
                </h2>
                <p className="mt-1 text-xl font-semibold">Nothing repeated stood out</p>
                <p className="mt-2 leading-7 text-muted-foreground">
                  The simulated checks didn’t find a repeated pattern this time. Keep moving
                  comfortably.
                </p>
              </>
            )}
          </section>
          <section className="card-surface p-5 sm:p-6" aria-labelledby="review-title">
            <h2 id="review-title" className="flex items-center gap-2 text-lg font-semibold">
              <UserRoundCheck className="size-5 text-role" aria-hidden="true" />
              Physiotherapist review
            </h2>
            <p className="mt-2 leading-7 text-muted-foreground">
              After you save, your physiotherapist will review this session. Any guidance they
              approve will appear in Messages. Saving does not change your prescription.
            </p>
          </section>
        </div>
      </div>

      <div className="mt-7 flex flex-col-reverse gap-3 border-t border-border pt-6 sm:flex-row sm:justify-end">
        <Button variant="danger-outline" size="lg" onClick={() => setDiscardOpen(true)}>
          <Trash2 />
          Discard results
        </Button>
        <Button size="lg" onClick={() => void save()} loading={saving}>
          <Save />
          Save session
        </Button>
      </div>
      {discardOpen ? (
        <Modal
          tone="danger"
          title="Discard these results?"
          description="This session will be permanently removed and won’t appear in your progress. Your physiotherapist won’t see it."
          onClose={() => setDiscardOpen(false)}
        >
          <div className="flex flex-col gap-3">
            <Button variant="danger" size="lg" onClick={() => void discard()}>
              Discard results
            </Button>
            <Button variant="outline" size="lg" onClick={() => setDiscardOpen(false)}>
              Keep my results
            </Button>
          </div>
        </Modal>
      ) : null}
    </div>
  );
}
