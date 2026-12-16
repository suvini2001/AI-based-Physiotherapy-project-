/**
 * The prescribed range shaded on the chart. Elbow flexion bends DOWN from the
 * straight-arm angle; shoulder abduction lifts UP from the resting angle. The
 * start angle is the patient's own: the largest (elbow) or smallest (shoulder)
 * angle seen so far, so the band moves with each patient.
 */
export function targetBand(exercise, targetRom, angles) {
  if (!targetRom || !angles.length) return null;
  if (exercise === "shoulder_abduction") {
    const rest = Math.min(...angles);
    return { y1: rest, y2: Math.min(180, rest + targetRom), goal: Math.min(180, rest + targetRom) };
  }
  const straight = Math.max(...angles);
  return {
    y1: Math.max(0, straight - targetRom),
    y2: straight,
    goal: Math.max(0, straight - targetRom),
  };
}
