import { createFileRoute } from "@tanstack/react-router";
import { ClinicLayout } from "@/components/clinic-layout";
export const Route = createFileRoute("/clinic")({ component: ClinicLayout });
