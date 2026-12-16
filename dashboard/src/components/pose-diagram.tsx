import { cn } from "@/lib/utils";
import type { Exercise } from "@/api";

/*
 * Original exercise illustrations.
 *
 * - Elbow flexion is shown SIDE-ON: the upper arm stays still beside the body
 *   while the forearm bends upward from a straight starting position.
 * - Shoulder abduction is shown FACING THE VIEWER: the straight arm lifts out
 *   to the side from a resting position beside the body.
 *
 * The end position reflects the clinician-prescribed target when one is given;
 * the illustrations never suggest a different target.
 * Anatomical correctness should be confirmed by a physiotherapist before clinical use.
 */

const NAVY = "var(--navy)";
const FIGURE = "var(--color-card)";

function polar(cx: number, cy: number, length: number, degreesFromDown: number) {
  const radians = (degreesFromDown * Math.PI) / 180;
  // 0° points straight down; positive angles rotate toward the front / outward side.
  return { x: cx + Math.sin(radians) * length, y: cy + Math.cos(radians) * length };
}

/** A limb drawn as a navy outline with a light fill. */
function Limb({
  d,
  width = 18,
  color = FIGURE,
  outline = NAVY,
}: {
  d: string;
  width?: number;
  color?: string;
  outline?: string;
}) {
  return (
    <>
      <path
        d={d}
        fill="none"
        stroke={outline}
        strokeWidth={width + 6}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path
        d={d}
        fill="none"
        stroke={color}
        strokeWidth={width}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </>
  );
}

function MovementArc({
  cx,
  cy,
  r,
  from,
  to,
}: {
  cx: number;
  cy: number;
  r: number;
  from: number;
  to: number;
}) {
  const start = polar(cx, cy, r, from);
  const end = polar(cx, cy, r, to);
  const large = Math.abs(to - from) > 180 ? 1 : 0;
  // Arrowhead aligned with the direction of travel at the end of the arc.
  const tangent = ((to + 90) * Math.PI) / 180;
  const back = { x: end.x - Math.sin(tangent) * 9, y: end.y - Math.cos(tangent) * 9 };
  const normal = { x: Math.cos(tangent) * 6, y: -Math.sin(tangent) * 6 };
  return (
    <g>
      <path
        d={`M${start.x} ${start.y} A${r} ${r} 0 ${large} 0 ${end.x} ${end.y}`}
        fill="none"
        stroke="var(--color-role)"
        strokeWidth="3.5"
        strokeLinecap="round"
        strokeDasharray="1 8"
      />
      <path
        d={`M${back.x + normal.x} ${back.y + normal.y} L${end.x} ${end.y} L${back.x - normal.x} ${back.y - normal.y}`}
        fill="none"
        stroke="var(--color-role)"
        strokeWidth="3.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </g>
  );
}

export function PoseDiagram({
  exercise,
  target,
  className,
  labelled = true,
  background = true,
}: {
  exercise: Exercise;
  target?: number | undefined;
  className?: string;
  labelled?: boolean;
  background?: boolean;
}) {
  const sideOn = exercise === "elbow_flexion";
  const angle = Math.max(30, Math.min(160, target ?? (sideOn ? 120 : 90)));
  const label = sideOn
    ? `Side-on illustration of elbow flexion: the upper arm stays beside the body while the forearm bends upward${target ? ` towards the prescribed ${target}° target` : ""}.`
    : `Front-facing illustration of shoulder abduction: the straight arm lifts out to the side${target ? ` towards the prescribed ${target}° target` : ""}.`;

  return (
    <svg
      viewBox="0 0 260 260"
      className={cn("h-auto w-full", className)}
      role={labelled ? "img" : undefined}
      aria-label={labelled ? label : undefined}
      aria-hidden={!labelled || undefined}
    >
      {background ? <rect width="260" height="260" rx="28" fill="var(--color-role-soft)" /> : null}
      <ellipse cx="130" cy="236" rx="62" ry="7" fill={NAVY} opacity="0.08" />
      {sideOn ? (
        <ElbowFlexion angle={angle} target={target} />
      ) : (
        <ShoulderAbduction angle={angle} target={target} />
      )}
    </svg>
  );
}

function ElbowFlexion({ angle, target }: { angle: number; target?: number | undefined }) {
  const shoulder = { x: 122, y: 82 };
  const elbow = { x: 124, y: 140 };
  const start = polar(elbow.x, elbow.y, 54, 0);
  const end = polar(elbow.x, elbow.y, 54, angle);
  return (
    <g>
      {/* legs (side-on) */}
      <Limb d="M120 160 L116 228" width={20} />
      <Limb d="M114 228 L132 230" width={10} />
      {/* torso */}
      <rect
        x="101"
        y="74"
        width="40"
        height="92"
        rx="20"
        fill={FIGURE}
        stroke={NAVY}
        strokeWidth="3"
      />
      {/* head facing right */}
      <circle cx="124" cy="48" r="20" fill={FIGURE} stroke={NAVY} strokeWidth="3" />
      <path
        d="M142 46 l6 4 -6 2"
        fill="none"
        stroke={NAVY}
        strokeWidth="2.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      {/* starting position – straight arm */}
      <path
        d={`M${elbow.x} ${elbow.y} L${start.x} ${start.y}`}
        stroke="var(--color-role)"
        strokeOpacity="0.35"
        strokeWidth="14"
        strokeLinecap="round"
        strokeDasharray="2 7"
      />
      {/* upper arm stays still */}
      <Limb d={`M${shoulder.x} ${shoulder.y} L${elbow.x} ${elbow.y}`} width={16} />
      {/* moving forearm */}
      <Limb d={`M${elbow.x} ${elbow.y} L${end.x} ${end.y}`} width={16} color="var(--color-role)" />
      <circle cx={end.x} cy={end.y} r="9" fill="var(--color-role)" stroke={NAVY} strokeWidth="3" />
      <circle cx={elbow.x} cy={elbow.y} r="5" fill={NAVY} />
      <MovementArc cx={elbow.x} cy={elbow.y} r={74} from={12} to={angle - 6} />
      <text
        x="24"
        y="30"
        fill={NAVY}
        fontSize="14"
        fontWeight="600"
        fontFamily="Inter, system-ui, sans-serif"
      >
        Side-on view
      </text>
      {target ? (
        <text
          x="236"
          y="30"
          textAnchor="end"
          fill="var(--color-role)"
          fontSize="15"
          fontWeight="700"
          fontFamily="Inter, system-ui, sans-serif"
        >
          {target}°
        </text>
      ) : null}
    </g>
  );
}

function ShoulderAbduction({ angle, target }: { angle: number; target?: number | undefined }) {
  const shoulder = { x: 146, y: 88 };
  const end = polar(shoulder.x, shoulder.y, 92, angle);
  const rest = polar(shoulder.x, shoulder.y, 92, 8);
  return (
    <g>
      {/* legs */}
      <Limb d="M116 166 L110 228" width={18} />
      <Limb d="M136 166 L142 228" width={18} />
      {/* resting arm (other side) */}
      <Limb d="M106 88 L96 164" width={15} />
      {/* torso */}
      <rect
        x="104"
        y="76"
        width="44"
        height="96"
        rx="20"
        fill={FIGURE}
        stroke={NAVY}
        strokeWidth="3"
      />
      {/* head facing viewer */}
      <circle cx="126" cy="50" r="20" fill={FIGURE} stroke={NAVY} strokeWidth="3" />
      {/* starting position – arm by the side */}
      <path
        d={`M${shoulder.x} ${shoulder.y} L${rest.x} ${rest.y}`}
        stroke="var(--color-role)"
        strokeOpacity="0.35"
        strokeWidth="13"
        strokeLinecap="round"
        strokeDasharray="2 7"
      />
      {/* moving arm – straight, lifting out to the side */}
      <Limb
        d={`M${shoulder.x} ${shoulder.y} L${end.x} ${end.y}`}
        width={15}
        color="var(--color-role)"
      />
      <circle
        cx={end.x}
        cy={end.y}
        r="8.5"
        fill="var(--color-role)"
        stroke={NAVY}
        strokeWidth="3"
      />
      <circle cx={shoulder.x} cy={shoulder.y} r="5" fill={NAVY} />
      <MovementArc cx={shoulder.x} cy={shoulder.y} r={60} from={20} to={angle - 8} />
      <text
        x="24"
        y="30"
        fill={NAVY}
        fontSize="14"
        fontWeight="600"
        fontFamily="Inter, system-ui, sans-serif"
      >
        Facing the camera
      </text>
      {target ? (
        <text
          x="236"
          y="30"
          textAnchor="end"
          fill="var(--color-role)"
          fontSize="15"
          fontWeight="700"
          fontFamily="Inter, system-ui, sans-serif"
        >
          {target}°
        </text>
      ) : null}
    </g>
  );
}

export function CameraPlacementDiagram({ exercise }: { exercise: Exercise }) {
  const sideOn = exercise === "elbow_flexion";
  return (
    <svg
      viewBox="0 0 520 250"
      className="h-auto w-full"
      role="img"
      aria-label={
        sideOn
          ? "Camera placement: the camera is at shoulder height, two to three metres away, and you stand side-on to it with your whole upper body in view."
          : "Camera placement: the camera is at chest height, two to three metres away, and you face it directly."
      }
    >
      <rect width="520" height="250" rx="24" fill="var(--color-role-soft)" />
      <path d="M24 212 H496" stroke="var(--color-border)" strokeWidth="3" strokeLinecap="round" />
      {/* camera on a stand */}
      <path
        d="M86 212 L96 136 M106 212 L96 136"
        stroke={NAVY}
        strokeWidth="4"
        strokeLinecap="round"
      />
      <rect
        x="66"
        y={sideOn ? 92 : 106}
        width="60"
        height="44"
        rx="10"
        fill={FIGURE}
        stroke={NAVY}
        strokeWidth="3"
      />
      <circle cx="104" cy={sideOn ? 114 : 128} r="10" fill="var(--color-role)" />
      {/* line of sight */}
      <path
        d={`M128 ${sideOn ? 114 : 128} H330`}
        stroke="var(--color-role)"
        strokeWidth="3"
        strokeDasharray="2 9"
        strokeLinecap="round"
      />
      {/* distance */}
      <path
        d="M100 232 H360 M112 224 l-12 8 12 8 M348 224 l12 8 -12 8"
        fill="none"
        stroke={NAVY}
        strokeWidth="2.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <rect x="182" y="220" width="96" height="24" rx="12" fill={FIGURE} />
      <text
        x="230"
        y="237"
        textAnchor="middle"
        fill={NAVY}
        fontSize="14"
        fontWeight="600"
        fontFamily="Inter, system-ui, sans-serif"
      >
        2–3 metres
      </text>
      {/* person – the scene is viewed from the side of the room */}
      {sideOn ? (
        <g>
          {/* side-on to the camera: from this viewpoint we see the person's front */}
          <Limb d="M352 154 L348 206" width={16} />
          <Limb d="M372 154 L376 206" width={16} />
          <rect
            x="342"
            y="72"
            width="40"
            height="88"
            rx="18"
            fill={FIGURE}
            stroke={NAVY}
            strokeWidth="3"
          />
          <circle cx="362" cy="46" r="18" fill={FIGURE} stroke={NAVY} strokeWidth="3" />
          <Limb d="M378 84 L388 148" width={13} />
          <Limb d="M346 84 L336 148" width={13} />
        </g>
      ) : (
        <g>
          {/* facing the camera: from this viewpoint we see the person in profile */}
          <Limb d="M366 150 L362 206" width={18} />
          <rect
            x="348"
            y="70"
            width="36"
            height="86"
            rx="18"
            fill={FIGURE}
            stroke={NAVY}
            strokeWidth="3"
          />
          <circle cx="366" cy="46" r="18" fill={FIGURE} stroke={NAVY} strokeWidth="3" />
          <path
            d="M348 44 l-6 4 6 2"
            fill="none"
            stroke={NAVY}
            strokeWidth="2.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <Limb d="M366 82 L362 146" width={13} />
        </g>
      )}
      <text
        x="420"
        y="64"
        fill={NAVY}
        fontSize="15"
        fontWeight="700"
        fontFamily="Inter, system-ui, sans-serif"
      >
        {sideOn ? "Stand side-on" : "Face the camera"}
      </text>
      <text
        x="420"
        y="86"
        fill="var(--color-muted-foreground)"
        fontSize="13"
        fontFamily="Inter, system-ui, sans-serif"
      >
        {sideOn ? "Whole upper body" : "Both shoulders"}
      </text>
      <text
        x="420"
        y="104"
        fill="var(--color-muted-foreground)"
        fontSize="13"
        fontFamily="Inter, system-ui, sans-serif"
      >
        {sideOn ? "in view" : "and hips in view"}
      </text>
      <text
        x="40"
        y="40"
        fill={NAVY}
        fontSize="15"
        fontWeight="700"
        fontFamily="Inter, system-ui, sans-serif"
      >
        Camera
      </text>
      <text
        x="40"
        y="60"
        fill="var(--color-muted-foreground)"
        fontSize="13"
        fontFamily="Inter, system-ui, sans-serif"
      >
        {sideOn ? "At shoulder height" : "At chest height"}
      </text>
    </svg>
  );
}
