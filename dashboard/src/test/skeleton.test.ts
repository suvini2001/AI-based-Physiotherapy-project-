/** Which joints and bones the live skeleton highlights for the selected arm. */
import { describe, expect, it } from "vitest";
import { isTrackedBone, sideFromJointIds, trackedJoints, UPPER_BONES } from "@/lib/skeleton";

const highlighted = (jointIds: number[], fallback: "left" | "right" | null = null) => {
  const { joints } = trackedJoints(jointIds, fallback);
  return UPPER_BONES.filter((bone) => isTrackedBone(bone, joints));
};

describe("sideFromJointIds", () => {
  it("reads the arm from the server's joint_ids", () => {
    expect(sideFromJointIds([12, 14, 16])).toBe("right"); // elbow flexion, right
    expect(sideFromJointIds([11, 13, 15])).toBe("left"); // elbow flexion, left
    expect(sideFromJointIds([24, 12, 14])).toBe("right"); // shoulder abduction, right
    expect(sideFromJointIds([23, 11, 13])).toBe("left"); // shoulder abduction, left
    expect(sideFromJointIds([])).toBeNull();
  });
});

describe("trackedJoints", () => {
  it("highlights only the selected arm for elbow flexion", () => {
    expect(highlighted([12, 14, 16])).toEqual([
      [12, 14],
      [14, 16],
    ]);
    expect(highlighted([11, 13, 15])).toEqual([
      [11, 13],
      [13, 15],
    ]);
  });

  it("highlights the whole arm and the measured torso line for shoulder abduction", () => {
    expect(highlighted([24, 12, 14])).toEqual([
      [12, 14],
      [14, 16],
      [12, 24],
    ]);
  });

  it("uses the chosen arm until the server sends joint_ids", () => {
    expect(trackedJoints([], "left").side).toBe("left");
    expect(highlighted([], "left")).toEqual([
      [11, 13],
      [13, 15],
    ]);
  });

  it("prefers the server's arm over the fallback", () => {
    expect(trackedJoints([12, 14, 16], "left").side).toBe("right");
  });
});
