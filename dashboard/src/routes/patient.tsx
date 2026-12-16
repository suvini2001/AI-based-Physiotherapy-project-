import { createFileRoute } from "@tanstack/react-router";
import { PatientLayout } from "@/components/patient-layout";
export const Route = createFileRoute("/patient")({ component: PatientLayout });
