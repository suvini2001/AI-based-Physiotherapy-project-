import { createFileRoute } from "@tanstack/react-router";
import { PatientExercisePage } from "@/pages/patient-exercise";
import { pageHead } from "@/lib/seo";
export const Route = createFileRoute("/patient/exercise")({
  component: PatientExercisePage,
  head: () =>
    pageHead(
      "Live exercise",
      "Follow the ready, calibration, and counting phases with simulated movement guidance and safety controls.",
    ),
});
