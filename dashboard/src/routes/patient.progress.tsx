import { createFileRoute } from "@tanstack/react-router";
import { PatientProgressPage } from "@/pages/patient-more";
import { pageHead } from "@/lib/seo";
export const Route = createFileRoute("/patient/progress")({
  component: PatientProgressPage,
  head: () =>
    pageHead(
      "My progress",
      "Review measured movement trends, repetition counts, and exercise days.",
    ),
});
