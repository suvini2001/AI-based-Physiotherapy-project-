import { createFileRoute } from "@tanstack/react-router";
import { PatientSettingsPage } from "@/pages/patient-more";
import { pageHead } from "@/lib/seo";
export const Route = createFileRoute("/patient/settings")({
  component: PatientSettingsPage,
  head: () =>
    pageHead("Settings", "Manage accessibility, language preferences, privacy, and demo data."),
});
