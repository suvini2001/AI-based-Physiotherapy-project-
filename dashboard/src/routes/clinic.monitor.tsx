import { createFileRoute } from "@tanstack/react-router";
import { ClinicMonitorPage } from "@/pages/clinic-more";
import { pageHead } from "@/lib/seo";
export const Route = createFileRoute("/clinic/monitor")({
  component: ClinicMonitorPage,
  head: () =>
    pageHead("Live monitor", "Monitor simulated exercise telemetry refreshed every two seconds."),
});
