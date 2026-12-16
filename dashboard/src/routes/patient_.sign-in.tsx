import { createFileRoute } from "@tanstack/react-router";
import { PatientSignInPage } from "@/pages/auth-pages";
import { pageHead } from "@/lib/seo";
export const Route = createFileRoute("/patient_/sign-in")({
  component: PatientSignInPage,
  head: () =>
    pageHead("Patient sign in", "Sign in or register for the PhysioAI patient portal demo."),
});
