import { useState } from "react";
import { Link } from "@tanstack/react-router";
import {
  Activity,
  ArrowRight,
  CalendarCheck2,
  CalendarRange,
  Camera,
  Clock3,
  Hand,
  LineChart as LineChartIcon,
  MessageSquareQuote,
  MessageSquareText,
  Play,
  Repeat,
  Target,
} from "lucide-react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  EXERCISE_LABELS,
  formatTarget,
  getPatientMessages,
  getPatientSessions,
  getPrescription,
} from "@/api";
import { useAuth } from "@/components/auth";
import { ActivityStrip, MiniBars, Sparkline, dailyCounts } from "@/components/mini-charts";
import { PoseDiagram } from "@/components/pose-diagram";
import { rangeSummary } from "@/components/progress-charts";
import {
  Avatar,
  EmptyState,
  LoadingSkeleton,
  MetricCard,
  QueryState,
  StatusBadge,
  formatDate,
} from "@/components/shared";
import { buttonVariants } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { useMockData } from "@/hooks/use-mock-data";
import { IMAGES } from "@/lib/images";
import { cn } from "@/lib/utils";

function timeGreeting() {
  const hour = new Date().getHours();
  if (hour < 12) return "Good morning";
  if (hour < 17) return "Good afternoon";
  return "Good evening";
}

type ChartPoint = { date: string; fullDate: string; rom: number };

function ChartTooltip({
  active,
  payload,
}: {
  active?: boolean;
  payload?: { payload: ChartPoint }[];
}) {
  const point = payload?.[0]?.payload;
  if (!active || !point) return null;
  return (
    <div className="rounded-xl border border-border bg-card px-3.5 py-2.5 shadow-[var(--shadow-raised)]">
      <p className="text-xs font-medium text-muted-foreground">{point.fullDate}</p>
      <p className="tabular mt-0.5 text-base font-bold text-heading">
        {point.rom}°{" "}
        <span className="text-xs font-medium text-muted-foreground">measured range</span>
      </p>
    </div>
  );
}

export function PatientHomePage() {
  const auth = useAuth();
  const [chartWindow, setChartWindow] = useState<"recent" | "all">("all");
  const query = useMockData(async () => {
    const [prescription, sessions, messages] = await Promise.all([
      getPrescription(auth.userId),
      getPatientSessions(auth.userId),
      getPatientMessages(auth.userId),
    ]);
    return { prescription, sessions, messages };
  }, [auth.userId]);
  const firstName = auth.name.split(" ")[0] ?? auth.name;
  const today = new Date().toLocaleDateString("en-GB", {
    weekday: "long",
    day: "numeric",
    month: "long",
  });

  return (
    <div className="page-enter">
      {/* Compact dashboard header. The profile lives in the sidebar (desktop) or top bar (mobile) only. */}
      <header className="mb-6 sm:mb-8">
        <p className="text-sm font-semibold text-role">{today}</p>
        <h1 className="mt-1 text-[1.75rem] font-bold tracking-tight text-heading sm:text-[2.25rem]">
          {timeGreeting()}, {firstName}
        </h1>
        <p className="mt-1.5 text-base leading-7 text-muted-foreground sm:text-lg">
          Let’s take your next step towards better movement.
        </p>
      </header>

      <QueryState query={query} loading={<LoadingSkeleton rows={3} />}>
        {({ prescription, sessions, messages }) => {
          // Never assume the API order: sort chronologically before choosing "latest".
          const chronological = [...sessions].sort(
            (a, b) => new Date(a.date).getTime() - new Date(b.date).getTime(),
          );
          const latest = chronological.at(-1);
          const target = prescription?.targetRom ?? null;
          const last7 = dailyCounts(
            sessions.map((s) => s.date),
            7,
          );
          const last14 = dailyCounts(
            sessions.map((s) => s.date),
            14,
          );
          const activeDays = last14.filter((d) => d.count > 0).length;
          const unread = messages.filter((m) => !m.read).length;
          const message = messages[0];
          const windowed = chartWindow === "recent" ? chronological.slice(-4) : chronological;
          const chartPoints: ChartPoint[] = windowed.map((s) => ({
            date: new Date(s.date).toLocaleDateString("en-GB", { day: "numeric", month: "short" }),
            fullDate: new Date(s.date).toLocaleDateString("en-GB", {
              weekday: "short",
              day: "numeric",
              month: "long",
            }),
            rom: s.meanRom,
          }));

          return (
            <div className="bento">
              {/* A. Prescribed exercise — the most important element, first on every screen size */}
              {!prescription ? (
                <div className="md:col-span-6 xl:col-span-8">
                  <EmptyState
                    icon={<Clock3 />}
                    title="Your physiotherapist is preparing your exercise"
                    message="There’s nothing you need to do yet. When your physiotherapist adds your first exercise, it will appear here with clear instructions."
                    action={
                      <Link
                        to="/patient/settings"
                        className={buttonVariants({ variant: "outline" })}
                      >
                        Adjust reading and display settings
                      </Link>
                    }
                  />
                </div>
              ) : (
                <Card
                  variant="primary-action"
                  className="overflow-hidden md:col-span-6 xl:col-span-8"
                >
                  <section
                    aria-labelledby="today-exercise"
                    className="grid md:grid-cols-[minmax(0,1fr)_15rem] xl:grid-cols-[minmax(0,1fr)_17rem]"
                  >
                    <div className="flex flex-col p-6 sm:p-7">
                      <span className="inline-flex w-fit items-center gap-2 rounded-full bg-card/90 px-3 py-1 text-xs font-semibold text-role ring-1 ring-role/15">
                        <span className="size-1.5 rounded-full bg-role" aria-hidden="true" />
                        Your prescribed exercise
                      </span>
                      <h2
                        id="today-exercise"
                        className="mt-3 text-[1.75rem] font-bold leading-tight tracking-tight text-heading sm:text-[2.125rem]"
                      >
                        {EXERCISE_LABELS[prescription.exercise]}
                      </h2>

                      {/* One integrated measurement strip instead of nested mini-cards */}
                      <dl className="mt-5 grid grid-cols-3 divide-x divide-border/80 rounded-2xl border border-border/80 bg-card/85 py-3.5 shadow-[0_1px_2px_rgb(23_54_93_/_0.04)]">
                        {[
                          {
                            icon: Repeat,
                            label: "Repetitions",
                            value: String(prescription.targetReps),
                          },
                          {
                            icon: Target,
                            label: "Target",
                            value: formatTarget(prescription.targetRom),
                          },
                          {
                            icon: Camera,
                            label: "Camera",
                            value: prescription.exercise === "elbow_flexion" ? "Side-on" : "Facing",
                          },
                        ].map((item) => (
                          <div key={item.label} className="min-w-0 px-3 sm:px-4">
                            <dt className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground sm:text-[0.8125rem]">
                              <item.icon className="size-4 shrink-0 text-role" aria-hidden="true" />
                              {item.label}
                            </dt>
                            <dd
                              className={cn(
                                "mt-1 text-xl font-bold leading-tight text-heading sm:text-2xl",
                                item.label !== "Camera" && "tabular",
                              )}
                            >
                              {item.value}
                            </dd>
                          </div>
                        ))}
                      </dl>

                      {prescription.notes ? (
                        <figure className="mt-4 flex gap-3 rounded-2xl bg-card/70 px-4 py-3 ring-1 ring-inset ring-border/70">
                          <MessageSquareQuote
                            className="mt-0.5 size-5 shrink-0 text-role"
                            aria-hidden="true"
                          />
                          <div className="min-w-0">
                            <figcaption className="text-xs font-semibold text-muted-foreground">
                              From your physiotherapist
                            </figcaption>
                            <blockquote className="mt-0.5 text-[0.98rem] leading-6 text-foreground">
                              {prescription.notes}
                            </blockquote>
                          </div>
                        </figure>
                      ) : null}

                      <div className="mt-6 flex flex-col gap-3 sm:flex-row sm:items-center">
                        <Link
                          to="/patient/setup"
                          className={buttonVariants({
                            size: "lg",
                            className: "group w-full sm:w-auto sm:min-w-56",
                          })}
                        >
                          <Play fill="currentColor" className="size-4" />
                          Start exercise
                          <ArrowRight className="arrow-nudge size-4" aria-hidden="true" />
                        </Link>
                        <p className="flex items-center gap-2 text-sm font-medium text-muted-foreground">
                          <Hand className="size-4 shrink-0 text-warning" aria-hidden="true" />
                          Stop at any time if you feel pain.
                        </p>
                      </div>
                    </div>

                    {/* Exercise-specific diagram on a framed surface */}
                    <div className="relative hidden border-l border-border/70 bg-card/55 p-5 md:grid md:place-items-center">
                      <div
                        className="absolute inset-0 opacity-60"
                        style={{
                          backgroundImage:
                            "radial-gradient(var(--color-border) 1px, transparent 1px)",
                          backgroundSize: "16px 16px",
                        }}
                        aria-hidden="true"
                      />
                      <div className="relative w-full rounded-2xl border border-border/80 bg-card p-3 shadow-[var(--shadow-card)]">
                        <PoseDiagram
                          exercise={prescription.exercise}
                          target={prescription.targetRom}
                          background={false}
                          className="mx-auto max-w-[13rem]"
                        />
                        <p className="mt-1 text-center text-xs font-medium text-muted-foreground">
                          {prescription.exercise === "elbow_flexion"
                            ? "Bend the elbow, upper arm still"
                            : "Lift the straight arm out to the side"}
                        </p>
                      </div>
                    </div>
                  </section>
                </Card>
              )}

              {/* B. Supporting image-led welcome card (desktop / tablet) */}
              <Card
                variant="feature"
                className="hidden overflow-hidden p-3 md:col-span-6 md:flex md:flex-row md:items-center xl:col-span-4 xl:flex-col xl:items-stretch xl:self-stretch"
              >
                <div className="overflow-hidden rounded-[1rem] bg-role-soft md:w-1/2 md:shrink-0 xl:w-auto xl:flex-1">
                  <img
                    src={IMAGES.patientWelcome.src}
                    alt={IMAGES.patientWelcome.alt}
                    width={IMAGES.patientWelcome.width}
                    height={IMAGES.patientWelcome.height}
                    decoding="async"
                    className="aspect-[4/3] w-full object-cover xl:aspect-auto xl:h-full xl:min-h-64"
                  />
                </div>
                <div className="px-3 pb-3 pt-4 md:px-6 md:py-4 xl:px-3 xl:pb-3 xl:pt-4">
                  <h2 className="text-xl font-bold tracking-tight text-heading">
                    Your recovery, at your pace.
                  </h2>
                  <p className="mt-1.5 text-[0.95rem] leading-6 text-muted-foreground">
                    Follow your physiotherapist’s guidance, one step at a time.
                  </p>
                </div>
              </Card>

              {/* C. Progress overview */}
              <div className="mt-2 flex items-end justify-between gap-3 md:col-span-6 xl:col-span-12">
                <h2
                  id="progress-overview"
                  className="text-[1.375rem] font-semibold tracking-tight text-heading"
                >
                  Your progress
                </h2>
                <Link
                  to="/patient/progress"
                  className="group inline-flex min-h-12 items-center gap-1.5 rounded-xl px-3 text-[0.95rem] font-semibold text-role transition-colors hover:bg-role-soft"
                >
                  See full progress
                  <ArrowRight className="arrow-nudge size-4" aria-hidden="true" />
                </Link>
              </div>

              <MetricCard
                variant="visual"
                className="self-stretch md:col-span-2 xl:col-span-4"
                label="Sessions completed"
                value={sessions.length}
                icon={<CalendarCheck2 />}
                detail={
                  latest
                    ? `Last session on ${formatDate(latest.date, { weekday: "short", day: "numeric", month: "long" })}`
                    : "Your first session will appear here."
                }
                visual={
                  sessions.length ? (
                    <div>
                      <p className="mb-2 text-xs font-semibold text-muted-foreground">
                        Last 7 days
                      </p>
                      <MiniBars data={last7} label="Sessions in the last 7 days" />
                    </div>
                  ) : null
                }
              />
              <MetricCard
                variant="visual"
                className="self-stretch md:col-span-2 xl:col-span-4"
                label="Latest movement range"
                value={latest ? `${latest.meanRom}°` : "—"}
                icon={<Activity />}
                detail={
                  latest
                    ? target
                      ? `Average in your latest session. Prescribed target: ${target}°.`
                      : "Average measured range in your latest session."
                    : "Measured after your first session."
                }
                visual={
                  latest ? (
                    <div>
                      <p className="mb-1 flex items-center justify-between text-xs font-semibold text-muted-foreground">
                        <span>Recorded sessions</span>
                        {target ? (
                          <span className="flex items-center gap-1.5 font-medium">
                            <span
                              className="h-0 w-3 border-t-[1.5px] border-dashed border-navy/60"
                              aria-hidden="true"
                            />
                            Prescribed target
                          </span>
                        ) : null}
                      </p>
                      <Sparkline
                        values={chronological.slice(-10).map((s) => s.meanRom)}
                        target={target}
                        label="Measured range across recent sessions"
                      />
                    </div>
                  ) : null
                }
              />
              <MetricCard
                variant="visual"
                className="self-stretch md:col-span-2 xl:col-span-4"
                label="Exercise consistency"
                value={`${activeDays} of 14`}
                icon={<CalendarRange />}
                detail="Days with a session in the last two weeks. Rest days are part of recovery."
                visual={<ActivityStrip data={last14} label="Exercise days in the last 14 days" />}
              />

              {/* D. Movement progress chart */}
              <Card className="p-5 sm:p-6 md:col-span-6 xl:col-span-8">
                <section aria-labelledby="home-chart-title">
                  <div className="flex flex-wrap items-start justify-between gap-4">
                    <div className="flex items-start gap-3.5">
                      <span className="icon-tile" aria-hidden="true">
                        <LineChartIcon />
                      </span>
                      <div>
                        <h2
                          id="home-chart-title"
                          className="text-lg font-semibold text-heading sm:text-xl"
                        >
                          Your movement progress
                        </h2>
                        <div className="mt-1.5 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-muted-foreground">
                          {latest ? (
                            <span>
                              Latest{" "}
                              <span className="tabular font-semibold text-heading">
                                {latest.meanRom}°
                              </span>
                            </span>
                          ) : null}
                          {target ? (
                            <span>
                              Prescribed target{" "}
                              <span className="tabular font-semibold text-heading">{target}°</span>
                            </span>
                          ) : (
                            <span>No prescribed target yet</span>
                          )}
                        </div>
                      </div>
                    </div>
                    {sessions.length > 4 ? (
                      <div className="segmented" role="group" aria-label="Sessions shown in chart">
                        {(
                          [
                            { id: "recent", label: "Last 4" },
                            { id: "all", label: "All sessions" },
                          ] as const
                        ).map((option) => (
                          <button
                            key={option.id}
                            type="button"
                            aria-pressed={chartWindow === option.id}
                            onClick={() => setChartWindow(option.id)}
                            className={cn(
                              "min-h-10 rounded-[0.65rem] px-3.5 text-sm font-semibold transition-colors duration-200",
                              chartWindow === option.id
                                ? "bg-card text-role shadow-[0_1px_3px_rgb(23_54_93_/_0.12)]"
                                : "text-muted-foreground hover:text-heading",
                            )}
                          >
                            {option.label}
                          </button>
                        ))}
                      </div>
                    ) : null}
                  </div>

                  {chartPoints.length ? (
                    <>
                      <div className="mt-5 h-64" aria-hidden="true">
                        <ResponsiveContainer width="100%" height="100%">
                          <ComposedChart
                            data={chartPoints}
                            margin={{ top: 12, right: 16, left: -8, bottom: 0 }}
                          >
                            <defs>
                              <linearGradient id="romArea" x1="0" y1="0" x2="0" y2="1">
                                <stop
                                  offset="0%"
                                  stopColor="var(--color-role)"
                                  stopOpacity={0.24}
                                />
                                <stop
                                  offset="100%"
                                  stopColor="var(--color-role)"
                                  stopOpacity={0.02}
                                />
                              </linearGradient>
                            </defs>
                            <CartesianGrid stroke="var(--color-border)" vertical={false} />
                            <XAxis
                              dataKey="date"
                              tick={{ fill: "var(--color-muted-foreground)", fontSize: 12 }}
                              tickLine={false}
                              axisLine={{ stroke: "var(--color-border)" }}
                              tickMargin={8}
                            />
                            <YAxis
                              domain={[0, 180]}
                              ticks={[0, 45, 90, 135, 180]}
                              unit="°"
                              width={48}
                              tick={{ fill: "var(--color-muted-foreground)", fontSize: 12 }}
                              tickLine={false}
                              axisLine={false}
                            />
                            <Tooltip
                              content={<ChartTooltip />}
                              cursor={{
                                stroke: "var(--color-role)",
                                strokeOpacity: 0.25,
                                strokeWidth: 24,
                              }}
                            />
                            {target ? (
                              <ReferenceLine
                                y={target}
                                stroke="var(--navy)"
                                strokeDasharray="6 5"
                                strokeWidth={1.5}
                                ifOverflow="extendDomain"
                                label={{
                                  value: `Target ${target}°`,
                                  position: "insideTopLeft",
                                  fill: "var(--navy)",
                                  fontSize: 12,
                                  fontWeight: 600,
                                }}
                              />
                            ) : null}
                            <Area
                              type="monotone"
                              dataKey="rom"
                              stroke="none"
                              fill="url(#romArea)"
                              isAnimationActive={false}
                            />
                            <Line
                              type="monotone"
                              dataKey="rom"
                              name="Measured range"
                              stroke="var(--color-role)"
                              strokeWidth={3}
                              dot={{
                                r: 4,
                                fill: "var(--color-card)",
                                stroke: "var(--color-role)",
                                strokeWidth: 2.5,
                              }}
                              activeDot={{
                                r: 7,
                                fill: "var(--color-role)",
                                stroke: "var(--color-card)",
                                strokeWidth: 3,
                              }}
                              isAnimationActive={false}
                            />
                          </ComposedChart>
                        </ResponsiveContainer>
                      </div>
                      <div
                        className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-1 text-xs font-medium text-muted-foreground"
                        aria-hidden="true"
                      >
                        <span className="flex items-center gap-1.5">
                          <span className="h-[3px] w-4 rounded-full bg-role" />
                          Measured range per session
                        </span>
                        {target ? (
                          <span className="flex items-center gap-1.5">
                            <span className="w-4 border-t-[1.5px] border-dashed border-navy" />
                            Prescribed target
                          </span>
                        ) : null}
                      </div>
                      {chartPoints.length === 1 ? (
                        <p className="mt-3 rounded-xl bg-surface-soft px-4 py-3 text-sm text-muted-foreground ring-1 ring-inset ring-border/70">
                          One session recorded so far. Your trend line will appear after your next
                          saved session.
                        </p>
                      ) : null}
                      <p className="mt-3 text-sm leading-6 text-muted-foreground">
                        <span className="font-semibold text-heading">Summary: </span>
                        {rangeSummary(windowed, target, "patient")}
                      </p>
                    </>
                  ) : (
                    <div className="mt-5 flex flex-col items-center rounded-2xl bg-surface-soft px-6 py-10 text-center ring-1 ring-inset ring-border/70">
                      <span className="icon-tile" aria-hidden="true">
                        <LineChartIcon />
                      </span>
                      <p className="mt-3 font-semibold text-heading">No movement recorded yet</p>
                      <p className="mt-1 max-w-sm text-sm leading-6 text-muted-foreground">
                        Complete and save your first session to see your measured range here.
                      </p>
                    </div>
                  )}
                </section>
              </Card>

              {/* E. Care team: approved guidance only (getPatientMessages returns approved messages) */}
              <Card className="p-5 sm:p-6 md:col-span-6 xl:col-span-4">
                <section aria-labelledby="care-team-title">
                  <div className="flex items-center justify-between gap-3">
                    <h2
                      id="care-team-title"
                      className="flex items-center gap-2.5 text-lg font-semibold text-heading"
                    >
                      <span className="icon-tile" aria-hidden="true">
                        <MessageSquareText />
                      </span>
                      Your care team
                    </h2>
                    {unread ? <StatusBadge tone="brand" label={`${unread} new`} /> : null}
                  </div>
                  {message ? (
                    <>
                      <div className="mt-5 flex items-center gap-3">
                        <Avatar
                          name={message.physioName}
                          className="size-11 bg-navy text-white dark:text-background"
                        />
                        <div className="min-w-0">
                          <p className="truncate font-semibold text-heading">
                            {message.physioName}
                          </p>
                          <p className="text-sm text-muted-foreground">Physiotherapist</p>
                        </div>
                      </div>
                      <div
                        className={cn(
                          "relative mt-4 rounded-2xl rounded-tl-md p-4",
                          message.read
                            ? "bg-surface-soft ring-1 ring-inset ring-border/70"
                            : "bg-role-soft ring-1 ring-inset ring-role/20",
                        )}
                      >
                        <div className="flex items-center justify-between gap-2 text-xs font-medium text-muted-foreground">
                          <time dateTime={message.createdAt}>
                            {formatDate(message.createdAt, {
                              day: "numeric",
                              month: "long",
                              year: "numeric",
                            })}
                          </time>
                          {!message.read ? (
                            <span className="flex items-center gap-1.5 font-semibold text-role">
                              <span className="size-2 rounded-full bg-role" aria-hidden="true" />
                              Unread
                            </span>
                          ) : (
                            <span>Read</span>
                          )}
                        </div>
                        <p className="mt-2 line-clamp-4 text-[0.98rem] leading-7 text-foreground">
                          {message.message}
                        </p>
                      </div>
                      <Link
                        to="/patient/messages"
                        className={buttonVariants({
                          variant: "secondary",
                          className: "group mt-4 w-full",
                        })}
                      >
                        View message
                        <ArrowRight className="arrow-nudge size-4" aria-hidden="true" />
                      </Link>
                    </>
                  ) : (
                    <div className="mt-5 rounded-2xl bg-surface-soft p-5 text-center ring-1 ring-inset ring-border/70">
                      <p className="font-semibold text-heading">No messages yet</p>
                      <p className="mt-1 text-sm leading-6 text-muted-foreground">
                        When your physiotherapist approves guidance for you, it will appear here.
                      </p>
                    </div>
                  )}
                </section>
              </Card>
            </div>
          );
        }}
      </QueryState>
    </div>
  );
}
