import { createFileRoute } from "@tanstack/react-router";
import { ClinicPatientDetail } from "@/pages/clinic-detail";
import { pageHead } from "@/lib/seo";
export const Route = createFileRoute("/clinic/patients_/$patientId")({
  component: PatientDetailRoute,
  head: () =>
    pageHead(
      "Patient record",
      "Review patient sessions, prescriptions, notes, faults, and approved messages.",
    ),
});
function PatientDetailRoute() {
  const { patientId } = Route.useParams();
  return <ClinicPatientDetail patientId={patientId} />;
}
