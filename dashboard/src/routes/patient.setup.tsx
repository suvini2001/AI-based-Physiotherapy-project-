import { createFileRoute } from "@tanstack/react-router";
import { PatientSetupPage } from "@/pages/patient-setup";
import { pageHead } from "@/lib/seo";
export const Route = createFileRoute("/patient/setup")({
  component: PatientSetupPage,
  head: () =>
    pageHead(
      "Exercise setup",
      "Check camera privacy, placement, body position, and readiness before a PhysioAI exercise.",
    ),
});
