import { createFileRoute } from "@tanstack/react-router";
import { PatientMessagesPage } from "@/pages/patient-more";
import { pageHead } from "@/lib/seo";
export const Route = createFileRoute("/patient/messages")({
  component: PatientMessagesPage,
  head: () => pageHead("Messages", "Read guidance your physiotherapist has reviewed and approved."),
});
