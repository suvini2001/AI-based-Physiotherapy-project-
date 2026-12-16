import { useState, type FormEvent } from "react";
import { Link } from "@tanstack/react-router";
import { ArrowRight, Bookmark, Plus, Search, X } from "lucide-react";
import { toast } from "sonner";
import { addPatient, EXERCISE_LABELS, type Language } from "@/api";
import { loadPatientSummaries, type PatientSummary } from "@/lib/clinic-data";
import { useMockData } from "@/hooks/use-mock-data";
import {
  Avatar,
  EmptyState,
  PageHeader,
  QueryState,
  StatusBadge,
  TrendBadge,
  formatDate,
} from "@/components/shared";
import { Button, inputStyles, labelStyles } from "@/components/ui/button";
import { Modal } from "@/components/modal";
import { LoginDetails } from "@/components/login-details";
import { cn } from "@/lib/utils";

const statusLabels: Record<string, string> = {
  all: "All statuses",
  attention: "Needs attention",
  active: "Active prescription",
  waiting: "Waiting for prescription",
};
const exerciseLabels: Record<string, string> = {
  all: "All exercises",
  elbow_flexion: "Elbow flexion",
  shoulder_abduction: "Shoulder abduction",
};

function PatientStatus({ s }: { s: PatientSummary }) {
  return (
    <StatusBadge
      tone={s.attention ? "warning" : s.prescription ? "good" : "neutral"}
      label={s.attention ? "Needs attention" : s.prescription ? "Active" : "Awaiting prescription"}
    />
  );
}

export function ClinicPatientsPage() {
  const query = useMockData(loadPatientSummaries);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("all");
  const [exercise, setExercise] = useState("all");
  const [addOpen, setAddOpen] = useState(false);
  const [saved, setSaved] = useState<string[]>([]);
  const filtersActive = search || status !== "all" || exercise !== "all";
  const clear = () => {
    setSearch("");
    setStatus("all");
    setExercise("all");
  };
  return (
    <div className="page-enter">
      <PageHeader
        eyebrow="Patient management"
        title="Patients"
        description="Prescribed exercises, adherence and measured trends for everyone in your care."
        action={
          <Button onClick={() => setAddOpen(true)}>
            <Plus />
            Add patient
          </Button>
        }
      />

      <div className="card-surface mb-5 p-4">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-end">
          <div className="relative min-w-0 flex-1">
            <label
              htmlFor="patient-search"
              className="mb-1.5 block text-sm font-medium text-muted-foreground"
            >
              Search
            </label>
            <Search
              className="pointer-events-none absolute left-4 top-[2.55rem] size-5 text-muted-foreground"
              aria-hidden="true"
            />
            <input
              id="patient-search"
              type="search"
              className={cn(inputStyles, "pl-12")}
              placeholder="Patient name or ID"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          <div className="grid grid-cols-2 gap-3 lg:flex">
            <div>
              <label
                htmlFor="status-filter"
                className="mb-1.5 block text-sm font-medium text-muted-foreground"
              >
                Status
              </label>
              <select
                id="status-filter"
                className={cn(inputStyles, "lg:w-56")}
                value={status}
                onChange={(e) => setStatus(e.target.value)}
              >
                {Object.entries(statusLabels).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label
                htmlFor="exercise-filter"
                className="mb-1.5 block text-sm font-medium text-muted-foreground"
              >
                Exercise
              </label>
              <select
                id="exercise-filter"
                className={cn(inputStyles, "lg:w-52")}
                value={exercise}
                onChange={(e) => setExercise(e.target.value)}
              >
                {Object.entries(exerciseLabels).map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <Button
            variant="outline"
            disabled={status === "all" && exercise === "all"}
            onClick={() => {
              const key = `${status}|${exercise}`;
              setSaved((s) => (s.includes(key) ? s : [...s, key]));
              toast.success("Filter saved");
            }}
          >
            <Bookmark />
            Save filter
          </Button>
        </div>
        {saved.length ? (
          <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-border pt-3">
            <span className="text-sm text-muted-foreground">Saved filters:</span>
            {saved.map((key) => {
              const [s, e] = key.split("|");
              const isCurrent = s === status && e === exercise;
              return (
                <Button
                  key={key}
                  size="sm"
                  variant={isCurrent ? "secondary" : "outline"}
                  aria-pressed={isCurrent}
                  onClick={() => {
                    setStatus(s ?? "all");
                    setExercise(e ?? "all");
                  }}
                >
                  {statusLabels[s ?? "all"]} · {exerciseLabels[e ?? "all"]}
                </Button>
              );
            })}
            <Button size="sm" variant="ghost" onClick={() => setSaved([])}>
              <X />
              Remove saved filters
            </Button>
          </div>
        ) : null}
      </div>

      <QueryState query={query}>
        {(summaries) => {
          const filtered = summaries.filter(
            (s) =>
              (s.patient.name + " " + s.patient.id)
                .toLowerCase()
                .includes(search.toLowerCase().trim()) &&
              (exercise === "all" || s.prescription?.exercise === exercise) &&
              (status === "all" ||
                (status === "attention" && s.attention) ||
                (status === "active" && s.prescription) ||
                (status === "waiting" && !s.prescription)),
          );
          if (!filtered.length)
            return (
              <EmptyState
                title="No patients match these filters"
                message="Try a different name or ID, or clear the filters to see everyone."
                action={
                  <Button variant="outline" onClick={clear}>
                    Clear filters
                  </Button>
                }
              />
            );
          return (
            <section className="card-surface overflow-hidden" aria-label="Patient list">
              {/* Desktop / tablet table */}
              <div className="relative hidden overflow-x-auto md:block">
                <table className="w-full min-w-[820px] text-left text-[0.95rem]">
                  <caption className="sr-only">Patients ({filtered.length})</caption>
                  <thead className="border-b border-border bg-surface-soft text-sm text-muted-foreground">
                    <tr>
                      {[
                        "Patient",
                        "Patient ID",
                        "Assigned exercise",
                        "Last session",
                        "Progress",
                        "Trend",
                        "Status",
                      ].map((h) => (
                        <th key={h} scope="col" className="px-5 py-3.5 font-semibold text-heading">
                          {h}
                        </th>
                      ))}
                      <th scope="col" className="px-5 py-3.5 text-right font-semibold text-heading">
                        Action
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {filtered.map((s) => (
                      <tr key={s.patient.id} className="transition-colors hover:bg-role-soft/35">
                        <td className="px-5 py-4">
                          <div className="flex items-center gap-3">
                            <Avatar name={s.patient.name} className="size-9 text-xs" />
                            <Link
                              to="/clinic/patients/$patientId"
                              params={{ patientId: s.patient.id }}
                              className="font-semibold text-heading hover:text-role hover:underline"
                            >
                              {s.patient.name}
                            </Link>
                          </div>
                        </td>
                        <td className="tabular px-5 py-4 text-sm text-muted-foreground">
                          {s.patient.code ?? "No sign-in yet"}
                        </td>
                        <td className="px-5 py-4">
                          {s.prescription ? (
                            EXERCISE_LABELS[s.prescription.exercise]
                          ) : (
                            <span className="text-muted-foreground">Not prescribed</span>
                          )}
                        </td>
                        <td className="tabular px-5 py-4">
                          {s.latest ? (
                            formatDate(s.latest.date, { day: "numeric", month: "short" })
                          ) : (
                            <span className="text-muted-foreground">None yet</span>
                          )}
                        </td>
                        <td className="px-5 py-4">
                          {s.prescription && s.sessions.length ? (
                            <div className="flex items-center gap-2">
                              <span className="tabular w-10 font-medium">{s.adherence}%</span>
                              <span
                                className="h-1.5 w-16 overflow-hidden rounded-full bg-muted"
                                aria-hidden="true"
                              >
                                <span
                                  className="block h-full rounded-full bg-role"
                                  style={{ width: `${s.adherence}%` }}
                                />
                              </span>
                            </div>
                          ) : (
                            <span className="text-muted-foreground">No data</span>
                          )}
                        </td>
                        <td className="px-5 py-4">
                          <TrendBadge trend={s.trend} />
                        </td>
                        <td className="px-5 py-4">
                          <PatientStatus s={s} />
                        </td>
                        <td className="px-5 py-3 text-right">
                          <Link
                            to="/clinic/patients/$patientId"
                            params={{ patientId: s.patient.id }}
                            aria-label={`View details for ${s.patient.name}`}
                            className="group inline-flex min-h-10 items-center gap-1.5 rounded-xl border border-border bg-card px-3 py-1.5 text-sm font-semibold text-heading transition-colors hover:border-border-hover hover:bg-role-soft hover:text-role"
                          >
                            View details
                            <ArrowRight className="size-4 transition-transform duration-200 group-hover:translate-x-0.5" />
                          </Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {/* Mobile list */}
              <ul className="divide-y divide-border md:hidden">
                {filtered.map((s) => (
                  <li key={s.patient.id}>
                    <Link
                      to="/clinic/patients/$patientId"
                      params={{ patientId: s.patient.id }}
                      className="block p-4 transition-colors hover:bg-surface-soft"
                    >
                      <div className="flex items-center gap-3">
                        <Avatar name={s.patient.name} />
                        <div className="min-w-0 flex-1">
                          <p className="font-semibold">{s.patient.name}</p>
                          <p className="text-sm text-muted-foreground">
                            {s.patient.code ?? "No sign-in yet"} ·{" "}
                            {s.prescription
                              ? EXERCISE_LABELS[s.prescription.exercise]
                              : "Not prescribed"}
                          </p>
                        </div>
                        <ArrowRight className="size-5 text-muted-foreground" aria-hidden="true" />
                      </div>
                      <div className="mt-3 flex flex-wrap gap-2">
                        <PatientStatus s={s} />
                        <TrendBadge trend={s.trend} />
                      </div>
                      <p className="mt-2 text-sm text-muted-foreground">
                        Last session:{" "}
                        {s.latest
                          ? formatDate(s.latest.date, { day: "numeric", month: "short" })
                          : "none yet"}{" "}
                        · Adherence:{" "}
                        {s.prescription && s.sessions.length ? `${s.adherence}%` : "no data"}
                      </p>
                    </Link>
                  </li>
                ))}
              </ul>
              <p className="border-t border-border px-5 py-3 text-sm text-muted-foreground">
                Showing {filtered.length} of {summaries.length} patients · fictional records
                {filtersActive ? " · filters applied" : ""}
              </p>
            </section>
          );
        }}
      </QueryState>
      {addOpen ? (
        <Modal
          title="Add a patient"
          description="Use fictional details only. You can add a prescription after registration."
          onClose={() => {
            setAddOpen(false);
            query.retry();
          }}
        >
          <AddPatientForm
            onSaved={() => {
              setAddOpen(false);
              query.retry();
            }}
          />
        </Modal>
      ) : null}
    </div>
  );
}

function AddPatientForm({ onSaved }: { onSaved: () => void }) {
  const [name, setName] = useState("");
  const [dob, setDob] = useState("");
  const [language, setLanguage] = useState<Language>("English");
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [created, setCreated] = useState<{ code: string; password: string } | null>(null);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const patient = await addPatient({ name, dob, language, notes });
      if (patient.code && patient.temporaryPassword) {
        setCreated({ code: patient.code, password: patient.temporaryPassword });
      } else {
        toast.success(`Patient added: ${patient.name}`);
        onSaved();
      }
    } catch (r) {
      setError(r instanceof Error ? r.message : "Could not add patient");
    } finally {
      setBusy(false);
    }
  };
  if (created)
    return (
      <div className="space-y-4">
        <p className="font-semibold text-heading">{name.trim()} has been added.</p>
        <LoginDetails code={created.code} password={created.password} />
        <Button className="w-full" onClick={onSaved}>
          Done
        </Button>
      </div>
    );
  return (
    <form className="space-y-4" onSubmit={(e) => void submit(e)} noValidate>
      <div>
        <label htmlFor="add-name" className={labelStyles}>
          Full name
        </label>
        <input
          id="add-name"
          className={inputStyles}
          value={name}
          onChange={(e) => setName(e.target.value)}
          required
          aria-invalid={Boolean(error)}
          aria-describedby={error ? "add-error" : undefined}
        />
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <div>
          <label htmlFor="add-dob" className={labelStyles}>
            Date of birth
          </label>
          <input
            id="add-dob"
            type="date"
            className={inputStyles}
            value={dob}
            onChange={(e) => setDob(e.target.value)}
          />
        </div>
        <div>
          <label htmlFor="add-language" className={labelStyles}>
            Preferred language
          </label>
          <select
            id="add-language"
            className={inputStyles}
            value={language}
            onChange={(e) => setLanguage(e.target.value as Language)}
          >
            <option>English</option>
            <option>Sinhala</option>
            <option>Tamil</option>
          </select>
        </div>
      </div>
      <div>
        <label htmlFor="add-notes" className={labelStyles}>
          Clinical notes
        </label>
        <textarea
          id="add-notes"
          className={cn(inputStyles, "min-h-24")}
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
        />
      </div>
      {error ? (
        <p
          id="add-error"
          role="alert"
          className="rounded-lg bg-danger-soft p-3 text-sm font-medium text-danger"
        >
          {error}
        </p>
      ) : null}
      <Button type="submit" className="w-full" loading={busy}>
        Add patient
      </Button>
    </form>
  );
}
