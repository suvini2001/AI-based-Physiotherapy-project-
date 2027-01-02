/** Server messages that mean the arm has dropped out of the camera view. */
export const POSE_WARNING = /^(Pose not visible|Face the camera)/;

/** Turns an on-screen feedback line into a sentence that reads out clearly. */
export function spoken(text: string): string {
  return text
    .replace(/\s*\(not counted\)/i, ". Not counted.")
    .replace(/\s+[—–-]\s+/g, ", ")
    .replace(/;\s*/g, ". ")
    .replace(/\s+/g, " ")
    .replace(/\.\s*\./g, ".")
    .trim();
}
