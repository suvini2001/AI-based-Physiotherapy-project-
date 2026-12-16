import { createFileRoute } from "@tanstack/react-router";
import { PatientResultsPage } from "@/pages/patient-results";
import { pageHead } from "@/lib/seo";
export const Route = createFileRoute("/patient/results")({
  component: PatientResultsPage,
  head: () =>
    pageHead(
      "Session summary",
      "Review repetition, range, and movement quality results before saving or discarding the session.",
    ),
});
