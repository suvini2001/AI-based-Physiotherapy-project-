import { useId, type ReactNode } from "react";
import { Link } from "@tanstack/react-router";
import {
  AlertCircle,
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  CheckCircle2,
  Clock3,
  FlaskConical,
  Info,
  Minus,
  RefreshCw,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/* -------------------------------------------------------------------------
 * Brand
 * ---------------------------------------------------------------------- */

/** PhysioAI symbol: minimalist human movement and rehabilitation arc. */
export function LogoMark({ className }: { className?: string }) {
  // Unique per instance: a gradient defined inside a hidden (display:none) copy of the
  // logo cannot be referenced by a visible one, which made the mark disappear on mobile.
  const gradientId = `physioai-logo-grad-${useId().replace(/:/g, "")}`;
  return (
    <svg
      viewBox="0 0 48 48"
      className={cn("size-10 shrink-0", className)}
      aria-hidden="true"
      focusable="false"
    >
      <defs>
        <linearGradient
          id={gradientId}
          x1="6"
          y1="4"
          x2="44"
          y2="44"
          gradientUnits="userSpaceOnUse"
        >
          <stop offset="0" stopColor="var(--brand-blue)" />
          <stop offset="1" stopColor="var(--brand-blue-hover)" />
        </linearGradient>
      </defs>
      <rect width="48" height="48" rx="13" fill={`url(#${gradientId})`} />
      <circle cx="18.5" cy="12" r="4" fill="#fff" />
      <path
        d="M16.5 37.5L19.4 22.5L31.5 14"
        fill="none"
        stroke="#fff"
        strokeWidth="4.2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path
        d="M27.5 33.5C32.5 30.2 35.2 25.4 35.5 20.5"
        fill="none"
        stroke="#DCEBFA"
        strokeWidth="2.6"
        strokeLinecap="round"
        strokeDasharray="0.5 5.2"
      />
    </svg>
  );
}

export function Brand({
  compact = false,
  label,
  className,
}: {
  compact?: boolean;
  label?: string;
  className?: string;
}) {
  return (
    <span className={cn("inline-flex items-center gap-3", className)}>
      <LogoMark className="size-9" />
      {!compact ? (
        <span className="flex flex-col leading-none">
          <span className="text-[1.32rem] font-bold tracking-[-0.025em] text-heading">
            Physio<span className="text-role">AI</span>
          </span>
          {label ? (
            <span className="mt-1 text-xs font-medium text-muted-foreground">{label}</span>
          ) : null}
        </span>
      ) : null}
    </span>
  );
}

export const BRAND = {
  name: "PhysioAI",
  tagline: "Small steps. Meaningful progress.",
  statement:
    "Your physiotherapy journey, supported by technology and guided by your physiotherapist.",
  disclosure: "Research prototype — not a medical device.",
} as const;

export function PrototypeFooter({ className }: { className?: string }) {
  return (
    <footer
      className={cn(
        "no-print mx-auto w-full max-w-7xl px-5 py-6 text-center text-sm leading-6 text-muted-foreground",
        className,
      )}
    >
      <p>
        <span className="font-semibold text-foreground">PhysioAI</span> · {BRAND.disclosure}{" "}
        <span className="whitespace-nowrap">Demonstration data only.</span>
      </p>
    </footer>
  );
}

/* -------------------------------------------------------------------------
 * Page structure
 * ---------------------------------------------------------------------- */

export function PageHeader({
  eyebrow,
  title,
  description,
  action,
  className,
}: {
  eyebrow?: string;
  title: string;
  description?: string;
  action?: ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "mb-8 flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between",
        className,
      )}
    >
      <div className="min-w-0">
        {eyebrow ? <p className="mb-1.5 text-sm font-semibold text-role">{eyebrow}</p> : null}
        <h1 className="text-balance text-[1.75rem] font-bold tracking-tight text-heading sm:text-[2.125rem]">
          {title}
        </h1>
        {description ? (
          <p className="mt-2 max-w-2xl text-pretty text-base leading-7 text-muted-foreground">
            {description}
          </p>
        ) : null}
      </div>
      {action ? <div className="flex shrink-0 flex-wrap items-center gap-2.5">{action}</div> : null}
    </div>
  );
}

export function SectionTitle({
  id,
  icon,
  title,
  description,
  action,
}: {
  id?: string;
  icon?: ReactNode;
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0">
        <h2
          id={id}
          className="flex items-center gap-2.5 text-[1.375rem] font-semibold tracking-tight text-heading sm:text-[1.5rem]"
        >
          {icon ? (
            <span
              className="grid size-9 shrink-0 place-items-center rounded-xl bg-role-soft text-role [&_svg]:size-5"
              aria-hidden="true"
            >
              {icon}
            </span>
          ) : null}
          {title}
        </h2>
        {description ? (
          <p className="mt-1.5 text-sm leading-6 text-muted-foreground sm:text-[0.95rem]">
            {description}
          </p>
        ) : null}
      </div>
      {action}
    </div>
  );
}

export function BackLink({
  to,
  params,
  children,
}: {
  to: string;
  params?: Record<string, string>;
  children: ReactNode;
}) {
  return (
    <Link
      to={to as never}
      params={params as never}
      className="mb-4 inline-flex min-h-12 items-center gap-2 rounded-lg px-2 -ml-2 text-sm font-semibold text-muted-foreground transition-colors hover:bg-role-soft hover:text-role-soft-foreground"
    >
      <span aria-hidden="true">←</span>
      {children}
    </Link>
  );
}

/* -------------------------------------------------------------------------
 * Loading, empty and error states
 * ---------------------------------------------------------------------- */

export function LoadingSkeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div className="space-y-5" role="status" aria-live="polite" aria-label="Loading content">
      <div className="skeleton h-8 w-2/3 max-w-sm" />
      <div className="skeleton h-4 w-1/2 max-w-xs" />
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {Array.from({ length: rows }, (_, index) => (
          <div key={index} className="skeleton h-32 rounded-2xl" />
        ))}
      </div>
      <span className="sr-only">Loading…</span>
    </div>
  );
}

export function ErrorState({ message, retry }: { message: string; retry: () => void }) {
  return (
    <div
      className="card-surface flex min-h-56 flex-col items-center justify-center p-8 text-center"
      role="alert"
    >
      <span className="grid size-12 place-items-center rounded-full bg-danger-soft text-danger">
        <AlertCircle className="size-6" aria-hidden="true" />
      </span>
      <h2 className="mt-4 text-lg font-semibold">We couldn’t load this information</h2>
      <p className="mt-2 max-w-md text-sm leading-6 text-muted-foreground">{message}</p>
      <p className="mt-1 max-w-md text-sm leading-6 text-muted-foreground">
        Check your connection, then try again. Nothing you saved has been lost.
      </p>
      <Button variant="outline" className="mt-5" onClick={retry}>
        <RefreshCw aria-hidden="true" />
        Try again
      </Button>
    </div>
  );
}

export function EmptyState({
  title,
  message,
  action,
  icon,
}: {
  title: string;
  message: string;
  action?: ReactNode;
  icon?: ReactNode;
}) {
  return (
    <div className="card-surface flex min-h-48 flex-col items-center justify-center border-dashed bg-surface-soft p-8 text-center shadow-none">
      <span
        className="grid size-12 place-items-center rounded-full bg-role-soft text-role [&_svg]:size-6"
        aria-hidden="true"
      >
        {icon ?? <Info />}
      </span>
      <h2 className="mt-4 text-lg font-semibold">{title}</h2>
      <p className="mt-2 max-w-md text-pretty text-sm leading-6 text-muted-foreground">{message}</p>
      {action ? <div className="mt-5">{action}</div> : null}
    </div>
  );
}

export function QueryState<T>({
  query,
  isEmpty,
  empty,
  loading,
  children,
}: {
  query: { data: T | null; loading: boolean; error: string | null; retry: () => void };
  isEmpty?: (data: T) => boolean;
  empty?: ReactNode;
  loading?: ReactNode;
  children: (data: T) => ReactNode;
}) {
  if (query.loading && query.data === null) return <>{loading ?? <LoadingSkeleton />}</>;
  if (query.error) return <ErrorState message={query.error} retry={query.retry} />;
  if (query.data === null)
    return (
      <EmptyState
        title="Nothing to show yet"
        message="Information will appear here when it is available."
      />
    );
  if (isEmpty?.(query.data))
    return (
      <>
        {empty ?? (
          <EmptyState
            title="Nothing here yet"
            message="New information will appear here when it is available."
          />
        )}
      </>
    );
  return <>{children(query.data)}</>;
}

/* -------------------------------------------------------------------------
 * Status
 * ---------------------------------------------------------------------- */

export type StatusTone = "good" | "warning" | "danger" | "neutral" | "info" | "brand";
const toneStyles: Record<StatusTone, string> = {
  good: "bg-success-soft text-success ring-success/20",
  warning: "bg-warning-soft text-warning ring-warning/25",
  danger: "bg-danger-soft text-danger ring-danger/20",
  neutral: "bg-muted text-muted-foreground ring-border",
  info: "bg-info-soft text-info ring-info/20",
  brand: "bg-role-soft text-role-soft-foreground ring-role/15",
};
const toneIcons = {
  good: CheckCircle2,
  warning: AlertTriangle,
  danger: AlertCircle,
  neutral: Minus,
  info: Info,
  brand: Info,
};

export function StatusBadge({
  tone = "neutral",
  label,
  className,
  icon,
}: {
  tone?: StatusTone;
  label: string;
  className?: string;
  icon?: ReactNode;
}) {
  const Icon = toneIcons[tone];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1 text-[0.8125rem] font-medium ring-1 ring-inset",
        toneStyles[tone],
        className,
      )}
    >
      {icon ?? <Icon className="size-3.5 shrink-0" aria-hidden="true" />}
      {label}
    </span>
  );
}

type Trend = "improving" | "stable" | "declining" | "insufficient_history";

export function TrendBadge({
  trend,
  audience = "clinic",
}: {
  trend: Trend;
  audience?: "clinic" | "patient";
}) {
  if (audience === "patient") {
    if (trend === "improving")
      return (
        <StatusBadge
          tone="brand"
          label="Range is increasing"
          icon={<ArrowUpRight className="size-3.5" aria-hidden="true" />}
        />
      );
    if (trend === "declining")
      return (
        <StatusBadge
          tone="neutral"
          label="Range is lower recently"
          icon={<ArrowDownRight className="size-3.5" aria-hidden="true" />}
        />
      );
    if (trend === "stable") return <StatusBadge tone="neutral" label="Range is steady" />;
    return (
      <StatusBadge
        tone="neutral"
        label="More sessions needed"
        icon={<Clock3 className="size-3.5" aria-hidden="true" />}
      />
    );
  }
  if (trend === "improving")
    return (
      <StatusBadge
        tone="good"
        label="Improving"
        icon={<ArrowUpRight className="size-3.5" aria-hidden="true" />}
      />
    );
  if (trend === "declining")
    return (
      <StatusBadge
        tone="danger"
        label="Declining"
        icon={<ArrowDownRight className="size-3.5" aria-hidden="true" />}
      />
    );
  if (trend === "stable") return <StatusBadge tone="neutral" label="Steady" />;
  return (
    <StatusBadge
      tone="neutral"
      label="Insufficient history"
      icon={<Clock3 className="size-3.5" aria-hidden="true" />}
    />
  );
}

export function QualityLabel({ score }: { score: number }) {
  return score >= 82 ? (
    <StatusBadge tone="good" label={`Good · ${score}%`} />
  ) : score >= 68 ? (
    <StatusBadge tone="warning" label={`Fair · ${score}%`} />
  ) : (
    <StatusBadge tone="danger" label={`Needs attention · ${score}%`} />
  );
}

export function MetricCard({
  label,
  value,
  detail,
  icon,
  trend,
  visual,
  badge,
  className,
  size = "default",
  variant = "default",
}: {
  label: string;
  value: string | number;
  detail?: ReactNode;
  icon?: ReactNode;
  trend?: ReactNode;
  /** Miniature visualisation shown at the foot of the card (variant "visual"). */
  visual?: ReactNode;
  /** Small status element shown at the top right (variant "visual"). */
  badge?: ReactNode;
  className?: string;
  size?: "default" | "compact";
  /** "visual": dashboard layout with icon tile, large value and a mini chart. */
  variant?: "default" | "visual";
}) {
  if (variant === "visual") {
    return (
      <div className={cn("card-surface print-card flex flex-col p-5 sm:p-6", className)}>
        <div className="flex items-start gap-3.5">
          {icon ? (
            <span className="icon-tile" aria-hidden="true">
              {icon}
            </span>
          ) : null}
          <div className="min-w-0 flex-1">
            <p className="text-sm font-semibold leading-5 text-muted-foreground">{label}</p>
            <p className="tabular mt-1 whitespace-nowrap text-[2rem] font-bold leading-none tracking-tight text-heading sm:text-[2.25rem]">
              {value}
            </p>
          </div>
          {badge ? <div className="shrink-0">{badge}</div> : null}
        </div>
        {detail ? <p className="mt-3 text-sm leading-6 text-muted-foreground">{detail}</p> : null}
        {trend ? <div className="mt-2">{trend}</div> : null}
        {visual ? <div className="mt-auto pt-4">{visual}</div> : null}
      </div>
    );
  }
  return (
    <div
      className={cn(
        "card-surface print-card flex flex-col justify-between",
        size === "compact" ? "p-4 sm:p-5" : "p-5 sm:p-6",
        className,
      )}
    >
      <div className="flex items-start justify-between gap-3">
        <p className="text-sm font-semibold text-muted-foreground">{label}</p>
        {icon ? (
          <span
            className={cn(
              "grid shrink-0 place-items-center rounded-xl bg-role-soft text-role",
              size === "compact" ? "size-9 [&_svg]:size-[1.1rem]" : "size-11 [&_svg]:size-5",
            )}
            aria-hidden="true"
          >
            {icon}
          </span>
        ) : null}
      </div>
      <div className={cn(size === "compact" ? "mt-2" : "mt-3")}>
        <p
          className={cn(
            "tabular font-bold tracking-tight text-heading",
            size === "compact"
              ? "text-[1.75rem] leading-tight"
              : "text-[2rem] leading-tight sm:text-[2.25rem]",
          )}
        >
          {value}
        </p>
        {trend ? <div className="mt-2">{trend}</div> : null}
      </div>
      {detail ? <p className="mt-2 text-sm leading-6 text-muted-foreground">{detail}</p> : null}
    </div>
  );
}

export function Toggle({
  checked,
  onChange,
  label,
  description,
}: {
  checked: boolean;
  onChange: (checked: boolean) => void;
  label: string;
  description?: string;
}) {
  return (
    <label className="flex min-h-16 cursor-pointer items-center justify-between gap-5 py-3">
      <span className="min-w-0">
        <span className="block font-medium">{label}</span>
        {description ? (
          <span className="mt-0.5 block text-sm leading-6 text-muted-foreground">
            {description}
          </span>
        ) : null}
      </span>
      <input
        type="checkbox"
        role="switch"
        checked={checked}
        onChange={(event) => onChange(event.target.checked)}
        className="peer sr-only"
      />
      <span
        className="relative h-8 w-[3.25rem] shrink-0 rounded-full bg-input/70 transition-colors duration-200 peer-checked:bg-role peer-focus-visible:outline-3 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-ring after:absolute after:left-1 after:top-1 after:size-6 after:rounded-full after:bg-white after:shadow-sm after:transition-transform after:duration-200 peer-checked:after:translate-x-5"
        aria-hidden="true"
      />
      <span className="sr-only">{checked ? "On" : "Off"}</span>
    </label>
  );
}

export function InlineNotice({
  tone = "info",
  children,
  className,
  title,
}: {
  tone?: StatusTone;
  children: ReactNode;
  className?: string;
  title?: string;
}) {
  const Icon = toneIcons[tone];
  const surfaces: Record<StatusTone, string> = {
    good: "bg-success-soft text-foreground border-success/25 [&_.notice-icon]:text-success",
    warning: "bg-warning-soft text-foreground border-warning/30 [&_.notice-icon]:text-warning",
    danger: "bg-danger-soft text-foreground border-danger/25 [&_.notice-icon]:text-danger",
    neutral: "bg-muted text-foreground border-border [&_.notice-icon]:text-muted-foreground",
    info: "bg-info-soft text-foreground border-info/15 [&_.notice-icon]:text-info",
    brand: "bg-role-soft text-foreground border-role/15 [&_.notice-icon]:text-role",
  };
  return (
    <div
      className={cn(
        "flex items-start gap-3 rounded-xl border p-4 text-sm leading-6",
        surfaces[tone],
        className,
      )}
      role={tone === "danger" ? "alert" : "note"}
    >
      <Icon className="notice-icon mt-0.5 size-5 shrink-0" aria-hidden="true" />
      <div className="min-w-0">
        {title ? <p className="font-semibold">{title}</p> : null}
        <div>{children}</div>
      </div>
    </div>
  );
}

/** Marks content generated by the prototype's simulation, never hidden. */
export function DemoLabel({
  label = "Simulated data",
  className,
}: {
  label?: string;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border border-dashed border-input bg-card px-2.5 py-1 text-[0.8125rem] font-medium text-muted-foreground",
        className,
      )}
    >
      <FlaskConical className="size-3.5" aria-hidden="true" />
      {label}
    </span>
  );
}

/** Numbered horizontal step indicator (desktop) + compact step bar (mobile). */
export function StepIndicator({ steps, current }: { steps: string[]; current: number }) {
  return (
    <div className="mb-7 card-surface p-4 sm:p-5">
      <div className="flex items-center justify-between gap-3 sm:hidden">
        <p className="text-sm font-semibold text-role" aria-live="polite">
          Step {current} of {steps.length}
        </p>
        <p className="text-sm font-semibold text-heading">{steps[current - 1]}</p>
      </div>
      <div className="mt-2.5 flex gap-2 sm:hidden" aria-hidden="true">
        {steps.map((label, index) => (
          <span
            key={label}
            className={cn(
              "h-2 flex-1 rounded-full transition-colors duration-200",
              index + 1 <= current ? "bg-role" : "bg-muted",
            )}
          />
        ))}
      </div>
      <ol
        className="hidden sm:grid sm:gap-4"
        style={{ gridTemplateColumns: `repeat(${steps.length}, minmax(0, 1fr))` }}
        aria-label="Setup progress"
      >
        {steps.map((label, index) => {
          const stepNumber = index + 1;
          const state = stepNumber < current ? "done" : stepNumber === current ? "current" : "todo";
          return (
            <li
              key={label}
              aria-current={state === "current" ? "step" : undefined}
              className="relative flex items-center gap-3"
            >
              <span
                className={cn(
                  "grid size-9 shrink-0 place-items-center rounded-full text-sm font-bold transition-colors duration-200",
                  state === "done"
                    ? "bg-success text-white"
                    : state === "current"
                      ? "bg-role text-role-foreground shadow-[0_2px_8px_rgb(37_99_184_/_0.25)]"
                      : "bg-muted text-muted-foreground",
                )}
                aria-hidden="true"
              >
                {state === "done" ? <CheckCircle2 className="size-4.5" /> : stepNumber}
              </span>
              <div className="min-w-0 flex-1">
                <p className="text-xs font-medium text-muted-foreground">Step {stepNumber}</p>
                <p
                  className={cn(
                    "truncate text-sm",
                    state === "current"
                      ? "font-semibold text-heading"
                      : "font-medium text-muted-foreground",
                  )}
                >
                  {state === "done" ? <span className="sr-only">Completed: </span> : null}
                  {label}
                </p>
              </div>
              {index < steps.length - 1 ? (
                <span
                  className={cn(
                    "hidden h-0.5 w-6 shrink-0 rounded-full md:block",
                    stepNumber < current ? "bg-success/60" : "bg-border",
                  )}
                  aria-hidden="true"
                />
              ) : null}
            </li>
          );
        })}
      </ol>
    </div>
  );
}

export function initials(name: string) {
  return name
    .replace(/^Dr\.?\s+/i, "")
    .split(" ")
    .map((part) => part[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();
}

export function Avatar({
  name,
  tone = "brand",
  className,
}: {
  name: string;
  tone?: "brand" | "warning" | "danger" | "neutral";
  className?: string;
}) {
  const tones = {
    brand: "bg-role-soft text-role-soft-foreground",
    warning: "bg-warning-soft text-warning",
    danger: "bg-danger-soft text-danger",
    neutral: "bg-muted text-muted-foreground",
  };
  return (
    <span
      className={cn(
        "grid size-10 shrink-0 place-items-center rounded-full text-sm font-semibold",
        tones[tone],
        className,
      )}
      aria-hidden="true"
    >
      {initials(name)}
    </span>
  );
}

export const formatDate = (
  iso: string,
  options: Intl.DateTimeFormatOptions = { day: "numeric", month: "short", year: "numeric" },
) => new Date(iso).toLocaleDateString("en-GB", options);
