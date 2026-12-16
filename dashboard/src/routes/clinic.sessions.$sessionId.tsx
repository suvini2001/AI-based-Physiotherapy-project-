import { createFileRoute } from "@tanstack/react-router";
import { ClinicSessionReview } from "@/pages/clinic-review";
import { pageHead } from "@/lib/seo";
export const Route = createFileRoute("/clinic/sessions/$sessionId")({
  component: SessionReviewRoute,
  head: () =>
    pageHead(
      "Session review",
      "Review repetition detail and AI insights, then approve, edit, reject, or escalate coaching.",
    ),
});
function SessionReviewRoute() {
  const { sessionId } = Route.useParams();
  return <ClinicSessionReview sessionId={sessionId} />;
}
