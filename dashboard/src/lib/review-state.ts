import type { Session } from "@/api/types";

export type ReviewState = NonNullable<Session["reviewState"]>;

/** What the clinician has done with a session. Older servers send no state: fall back
 * to the AI draft's status. */
export function reviewStateOf(s: Session): ReviewState {
  if (s.reviewState) return s.reviewState;
  const status = s.insights.coaching.status;
  return status === "approved" ? "approved" : status === "rejected" ? "rejected" : "pending";
}

/** Still waiting for the clinician: no approval, no own feedback, no escalation. */
export const isPendingReview = (s: Session): boolean => reviewStateOf(s) === "pending";

export const REVIEW_LABELS: Record<
  ReviewState,
  { label: string; tone: "good" | "neutral" | "warning" | "danger" }
> = {
  pending: { label: "Pending review", tone: "warning" },
  approved: { label: "Approved", tone: "good" },
  feedback_sent: { label: "Feedback sent", tone: "good" },
  rejected: { label: "Draft rejected", tone: "neutral" },
  escalated: { label: "Escalated", tone: "danger" },
};
