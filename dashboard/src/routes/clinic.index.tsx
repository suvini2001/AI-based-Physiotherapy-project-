import { createFileRoute } from "@tanstack/react-router";
import { ClinicDashboardPage } from "@/pages/clinic-dashboard";
import { pageHead } from "@/lib/seo";
export const Route = createFileRoute("/clinic/")({
  component: ClinicDashboardPage,
  head: () =>
    pageHead(
      "Clinical overview",
      "Review attention flags, session activity, adherence, and pending coaching drafts.",
    ),
});
