import { createFileRoute } from "@tanstack/react-router";
import { PatientResetPasswordPage } from "@/pages/auth-pages";
import { pageHead } from "@/lib/seo";
export const Route = createFileRoute("/patient_/reset-password")({
  component: PatientResetPasswordPage,
  head: () => pageHead("Reset your password", "Choose a new password for your PhysioAI account."),
});
