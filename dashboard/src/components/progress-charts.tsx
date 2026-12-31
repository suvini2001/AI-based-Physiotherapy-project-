import { CalendarDays, Check } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import type { Session } from "@/api";
import { localDayKey } from "@/components/mini-charts";

const axisTick = { fill: "var(--color-muted-foreground)", fontSize: 12 };
const tooltipStyle = {
  background: "var(--color-card)",
  border: "1px solid var(--color-border)",
  borderRadius: 12,
  fontSize: 13,
  boxShadow: "var(--shadow-card)",
};

function chartData(sessions: Session[]) {
  return [...sessions]
    .sort((a, b) => a.date.localeCompare(b.date))
    .map((s) => ({
      date: new Date(s.date).toLocaleDateString("en-GB", { day: "numeric", month: "short" }),
      rom: s.meanRom,
      reps: s.totalReps,
    }));
}

/** Plain-language summary so the chart content is available without seeing it. */
export function rangeSummary(
  sessions: Session[],
  targetRom: number | null | undefined,
  audience: "patient" | "clinic" = "patient",
) {
  const data = chartData(sessions);
  if (!data.length) return "No sessions have been recorded yet.";
  const first = data[0]!;
  const last = data.at(-1)!;
  const sessionsWord = data.length === 1 ? "session" : "sessions";
  const targetText = targetRom ? ` Prescribed target: ${targetRom}°.` : "";
  const base =
    data.length === 1
      ? `1 recorded session. Measured range was ${last.rom}° on ${last.date}.${targetText}`
      : `${data.length} recorded ${sessionsWord}. Measured range was ${first.rom}° on ${first.date} and ${last.rom}° on ${last.date}.${targetText}`;
  if (data.length < 3)
    return `${base} ${audience === "patient" ? "Complete a few more sessions to see a trend." : "Insufficient history to describe a trend."}`;
  return base;
}

export function ProgressCharts({
  sessions,
  targetRom = 120,
  audience = "clinic",
}: {
  sessions: Session[];
  targetRom?: number;
  audience?: "patient" | "clinic";
}) {
  const data = chartData(sessions);
  const romTitle = audience === "patient" ? "Your measured movement" : "Measured range of motion";
  return (
    <div className="grid grid-cols-1 gap-5 xl:grid-cols-2 [&>*]:min-w-0">
      <section className="card-surface print-card p-5 sm:p-6" aria-labelledby="rom-chart-title">
        <h2 id="rom-chart-title" className="text-lg font-semibold text-heading">
          {romTitle}
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">
          Average degrees per session. The dashed line shows your physiotherapist’s target.
        </p>
        <div className="mt-5 h-64" aria-hidden="true">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={data} margin={{ top: 8, right: 12, left: -8, bottom: 0 }}>
              <CartesianGrid stroke="var(--color-border)" strokeDasharray="3 5" vertical={false} />
              <XAxis
                dataKey="date"
                tick={axisTick}
                tickLine={false}
                axisLine={{ stroke: "var(--color-border)" }}
              />
              <YAxis
                domain={[0, 180]}
                ticks={[0, 45, 90, 135, 180]}
                unit="°"
                tick={axisTick}
                tickLine={false}
                axisLine={false}
              />
              <Tooltip
                contentStyle={tooltipStyle}
                formatter={(value) => [`${value}°`, "Measured range"]}
              />
              <Legend
                verticalAlign="top"
                height={28}
                iconType="plainline"
                wrapperStyle={{ fontSize: 13 }}
              />
              {targetRom > 0 ? (
                <ReferenceLine
                  y={targetRom}
                  stroke="var(--navy)"
                  strokeDasharray="6 5"
                  strokeWidth={1.5}
                  label={{
                    value: `Target ${targetRom}°`,
                    position: "insideTopRight",
                    fill: "var(--navy)",
                    fontSize: 12,
                  }}
                />
              ) : null}
              <Line
                type="monotone"
                dataKey="rom"
                name="Measured range (°)"
                stroke="var(--color-role)"
                strokeWidth={3}
                dot={{ r: 4, fill: "var(--color-card)", strokeWidth: 2.5 }}
                activeDot={{ r: 6 }}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
        <p className="mt-3 text-sm leading-6 text-muted-foreground">
          <span className="font-medium text-foreground">Summary: </span>
          {rangeSummary(sessions, targetRom, audience)}
        </p>
      </section>
      <section className="card-surface print-card p-5 sm:p-6" aria-labelledby="reps-chart-title">
        <h2 id="reps-chart-title" className="text-lg font-semibold text-heading">
          Repetitions per session
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">
          Completed repetitions in each recorded session.
        </p>
        <div className="mt-5 h-64" aria-hidden="true">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={data} margin={{ top: 8, right: 12, left: -16, bottom: 0 }}>
              <CartesianGrid stroke="var(--color-border)" strokeDasharray="3 5" vertical={false} />
              <XAxis
                dataKey="date"
                tick={axisTick}
                tickLine={false}
                axisLine={{ stroke: "var(--color-border)" }}
              />
              <YAxis allowDecimals={false} tick={axisTick} tickLine={false} axisLine={false} />
              <Tooltip
                contentStyle={tooltipStyle}
                cursor={{ fill: "var(--color-role-soft)" }}
                formatter={(value) => [value, "Repetitions"]}
              />
              <Bar
                dataKey="reps"
                name="Repetitions"
                fill="var(--color-role)"
                radius={[6, 6, 0, 0]}
                maxBarSize={36}
              />
            </BarChart>
          </ResponsiveContainer>
        </div>
        <p className="mt-3 text-sm leading-6 text-muted-foreground">
          <span className="font-medium text-foreground">Summary: </span>
          {data.length
            ? `Between ${Math.min(...data.map((d) => d.reps))} and ${Math.max(...data.map((d) => d.reps))} repetitions per session across ${data.length} recorded ${data.length === 1 ? "session" : "sessions"}.`
            : "No sessions yet."}
        </p>
      </section>
    </div>
  );
}

export function ExerciseCalendar({ sessions }: { sessions: Session[] }) {
  // Days are the patient's own local days (a 2 a.m. session belongs to that morning, not to
  // the day before in UTC).
  const dates = new Map<string, number>();
  sessions.forEach((s) => {
    const key = localDayKey(s.date);
    dates.set(key, (dates.get(key) ?? 0) + 1);
  });
  const today = new Date();
  const days = Array.from(
    { length: 28 },
    (_, i) => new Date(today.getFullYear(), today.getMonth(), today.getDate() - 27 + i),
  );
  const active = days.filter((d) => dates.has(localDayKey(d))).length;
  return (
    <section className="card-surface p-5 sm:p-6" aria-labelledby="calendar-title">
      <h2
        id="calendar-title"
        className="flex items-center gap-2 text-lg font-semibold text-heading"
      >
        <CalendarDays className="size-5 text-role" aria-hidden="true" />
        Your exercise days
      </h2>
      <p className="mt-1 text-sm leading-6 text-muted-foreground">
        Last four weeks. You exercised on {active} {active === 1 ? "day" : "days"}. Rest days are
        part of recovery.
      </p>
      <div className="mt-5 grid grid-cols-7 gap-1.5 sm:gap-2" role="list">
        {days.map((d) => {
          const key = localDayKey(d);
          const count = dates.get(key) ?? 0;
          const label = `${d.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" })}: ${count ? `${count} session${count > 1 ? "s" : ""}` : "no session"}`;
          return (
            <div
              key={key}
              role="listitem"
              aria-label={label}
              title={label}
              className={`flex aspect-square max-h-14 flex-col items-center justify-center rounded-lg text-sm font-medium ${count ? "bg-role text-role-foreground" : "bg-muted text-muted-foreground"}`}
            >
              <span aria-hidden="true">{d.getDate()}</span>
              {count ? <Check className="size-3.5" aria-hidden="true" strokeWidth={3} /> : null}
            </div>
          );
        })}
      </div>
    </section>
  );
}
