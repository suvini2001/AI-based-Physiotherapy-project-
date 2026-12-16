/**
 * Upper-body skeleton helpers shared by the patient live overlay and the
 * clinician live monitor. Indices are MediaPipe Pose landmarks, named from the
 * patient's point of view (12/14/16 is the patient's right arm).
 */

export type ArmSide = "left" | "right";
export type Bone = [number, number];

/** Upper-body bones drawn on the skeleton. */
export const UPPER_BONES: Bone[] = [
  [11, 12],
  [11, 13],
  [13, 15],
  [12, 14],
  [14, 16],
  [11, 23],
  [12, 24],
  [23, 24],
];

/** Shoulder, elbow and wrist of each arm. */
export const ARM_JOINTS: Record<ArmSide, [number, number, number]> = {
  left: [11, 13, 15],
  right: [12, 14, 16],
};

const LEFT = new Set([11, 13, 15, 23]);
const RIGHT = new Set([12, 14, 16, 24]);

/**
 * Which arm the server is measuring, read from its `joint_ids`
 * (elbow flexion: shoulder-elbow-wrist; shoulder abduction: hip-shoulder-elbow).
 */
export function sideFromJointIds(jointIds: readonly number[]): ArmSide | null {
  const left = jointIds.filter((i) => LEFT.has(i)).length;
  const right = jointIds.filter((i) => RIGHT.has(i)).length;
  if (left === right) return null;
  return right > left ? "right" : "left";
}

/**
 * Joints to highlight: the whole selected arm plus the measured joints (so the
 * hip-shoulder line lights up for shoulder abduction). The server's joint_ids
 * win; `fallback` is used until the first frame arrives.
 */
export function trackedJoints(
  jointIds: readonly number[],
  fallback: ArmSide | null = null,
): { side: ArmSide | null; joints: Set<number> } {
  const side = sideFromJointIds(jointIds) ?? fallback;
  const joints = new Set<number>(jointIds);
  if (side) for (const i of ARM_JOINTS[side]) joints.add(i);
  return { side, joints };
}

export function isTrackedBone([a, b]: Bone, joints: Set<number>): boolean {
  return joints.has(a) && joints.has(b);
}

export function armLabel(side: ArmSide): string {
  return side === "right" ? "Right arm" : "Left arm";
}

/**
 * Colour of the selected arm on the camera overlay. Fixed rather than themed
 * because it sits on live video; it is the same light blue as the desktop
 * overlay's tracked arm (vision/overlay.py ACCENT).
 */
export const TRACKED_ARM_COLOUR = "#46c8ff";
const ARM_EDGE = "rgba(11, 22, 38, 0.8)";
const BODY = "rgba(241, 245, 249, 0.75)";
const BODY_EDGE = "rgba(11, 22, 38, 0.35)";
const LABEL_TEXT = "#0b1626";

type Point = { x: number; y: number };

/**
 * Draw the skeleton on a camera overlay: the rest of the body thin and pale,
 * the selected arm thick, bright and outlined (visible on light or dark
 * backgrounds), with its name next to the elbow.
 */
export function drawTrackedSkeleton(
  ctx: CanvasRenderingContext2D,
  at: Map<number, Point>,
  joints: Set<number>,
  side: ArmSide | null,
  size: { width: number; height: number },
) {
  const stroke = (bones: Bone[], colour: string, lineWidth: number) => {
    ctx.strokeStyle = colour;
    ctx.lineWidth = lineWidth;
    ctx.beginPath();
    for (const [a, b] of bones) {
      const p = at.get(a);
      const q = at.get(b);
      if (!p || !q) continue;
      ctx.moveTo(p.x, p.y);
      ctx.lineTo(q.x, q.y);
    }
    ctx.stroke();
  };
  const dot = (p: Point, radius: number, fill: string, edge?: string) => {
    ctx.beginPath();
    ctx.arc(p.x, p.y, radius, 0, Math.PI * 2);
    ctx.fillStyle = fill;
    ctx.fill();
    if (edge) {
      ctx.strokeStyle = edge;
      ctx.lineWidth = 2.5;
      ctx.stroke();
    }
  };

  ctx.save();
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  const arm = UPPER_BONES.filter((bone) => isTrackedBone(bone, joints));
  const rest = UPPER_BONES.filter((bone) => !isTrackedBone(bone, joints));

  // The rest of the body recedes.
  stroke(rest, BODY_EDGE, 6);
  stroke(rest, BODY, 3);
  for (const [index, p] of at) if (!joints.has(index)) dot(p, 3.5, BODY);

  // The selected arm stands out.
  stroke(arm, ARM_EDGE, 13);
  stroke(arm, TRACKED_ARM_COLOUR, 8);
  for (const index of joints) {
    const p = at.get(index);
    if (p) dot(p, 7.5, TRACKED_ARM_COLOUR, ARM_EDGE);
  }

  // Name the arm beside its elbow (or shoulder), on the outer side of the body,
  // just below the joint so it stays clear of the arm in both exercises.
  const anchor = side ? (at.get(ARM_JOINTS[side][1]) ?? at.get(ARM_JOINTS[side][0])) : undefined;
  if (side && anchor) {
    const l = at.get(11);
    const r = at.get(12);
    const middle = l && r ? (l.x + r.x) / 2 : size.width / 2;
    const outward = anchor.x >= middle ? 1 : -1;
    const text = armLabel(side);
    ctx.font = '600 13px "Inter Variable", Inter, system-ui, sans-serif';
    const w = ctx.measureText(text).width + 18;
    const h = 24;
    const near = anchor.x + outward * 18;
    const x = Math.min(Math.max(outward > 0 ? near : near - w, 4), size.width - w - 4);
    const y = Math.min(Math.max(anchor.y + 6, 4), size.height - h - 4);
    ctx.beginPath();
    if (typeof ctx.roundRect === "function") ctx.roundRect(x, y, w, h, h / 2);
    else ctx.rect(x, y, w, h);
    ctx.fillStyle = TRACKED_ARM_COLOUR;
    ctx.fill();
    ctx.strokeStyle = ARM_EDGE;
    ctx.lineWidth = 1.5;
    ctx.stroke();
    ctx.fillStyle = LABEL_TEXT;
    ctx.textBaseline = "middle";
    ctx.fillText(text, x + 9, y + h / 2 + 0.5);
  }
  ctx.restore();
}
