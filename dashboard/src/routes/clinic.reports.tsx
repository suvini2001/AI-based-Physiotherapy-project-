import { createFileRoute } from "@tanstack/react-router";
import { ClinicReportsPage } from "@/pages/clinic-more";
import { pageHead } from "@/lib/seo";
export const Route = createFileRoute("/clinic/reports")({
  component: ClinicReportsPage,
  head: () =>
    pageHead(
      "Progress reports",
      "Create a printable patient movement report with measured trends and clinical notes.",
    ),
});
