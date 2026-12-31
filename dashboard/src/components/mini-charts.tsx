import { useId } from "react";
import { cn } from "@/lib/utils";

/*
 * Small, honest data visualisations for dashboard cards.
 * Every component renders only the values it is given; when there is not
 * enough data it says so instead of drawing a placeholder line.
 */

/** Local calendar-day key (YYYY-MM-DD) — never UTC, so "today" matches the viewer.
 * A plain date ("2026-12-10") is already a calendar day and is kept as it is; a full
 * timestamp is converted to the viewer's own day. */
export function localDayKey(input: string | Date) {
  if (typeof input === "string" && /^\d{4}-\d{2}-\d{2}$/.test(input)) return input;
  const d = typeof input === "string" ? new Date(input) : input;
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** Counts of recorded sessions per local day for the last `days` days, oldest first. */
export function dailyCounts(dates: string[], days: number, today = new Date()) {
  const counts = new Map<string, number>();
  dates.forEach((date) => {
    const key = localDayKey(date);
    counts.set(key, (counts.get(key) ?? 0) + 1);
  });
  return Array.from({ length: days }, (_, index) => {
    const d = new Date(today.getFullYear(), today.getMonth(), today.getDate() - (days - 1 - index));
    const key = localDayKey(d);
    return { key, date: d, count: counts.get(key) ?? 0 };
  });
}

const dayLetter = (d: Date) => d.toLocaleDateString("en-GB", { weekday: "narrow" });
const longDay = (d: Date) =>
  d.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });

/** Vertical bars, one per day, height proportional to sessions recorded that day. */
export function MiniBars({
  data,
  label,
  showDayLetters = true,
  className,
}: {
  data: { key: string; date: Date; count: number }[];
  label: string;
  showDayLetters?: boolean;
  className?: string;
}) {
  const max = Math.max(1, ...data.map((d) => d.count));
  const total = data.reduce((sum, d) => sum + d.count, 0);
  const activeDays = data.filter((d) => d.count > 0).length;
  return (
    <figure className={cn("m-0", className)}>
      <div className="flex h-14 items-end gap-1.5" aria-hidden="true">
        {data.map((d) => (
          <div
            key={d.key}
            className="flex h-full flex-1 flex-col justify-end"
            title={`${longDay(d.date)}: ${d.count} ${d.count === 1 ? "session" : "sessions"}`}
          >
            <span
              className={cn(
                "block w-full rounded-[4px] transition-colors",
                d.count ? "bg-role" : "bg-muted",
              )}
              style={{ height: d.count ? `${Math.max(18, (d.count / max) * 100)}%` : "4px" }}
            />
          </div>
        ))}
      </div>
      {showDayLetters ? (
        <div
          className="mt-1.5 flex gap-1.5 text-center text-[0.7rem] font-medium text-muted-foreground"
          aria-hidden="true"
        >
          {data.map((d) => (
            <span key={d.key} className="flex-1">
              {dayLetter(d.date)}
            </span>
          ))}
        </div>
      ) : null}
      <figcaption className="sr-only">
        {label}: {total} {total === 1 ? "session" : "sessions"} on {activeDays} of {data.length}{" "}
        days.
      </figcaption>
    </figure>
  );
}

/** Day-by-day activity strip: a filled tile marks a day with a recorded session. No streaks. */
export function ActivityStrip({
  data,
  label,
  className,
}: {
  data: { key: string; date: Date; count: number }[];
  label: string;
  className?: string;
}) {
  const active = data.filter((d) => d.count > 0).length;
  return (
    <figure className={cn("m-0", className)}>
      <ol
        className="grid gap-1"
        style={{ gridTemplateColumns: `repeat(${data.length}, minmax(0, 1fr))` }}
        aria-hidden="true"
      >
        {data.map((d, index) => (
          <li
            key={d.key}
            title={`${longDay(d.date)}: ${d.count ? "session recorded" : "no session"}`}
            className={cn(
              "aspect-square max-h-6 rounded-[5px]",
              d.count
                ? "bg-role shadow-[inset_0_-2px_0_rgb(0_0_0_/_0.12)]"
                : "bg-muted ring-1 ring-inset ring-border/70",
              index === data.length - 1 && "ring-2 ring-role/40 ring-offset-1 ring-offset-card",
            )}
          />
        ))}
      </ol>
      <div
        className="mt-1.5 flex justify-between text-[0.7rem] font-medium text-muted-foreground"
        aria-hidden="true"
      >
        <span>{data[0]?.date.toLocaleDateString("en-GB", { day: "numeric", month: "short" })}</span>
        <span>Today</span>
      </div>
      <figcaption className="sr-only">
        {label}: sessions recorded on {active} of the last {data.length} days.
      </figcaption>
    </figure>
  );
}

/**
 * Sparkline of measured values on a fixed 0–180° scale (the same scale as the
 * full chart) so small changes are not exaggerated.
 */
export function Sparkline({
  values,
  target,
  label,
  className,
}: {
  values: number[];
  target?: number | null | undefined;
  label: string;
  className?: string;
}) {
  const gradientId = useId().replace(/:/g, "");
  if (values.length < 2) {
    return (
      <p
        className={cn(
          "rounded-lg bg-surface-soft px-3 py-2 text-xs leading-5 text-muted-foreground ring-1 ring-inset ring-border/70",
          className,
        )}
      >
        A trend line appears after two recorded sessions.
      </p>
    );
  }
  const w = 200;
  const h = 56;
  const pad = 4;
  const x = (i: number) => pad + (i / (values.length - 1)) * (w - pad * 2);
  const y = (v: number) => pad + (1 - Math.max(0, Math.min(180, v)) / 180) * (h - pad * 2);
  const line = values
    .map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`)
    .join(" ");
  const area = `${line} L${x(values.length - 1).toFixed(1)} ${h} L${x(0).toFixed(1)} ${h} Z`;
  const last = values.at(-1)!;
  return (
    <figure className={cn("m-0", className)}>
      <svg
        viewBox={`0 0 ${w} ${h}`}
        className="h-14 w-full overflow-visible"
        preserveAspectRatio="none"
        aria-hidden="true"
      >
        <defs>
          <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--color-role)" stopOpacity="0.22" />
            <stop offset="100%" stopColor="var(--color-role)" stopOpacity="0" />
          </linearGradient>
        </defs>
        {target ? (
          <line
            x1={0}
            x2={w}
            y1={y(target)}
            y2={y(target)}
            stroke="var(--navy)"
            strokeOpacity="0.55"
            strokeDasharray="4 4"
            strokeWidth="1.25"
            vectorEffect="non-scaling-stroke"
          />
        ) : null}
        <path d={area} fill={`url(#${gradientId})`} />
        <path
          d={line}
          fill="none"
          stroke="var(--color-role)"
          strokeWidth="2.25"
          strokeLinejoin="round"
          strokeLinecap="round"
          vectorEffect="non-scaling-stroke"
        />
      </svg>
      {/* End marker drawn in HTML so it stays round when the SVG stretches */}
      <div className="relative -mt-14 h-14" aria-hidden="true">
        <span
          className="absolute size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-card bg-role shadow-sm"
          style={{ left: `${(x(values.length - 1) / w) * 100}%`, top: `${(y(last) / h) * 100}%` }}
        />
      </div>
      <figcaption className="sr-only">
        {label}: {values.length} sessions, from {values[0]}° to {last}°
        {target ? `; prescribed target ${target}°` : ""}.
      </figcaption>
    </figure>
  );
}

/** Horizontal meter for a percentage (0–100), with the value always given as text. */
export function Meter({
  value,
  label,
  tone = "brand",
  className,
}: {
  value: number;
  label: string;
  tone?: "brand" | "warning" | "good";
  className?: string;
}) {
  const clamped = Math.max(0, Math.min(100, value));
  const fill = tone === "warning" ? "bg-warning" : tone === "good" ? "bg-success" : "bg-role";
  return (
    <div className={className}>
      <div
        className="h-2 overflow-hidden rounded-full bg-muted"
        role="meter"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={Math.round(clamped)}
      >
        <div className={cn("h-full rounded-full", fill)} style={{ width: `${clamped}%` }} />
      </div>
    </div>
  );
}

/** Stacked proportion bar with a text legend (never colour alone). */
export function SegmentBar({
  segments,
  label,
  className,
}: {
  segments: { label: string; value: number; className: string }[];
  label: string;
  className?: string;
}) {
  const total = segments.reduce((sum, s) => sum + s.value, 0);
  return (
    <div className={className}>
      <div
        className="flex h-2.5 gap-0.5 overflow-hidden rounded-full bg-muted"
        role="img"
        aria-label={`${label}: ${segments.map((s) => `${s.value} ${s.label.toLowerCase()}`).join(", ")}`}
      >
        {total
          ? segments
              .filter((s) => s.value > 0)
              .map((s) => (
                <span
                  key={s.label}
                  className={cn("h-full first:rounded-l-full last:rounded-r-full", s.className)}
                  style={{ width: `${(s.value / total) * 100}%` }}
                />
              ))
          : null}
      </div>
      <ul
        className="mt-2.5 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground"
        aria-hidden="true"
      >
        {segments.map((s) => (
          <li key={s.label} className="flex items-center gap-1.5">
            <span className={cn("size-2 rounded-full", s.className)} />
            <span className="tabular font-semibold text-heading">{s.value}</span>
            {s.label}
          </li>
        ))}
      </ul>
    </div>
  );
}
