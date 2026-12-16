import { createFileRoute } from "@tanstack/react-router";
import { ClinicPatientsPage } from "@/pages/clinic-patients";
import { pageHead } from "@/lib/seo";
export const Route = createFileRoute("/clinic/patients")({
  component: ClinicPatientsPage,
  head: () =>
    pageHead(
      "Patients",
      "Search and filter patients, review measured trends, and add fictional patient records.",
    ),
});
