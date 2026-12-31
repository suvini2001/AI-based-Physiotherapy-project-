import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "@tanstack/react-router";
import {
  BellRing,
  CalendarCheck2,
  Check,
  Copy,
  ClipboardList,
  Database,
  Download,
  Eye,
  Inbox,
  KeyRound,
  LogOut,
  Mail,
  Share2,
  ShieldCheck,
  Trash2,
  TrendingUp,
  Type,
  UserRound,
  Volume2,
} from "lucide-react";
import { toast } from "sonner";
import {
  formatTarget,
  changeMyEmail,
  changeMyPassword,
  createShareCode,
  deleteMyData,
  EXERCISE_LABELS,
  exportPatientData,
  getPatientMessages,
  getPatientSessions,
  getMyAccount,
  getPrescription,
  getSettings,
  listMyPhysios,
  markMessageRead,
  removeMyPhysio,
  signOut,
  updateSettings,
  type PatientSettings,
} from "@/api";
import { useAuth } from "@/components/auth";
import { ExerciseCalendar, ProgressCharts } from "@/components/progress-charts";
import {
  Avatar,
  EmptyState,
  InlineNotice,
  MetricCard,
  PageHeader,
  QueryState,
  StatusBadge,
  Toggle,
  TrendBadge,
  formatDate,
} from "@/components/shared";
import { Button, buttonVariants, inputStyles, labelStyles } from "@/components/ui/button";
import { Modal } from "@/components/modal";
import { useMockData } from "@/hooks/use-mock-data";
import { cn } from "@/lib/utils";

export function downloadText(content: string, name: string, type = "application/json") {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

/* -------------------------------------------------------------------------
 * My progress
 * ---------------------------------------------------------------------- */

export function PatientProgressPage() {
  const auth = useAuth();
  const query = useMockData(async () => {
    const [sessions, prescription] = await Promise.all([
      getPatientSessions(auth.userId),
      getPrescription(auth.userId),
    ]);
    return { sessions, prescription };
  }, [auth.userId]);
  return (
    <div className="page-enter">
      <PageHeader
        eyebrow="My progress"
        title="Your rehabilitation journey"
        description="Your measured movement over time. These numbers describe movement only — they are not a diagnosis or proof of recovery."
      />
      <QueryState query={query}>
        {({ sessions, prescription }) => {
          if (!sessions.length)
            return (
              <EmptyState
                title="Your progress will appear here after your first session"
                message="Complete and save your prescribed exercise. Your repetitions and measured movement will then be shown on this page."
                action={
                  <Link to="/patient" className={buttonVariants()}>
                    Go to today’s exercise
                  </Link>
                }
              />
            );
          const target = prescription?.targetRom ?? 120;
          const trend =
            sessions.length < 3
              ? "insufficient_history"
              : (sessions[0]?.insights.progress.trend ?? "insufficient_history");
          const latest = sessions[0]!;
          return (
            <div className="space-y-5">
              <div className="grid gap-5 sm:grid-cols-3">
                <MetricCard
                  label="Sessions completed"
                  value={sessions.length}
                  detail={`Latest on ${formatDate(latest.date, { day: "numeric", month: "long" })}`}
                  icon={<CalendarCheck2 />}
                />
                <MetricCard
                  label="Latest measured movement"
                  value={`${latest.meanRom}°`}
                  detail={
                    prescription
                      ? `Target set by your physiotherapist: ${formatTarget(prescription.targetRom)}`
                      : "No current target"
                  }
                  icon={<TrendingUp />}
                  trend={<TrendBadge trend={trend} audience="patient" />}
                />
                <MetricCard
                  label="Prescribed exercise"
                  value={prescription ? EXERCISE_LABELS[prescription.exercise] : "—"}
                  detail={
                    prescription
                      ? `${prescription.targetReps} repetitions`
                      : "Waiting for your physiotherapist"
                  }
                  icon={<ClipboardList />}
                />
              </div>

              <section className="card-surface p-5 sm:p-6" aria-labelledby="trend-title">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <h2 id="trend-title" className="text-lg font-semibold">
                    How your movement is changing
                  </h2>
                  <TrendBadge trend={trend} audience="patient" />
                </div>
                <p className="mt-3 max-w-3xl leading-7 text-muted-foreground">
                  {sessions.length < 3
                    ? "Complete a few more sessions to see a trend. At least three recorded sessions are needed."
                    : trend === "improving"
                      ? "Your measured range has been higher in recent sessions. This describes your movement, not your recovery."
                      : trend === "declining"
                        ? "Your measured range has been a little lower recently. That can happen for many reasons. Your physiotherapist reviews your sessions and will guide you."
                        : "Your measured range has been broadly steady across recent sessions."}
                </p>
                <p className="mt-2 text-[0.95rem] text-muted-foreground">
                  Keep following your current prescription. Only your physiotherapist can change it.
                </p>
              </section>

              <ProgressCharts sessions={sessions} targetRom={target} audience="patient" />

              <div className="grid gap-5 lg:grid-cols-[.9fr_1.1fr]">
                <ExerciseCalendar sessions={sessions} />
                <section className="card-surface p-5 sm:p-6" aria-labelledby="history-title">
                  <h2 id="history-title" className="text-lg font-semibold">
                    Recent sessions
                  </h2>
                  <ul className="mt-3 divide-y divide-border">
                    {sessions.slice(0, 6).map((s) => (
                      <li
                        key={s.id}
                        className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-3.5"
                      >
                        <span className="font-medium">
                          {formatDate(s.date, { weekday: "short", day: "numeric", month: "long" })}
                        </span>
                        <span className="tabular text-[0.95rem] text-muted-foreground">
                          {s.totalReps} repetitions · {s.meanRom}° range
                        </span>
                      </li>
                    ))}
                  </ul>
                </section>
              </div>
            </div>
          );
        }}
      </QueryState>
    </div>
  );
}

/* -------------------------------------------------------------------------
 * Messages
 * ---------------------------------------------------------------------- */

export function PatientMessagesPage() {
  const auth = useAuth();
  const query = useMockData(() => getPatientMessages(auth.userId), [auth.userId]);
  const acknowledge = async (id: string) => {
    await markMessageRead(auth.userId, id);
    query.setData(
      (messages) => messages?.map((m) => (m.id === id ? { ...m, read: true } : m)) ?? messages,
    );
    toast.success("Marked as read");
  };
  const unread = query.data?.filter((m) => !m.read).length ?? 0;
  return (
    <div className="page-enter mx-auto max-w-3xl">
      <PageHeader
        eyebrow="Messages"
        title="From your physiotherapist"
        description="Guidance your physiotherapist has reviewed and approved for you."
        action={unread ? <StatusBadge tone="brand" label={`${unread} unread`} /> : undefined}
      />
      <QueryState
        query={query}
        isEmpty={(data) => data.length === 0}
        empty={
          <EmptyState
            icon={<Inbox />}
            title="No messages yet"
            message="After your physiotherapist reviews a session, their guidance will appear here."
          />
        }
      >
        {(messages) => (
          <ul className="space-y-4">
            {messages.map((m) => (
              <li key={m.id}>
                <article
                  className={cn(
                    "card-surface relative p-5 sm:p-6",
                    !m.read && "border-role/40 ring-1 ring-role/15",
                  )}
                  aria-labelledby={`msg-${m.id}`}
                >
                  {!m.read ? (
                    <span
                      className="absolute left-0 top-6 h-8 w-1 rounded-r-full bg-role"
                      aria-hidden="true"
                    />
                  ) : null}
                  <div className="flex items-start gap-3">
                    <Avatar name={m.physioName} />
                    <div className="min-w-0 flex-1">
                      <h2 id={`msg-${m.id}`} className="font-semibold">
                        {m.physioName}
                      </h2>
                      <p className="text-sm text-muted-foreground">
                        <time dateTime={m.createdAt}>
                          {formatDate(m.createdAt, {
                            weekday: "long",
                            day: "numeric",
                            month: "long",
                            year: "numeric",
                          })}
                        </time>
                      </p>
                    </div>
                    {m.read ? (
                      <StatusBadge
                        tone="neutral"
                        label="Read"
                        icon={<Check className="size-3.5" aria-hidden="true" />}
                      />
                    ) : (
                      <StatusBadge tone="brand" label="Unread" />
                    )}
                  </div>
                  <p className="mt-4 text-[1.0625rem] leading-8">{m.message}</p>
                  {m.nextTargetReps ? (
                    <p className="mt-2 font-medium">Next time: {m.nextTargetReps} reps</p>
                  ) : null}
                  {!m.read ? (
                    <div className="mt-4 flex justify-end">
                      <Button variant="secondary" onClick={() => void acknowledge(m.id)}>
                        <Check />
                        Mark as read
                      </Button>
                    </div>
                  ) : null}
                </article>
              </li>
            ))}
          </ul>
        )}
      </QueryState>
      <p className="mt-6 text-center text-sm text-muted-foreground">
        Messages are one-way in this prototype. For anything urgent, contact your clinic directly.
      </p>
    </div>
  );
}

/* -------------------------------------------------------------------------
 * Settings
 * ---------------------------------------------------------------------- */

export function PatientSettingsPage() {
  const auth = useAuth();
  const query = useMockData(() => getSettings(auth.userId), [auth.userId]);
  return (
    <div className="page-enter mx-auto max-w-3xl">
      <PageHeader
        eyebrow="Settings"
        title="Settings and accessibility"
        description="Make PhysioAI comfortable for you. Changes save automatically on this device."
      />
      <QueryState query={query}>{(settings) => <SettingsForm initial={settings} />}</QueryState>
    </div>
  );
}

function SettingsSection({
  id,
  icon,
  title,
  description,
  children,
}: {
  id: string;
  icon: React.ReactNode;
  title: string;
  description?: string;
  children: React.ReactNode;
}) {
  return (
    <section className="card-surface p-5 sm:p-6" aria-labelledby={id}>
      <div className="flex items-start gap-3.5">
        <span
          className="grid size-11 shrink-0 place-items-center rounded-xl bg-role-soft text-role [&_svg]:size-5"
          aria-hidden="true"
        >
          {icon}
        </span>
        <div>
          <h2 id={id} className="text-lg font-semibold text-heading">
            {title}
          </h2>
          {description ? (
            <p className="text-sm leading-6 text-muted-foreground">{description}</p>
          ) : null}
        </div>
      </div>
      <div className="mt-5">{children}</div>
    </section>
  );
}

function SettingsForm({ initial }: { initial: PatientSettings }) {
  const auth = useAuth();
  const navigate = useNavigate();
  const [settings, setSettings] = useState(initial);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deletePassword, setDeletePassword] = useState("");
  const [viewData, setViewData] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const change = async (patch: Partial<PatientSettings>) => {
    const next = { ...settings, ...patch };
    setSettings(next);
    try {
      await updateSettings(auth.userId, next);
      window.dispatchEvent(new CustomEvent("physioai-settings", { detail: next }));
    } catch {
      toast.error("We couldn’t save that change. Please try again.");
    }
  };
  const exportData = async () => {
    downloadText(await exportPatientData(auth.userId), `${auth.userId}-data.json`);
    toast.success("Your data file has been downloaded");
  };
  const logout = async () => {
    await signOut();
    await navigate({ to: "/" });
  };
  const remove = async () => {
    setBusy(true);
    try {
      await deleteMyData(auth.userId, deletePassword);
      toast("Your account and all your data were deleted");
      await navigate({ to: "/" });
    } catch (reason) {
      toast.error(reason instanceof Error ? reason.message : "Could not delete your account");
      setBusy(false);
    }
  };
  return (
    <div className="space-y-5">
      <SettingsSection id="account-settings" icon={<UserRound />} title="Account">
        <dl className="grid gap-3 sm:grid-cols-2">
          <div className="rounded-xl bg-surface-soft p-4 ring-1 ring-border">
            <dt className="text-sm text-muted-foreground">Name</dt>
            <dd className="mt-0.5 font-semibold">{auth.name}</dd>
          </div>
          <div className="rounded-xl bg-surface-soft p-4 ring-1 ring-border">
            <dt className="text-sm text-muted-foreground">Patient ID</dt>
            <dd className="tabular mt-0.5 font-semibold">
              <PatientCode />
            </dd>
          </div>
        </dl>
        <label htmlFor="language" className={cn(labelStyles, "mt-5")}>
          Preferred language
        </label>
        <select
          id="language"
          className={inputStyles}
          value={settings.language}
          onChange={(e) => void change({ language: e.target.value as PatientSettings["language"] })}
        >
          <option>English</option>
          <option>Sinhala</option>
          <option>Tamil</option>
        </select>
        <p className="mt-2 text-sm text-muted-foreground">
          Shared with your physiotherapist. Prototype content is currently in English.
        </p>
      </SettingsSection>

      <SharingSection />
      <SignInSection />

      <SettingsSection
        id="display-settings"
        icon={<Type />}
        title="Reading and display"
        description="These options apply across the whole patient portal."
      >
        <fieldset>
          <legend className="font-medium">Text size</legend>
          <div className="mt-3 grid grid-cols-2 gap-3">
            {[
              { value: false, label: "Standard", sample: "text-base" },
              { value: true, label: "Larger", sample: "text-lg" },
            ].map((option) => (
              <label
                key={option.label}
                className={cn(
                  "flex min-h-14 cursor-pointer items-center gap-3 rounded-xl border-2 px-4 transition-colors has-[:focus-visible]:outline-3 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-ring",
                  settings.textLarge === option.value
                    ? "border-role bg-role-soft text-role-soft-foreground"
                    : "border-border hover:border-input",
                )}
              >
                <input
                  type="radio"
                  name="text-size"
                  checked={settings.textLarge === option.value}
                  onChange={() => void change({ textLarge: option.value })}
                  className="size-5 accent-[var(--color-role)]"
                />
                <span className={cn("font-semibold", option.sample)}>Aa</span>
                <span className="font-medium">{option.label}</span>
              </label>
            ))}
          </div>
        </fieldset>
        <div className="mt-2 divide-y divide-border">
          <Toggle
            label="High contrast"
            description="Stronger text and borders for easier reading."
            checked={settings.highContrast}
            onChange={(v) => void change({ highContrast: v })}
          />
          <Toggle
            label="Reduce motion"
            description="Turns off animated transitions."
            checked={settings.reduceMotion}
            onChange={(v) => void change({ reduceMotion: v })}
          />
          <Toggle
            label="Dark mode"
            description="A darker display for low-light rooms."
            checked={settings.darkMode}
            onChange={(v) => void change({ darkMode: v })}
          />
        </div>
      </SettingsSection>

      <SettingsSection id="guidance-settings" icon={<Volume2 />} title="Exercise guidance">
        <Toggle
          label="Voice guidance"
          description="Hear simple spoken cues during your exercise, where your browser supports it."
          checked={settings.voiceGuidance}
          onChange={(v) => void change({ voiceGuidance: v })}
        />
      </SettingsSection>

      <SettingsSection id="reminder-settings" icon={<BellRing />} title="Reminders">
        <label className={labelStyles} htmlFor="reminder">
          Preferred reminder time
        </label>
        <input
          id="reminder"
          type="time"
          className={cn(inputStyles, "max-w-xs")}
          value={settings.reminderTime}
          onChange={(e) => void change({ reminderTime: e.target.value })}
        />
        <p className="mt-2 text-sm text-muted-foreground">
          Your preference is saved. This prototype does not send notifications.
        </p>
      </SettingsSection>

      <SettingsSection id="privacy-settings" icon={<ShieldCheck />} title="Privacy and stored data">
        <p className="leading-7 text-muted-foreground">
          Your camera view is never recorded or sent as video; only joint positions and angles are
          measured. Your sessions are stored by PhysioAI and shown only to the physiotherapists you
          share your code with.
        </p>
        <div className="mt-4 flex flex-wrap gap-3">
          <Button
            variant="outline"
            onClick={() => void exportPatientData(auth.userId).then(setViewData)}
          >
            <Eye />
            View my data
          </Button>
          <Button variant="outline" onClick={() => void exportData()}>
            <Download />
            Download my data
          </Button>
        </div>
        <div className="mt-5 rounded-xl border border-danger/25 bg-danger-soft/50 p-4">
          <p className="flex items-center gap-2 font-semibold text-danger">
            <Database className="size-4" aria-hidden="true" />
            Delete my account
          </p>
          <p className="mt-1 text-sm leading-6">
            Permanently removes your account, sessions, prescriptions and messages. Only you can do
            this; your physiotherapist cannot.
          </p>
          <Button variant="danger-outline" className="mt-3" onClick={() => setDeleteOpen(true)}>
            <Trash2 />
            Delete my data
          </Button>
        </div>
      </SettingsSection>

      <Button variant="outline" size="lg" className="w-full" onClick={() => void logout()}>
        <LogOut />
        Sign out
      </Button>

      {deleteOpen ? (
        <Modal
          tone="danger"
          title="Delete your account and all your data?"
          description="This permanently removes your patient account, prescriptions, sessions and messages. It cannot be undone."
          onClose={() => setDeleteOpen(false)}
        >
          <label htmlFor="delete-password" className={labelStyles}>
            Your password
          </label>
          <input
            id="delete-password"
            type="password"
            className={cn(inputStyles, "mb-4")}
            value={deletePassword}
            onChange={(e) => setDeletePassword(e.target.value)}
            autoComplete="current-password"
          />
          <div className="flex flex-col gap-3">
            <Button variant="danger" size="lg" loading={busy} onClick={() => void remove()}>
              Delete my account
            </Button>
            <Button variant="outline" size="lg" onClick={() => setDeleteOpen(false)}>
              Keep my data
            </Button>
          </div>
        </Modal>
      ) : null}
      {viewData ? (
        <Modal
          title="Your stored demo data"
          description="This is everything PhysioAI holds about you on this device."
          size="wide"
          onClose={() => setViewData(null)}
        >
          <pre className="max-h-96 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-muted p-4 text-xs">
            {viewData}
          </pre>
        </Modal>
      ) : null}
      <InlineNotice tone="neutral">
        Settings are saved on this device for the demonstration.
      </InlineNotice>
    </div>
  );
}

/* -------------------------------------------------------------------------
 * The patient's own account: sharing and sign-in details
 * ---------------------------------------------------------------------- */

function PatientCode() {
  const query = useMockData(getMyAccount);
  return <>{query.data?.code || "…"}</>;
}

function SharingSection() {
  const physios = useMockData(listMyPhysios);
  const [code, setCode] = useState<{ code: string; expiresAt: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [removing, setRemoving] = useState<string | null>(null);
  const makeCode = async () => {
    setBusy(true);
    try {
      setCode(await createShareCode());
    } catch (reason) {
      toast.error(reason instanceof Error ? reason.message : "Could not make a code");
    } finally {
      setBusy(false);
    }
  };
  const copy = async () => {
    if (!code) return;
    try {
      await navigator.clipboard.writeText(code.code);
      toast.success("Code copied");
    } catch {
      toast.error("Copy is not available. Please read the code out instead.");
    }
  };
  const remove = async (id: string, name: string) => {
    setRemoving(id);
    try {
      await removeMyPhysio(id);
      toast.success(`${name} can no longer see your record`);
      physios.retry();
    } catch (reason) {
      toast.error(reason instanceof Error ? reason.message : "Could not remove access");
    } finally {
      setRemoving(null);
    }
  };
  return (
    <SettingsSection
      id="sharing-settings"
      icon={<Share2 />}
      title="Share with my physiotherapist"
      description="Your physiotherapist can only see your record after you give them a code. You can remove their access at any time."
    >
      {code ? (
        <div className="rounded-2xl border border-border bg-card p-5" aria-live="polite">
          <p className="text-sm font-medium text-muted-foreground">Your one-time code</p>
          <p className="tabular mt-1 text-3xl font-bold tracking-widest text-heading">
            {code.code}
          </p>
          <p className="mt-2 text-sm text-muted-foreground">
            Give this to your physiotherapist. It works once, until{" "}
            {new Date(code.expiresAt).toLocaleString()}.
          </p>
          <Button variant="outline" className="mt-3" onClick={() => void copy()}>
            <Copy />
            Copy code
          </Button>
        </div>
      ) : (
        <Button onClick={() => void makeCode()} loading={busy}>
          <Share2 />
          Get a code for my physiotherapist
        </Button>
      )}
      <h3 className="mt-6 text-sm font-semibold">Who can see my record</h3>
      <QueryState query={physios}>
        {(list) =>
          list.length ? (
            <ul className="mt-2 divide-y divide-border rounded-xl ring-1 ring-border">
              {list.map((p) => (
                <li key={p.id} className="flex flex-wrap items-center justify-between gap-3 p-3">
                  <div>
                    <p className="font-medium">{p.name}</p>
                    <p className="text-sm text-muted-foreground">
                      {p.specialty ?? "Physiotherapist"} · {p.id}
                    </p>
                  </div>
                  <Button
                    variant="danger-outline"
                    size="sm"
                    loading={removing === p.id}
                    onClick={() => void remove(p.id, p.name)}
                  >
                    Remove access
                  </Button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-2 text-sm text-muted-foreground">
              No physiotherapist can see your record yet.
            </p>
          )
        }
      </QueryState>
    </SettingsSection>
  );
}

function SignInSection() {
  const account = useMockData(getMyAccount);
  const [email, setEmail] = useState("");
  const [emailPassword, setEmailPassword] = useState("");
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [busy, setBusy] = useState<"email" | "password" | null>(null);
  const saveEmail = async (event: FormEvent) => {
    event.preventDefault();
    setBusy("email");
    try {
      await changeMyEmail(email, emailPassword);
      toast.success("Email address saved");
      setEmail("");
      setEmailPassword("");
      account.retry();
    } catch (reason) {
      toast.error(reason instanceof Error ? reason.message : "Could not save the email address");
    } finally {
      setBusy(null);
    }
  };
  const savePassword = async (event: FormEvent) => {
    event.preventDefault();
    setBusy("password");
    try {
      await changeMyPassword(current, next);
      toast.success("Password changed. Other devices have been signed out.");
      setCurrent("");
      setNext("");
    } catch (reason) {
      toast.error(reason instanceof Error ? reason.message : "Could not change the password");
    } finally {
      setBusy(null);
    }
  };
  return (
    <SettingsSection
      id="signin-settings"
      icon={<KeyRound />}
      title="Sign-in and password"
      description="Only you can change these. Your physiotherapist cannot see or reset your password."
    >
      <form className="space-y-3" onSubmit={(event) => void saveEmail(event)} noValidate>
        <p className="flex items-center gap-2 font-medium">
          <Mail className="size-4" aria-hidden="true" />
          Email for password resets:{" "}
          <span className="font-semibold">
            {account.data ? account.data.email || "not set" : "…"}
          </span>
        </p>
        {account.data && !account.data.email ? (
          <InlineNotice tone="warning">
            Add an email address, or you won’t be able to reset a forgotten password.
          </InlineNotice>
        ) : null}
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="new-email" className={labelStyles}>
              New email address
            </label>
            <input
              id="new-email"
              type="email"
              className={inputStyles}
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              autoComplete="email"
            />
          </div>
          <div>
            <label htmlFor="email-password" className={labelStyles}>
              Your password
            </label>
            <input
              id="email-password"
              type="password"
              className={inputStyles}
              value={emailPassword}
              onChange={(e) => setEmailPassword(e.target.value)}
              autoComplete="current-password"
            />
          </div>
        </div>
        <Button type="submit" variant="outline" loading={busy === "email"}>
          Save email address
        </Button>
      </form>
      <form
        className="mt-6 space-y-3 border-t border-border pt-5"
        onSubmit={(event) => void savePassword(event)}
        noValidate
      >
        <p className="font-medium">Change password</p>
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="current-password" className={labelStyles}>
              Current password
            </label>
            <input
              id="current-password"
              type="password"
              className={inputStyles}
              value={current}
              onChange={(e) => setCurrent(e.target.value)}
              autoComplete="current-password"
            />
          </div>
          <div>
            <label htmlFor="next-password" className={labelStyles}>
              New password
            </label>
            <input
              id="next-password"
              type="password"
              className={inputStyles}
              value={next}
              onChange={(e) => setNext(e.target.value)}
              autoComplete="new-password"
            />
          </div>
        </div>
        <p className="text-sm text-muted-foreground">
          At least 12 characters, with letters and numbers.
        </p>
        <Button type="submit" variant="outline" loading={busy === "password"}>
          Change password
        </Button>
      </form>
    </SettingsSection>
  );
}
