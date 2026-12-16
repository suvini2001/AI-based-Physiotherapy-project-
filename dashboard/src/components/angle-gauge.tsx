import { Target } from "lucide-react";

/**
 * Semicircular gauge (0–180°) showing the current measured angle and the
 * prescribed target zone. Values are always also given as text.
 */
export function AngleGauge({
  angle,
  target,
  showValue = true,
}: {
  angle: number;
  target: number;
  showValue?: boolean;
}) {
  const clamp = (value: number) => Math.max(0, Math.min(180, value));
  const point = (deg: number, r = 80) => {
    const radians = ((180 - clamp(deg)) * Math.PI) / 180;
    return { x: 100 + Math.cos(radians) * r, y: 100 - Math.sin(radians) * r };
  };
  const arc = (from: number, to: number, r = 80) => {
    const a = point(from, r);
    const b = point(to, r);
    return `M${a.x} ${a.y} A${r} ${r} 0 0 1 ${b.x} ${b.y}`;
  };
  const needle = point(angle, 66);
  // A prescription may have no target angle (stored as 0): then there is no zone.
  const hasTarget = target > 0;
  const inZone = hasTarget && angle >= target - 10;
  return (
    <div>
      <svg
        viewBox="0 0 200 112"
        className="mx-auto w-full max-w-60"
        role="img"
        aria-label={`Current angle ${angle} degrees. ${hasTarget ? `Target ${target} degrees.` : "No target angle set."}`}
      >
        <path
          d={arc(0, 180)}
          fill="none"
          stroke="var(--color-muted)"
          strokeWidth="14"
          strokeLinecap="round"
        />
        <path
          d={arc(0, clamp(angle))}
          fill="none"
          stroke="var(--color-role)"
          strokeOpacity="0.28"
          strokeWidth="14"
          strokeLinecap="round"
        />
        {hasTarget ? (
          <path
            d={arc(clamp(target - 10), clamp(target))}
            fill="none"
            stroke="var(--color-role)"
            strokeWidth="14"
          />
        ) : null}
        <line
          x1="100"
          y1="100"
          x2={needle.x}
          y2={needle.y}
          stroke="var(--navy)"
          strokeWidth="4.5"
          strokeLinecap="round"
        />
        <circle cx="100" cy="100" r="7" fill="var(--navy)" />
        <text
          x="16"
          y="111"
          fontSize="10"
          fill="var(--color-muted-foreground)"
          fontFamily="Inter, sans-serif"
        >
          0°
        </text>
        <text
          x="184"
          y="111"
          fontSize="10"
          textAnchor="end"
          fill="var(--color-muted-foreground)"
          fontFamily="Inter, sans-serif"
        >
          180°
        </text>
      </svg>
      {showValue ? (
        <p className="tabular mt-1 text-center text-3xl font-semibold">{angle}°</p>
      ) : null}
      <p className="mt-1 flex items-center justify-center gap-1.5 text-sm text-muted-foreground">
        <Target className="size-4" aria-hidden="true" />
        {hasTarget ? (
          <>
            Target zone {target - 10}°–{target}°{" "}
            {inZone ? <span className="font-medium text-role">· reached</span> : null}
          </>
        ) : (
          "No target angle set"
        )}
      </p>
    </div>
  );
}
