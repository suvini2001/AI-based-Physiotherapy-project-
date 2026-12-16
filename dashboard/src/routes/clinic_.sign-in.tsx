import { createFileRoute } from "@tanstack/react-router";
import { ClinicSignInPage } from "@/pages/auth-pages";
import { pageHead } from "@/lib/seo";
export const Route = createFileRoute("/clinic_/sign-in")({
  component: ClinicSignInPage,
  head: () =>
    pageHead(
      "Physiotherapist sign in",
      "Sign in to the PhysioAI clinician portal to review patients and coaching drafts.",
    ),
});
