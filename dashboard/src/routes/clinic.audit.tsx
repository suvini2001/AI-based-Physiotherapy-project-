import { createFileRoute } from "@tanstack/react-router";
import { ClinicAuditPage } from "@/pages/clinic-more";
import { pageHead } from "@/lib/seo";
export const Route = createFileRoute("/clinic/audit")({
  component: ClinicAuditPage,
  head: () =>
    pageHead(
      "Audit log",
      "Search and export the record of clinician views, approvals, and changes.",
    ),
});
