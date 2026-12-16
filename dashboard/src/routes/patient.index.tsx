import { createFileRoute } from "@tanstack/react-router";
import { PatientHomePage } from "@/pages/patient-home";
import { pageHead } from "@/lib/seo";
export const Route = createFileRoute("/patient/")({
  component: PatientHomePage,
  head: () =>
    pageHead(
      "Patient home",
      "See today’s prescribed exercise, your progress, and the latest message from your physiotherapist.",
    ),
});
