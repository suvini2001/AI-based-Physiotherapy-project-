import { describe, expect, it } from "vitest";
import type { Session } from "@/api/types";
import { isPendingReview, reviewStateOf } from "@/lib/review-state";

const session = (over: Partial<Session> = {}): Session => ({
  id: "1",
  patientId: "7",
  exercise: "elbow_flexion",
  date: "2027-01-02",
  totalReps: 10,
  meanRom: 100,
  meanQuality: 80,
  reps: [],
  insights: {
    sessionId: "1",
    assessment: { qualityBand: "fair", summary: "" },
    progress: { trend: "insufficient_history", summary: "" },
    review: { needsPhysioAttention: false, flags: [] },
    coaching: { patientMessage: "", cueIds: [], status: "pending_review" },
    agentTrace: [],
  },
  ...over,
});

describe("review queue", () => {
  it("keeps only sessions the clinician has not handled", () => {
    expect(isPendingReview(session({ reviewState: "pending" }))).toBe(true);
    expect(isPendingReview(session({ reviewState: "feedback_sent" }))).toBe(false);
    expect(isPendingReview(session({ reviewState: "approved" }))).toBe(false);
    expect(isPendingReview(session({ reviewState: "escalated" }))).toBe(false);
    expect(isPendingReview(session({ reviewState: "rejected" }))).toBe(false);
  });

  it("falls back to the AI draft status when the server sends no state", () => {
    expect(reviewStateOf(session())).toBe("pending");
  });
});
