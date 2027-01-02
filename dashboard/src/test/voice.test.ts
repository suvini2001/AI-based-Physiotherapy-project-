import { describe, expect, it } from "vitest";
import { POSE_WARNING, spoken } from "@/lib/voice";

describe("spoken feedback", () => {
  it("reads the server's advice as plain sentences", () => {
    expect(spoken("Moving too fast — slow down and control the movement (not counted)")).toBe(
      "Moving too fast, slow down and control the movement. Not counted.",
    );
    expect(spoken("Incomplete flexion — try to bend your elbow a little further")).toBe(
      "Incomplete flexion, try to bend your elbow a little further",
    );
    expect(spoken("Repetition 2. Trunk lean; Incomplete extension")).toBe(
      "Repetition 2. Trunk lean. Incomplete extension",
    );
    expect(spoken("Repetition 3. ")).toBe("Repetition 3.");
  });

  it("recognises the out-of-view warnings", () => {
    expect(
      POSE_WARNING.test("Pose not visible. Keep the selected arm and upper body in view."),
    ).toBe(true);
    expect(POSE_WARNING.test("Face the camera with shoulders and hips visible.")).toBe(true);
    expect(POSE_WARNING.test("Repetition counted.")).toBe(false);
  });
});
