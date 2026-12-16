import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "@tanstack/react-router";
import { AlertCircle, ArrowLeft, Check, CheckCircle2, Copy, Eye, EyeOff } from "lucide-react";
import { toast } from "sonner";
import {
  passwordStrength,
  registerPatient,
  registerPhysio,
  requestPasswordReset,
  resetPassword,
  signInPatient,
  signInPhysio,
  type Language,
  type Patient,
} from "@/api";
import { Brand, InlineNotice, PrototypeFooter } from "@/components/shared";
import { IMAGES } from "@/lib/images";
import { Button, inputStyles, labelStyles } from "@/components/ui/button";
import { cn } from "@/lib/utils";

function AuthShell({ role, children }: { role: "patient" | "clinic"; children: React.ReactNode }) {
  const image = role === "patient" ? IMAGES.patientSignIn : IMAGES.clinicianSignIn;
  return (
    <div
      className={cn(
        "min-h-screen bg-background lg:grid lg:grid-cols-[minmax(0,1.02fr)_minmax(0,.98fr)]",
        role === "clinic" && "clinic-theme",
      )}
    >
      <div className="flex min-h-screen flex-col">
        <header className="flex h-[4.75rem] items-center justify-between px-5 sm:px-8 lg:px-10">
          <Link to="/" aria-label="PhysioAI home" className="rounded-lg">
            <Brand />
          </Link>
          <Link
            to="/"
            className="inline-flex min-h-11 items-center gap-2 rounded-xl px-3.5 text-[0.95rem] font-medium text-muted-foreground transition-colors hover:bg-role-soft hover:text-heading"
          >
            <ArrowLeft className="size-4" aria-hidden="true" />
            Back to home
          </Link>
        </header>
        <main
          id="main-content"
          className="flex flex-1 items-start justify-center px-4 pb-10 pt-4 sm:px-8 lg:items-center lg:pt-0"
        >
          <div className="w-full max-w-[29rem]">
            {/* Compact supportive image on mobile; the form remains primary */}
            <div className="mb-5 overflow-hidden rounded-[18px] border border-border bg-card shadow-[var(--shadow-card)] lg:hidden">
              <img
                src={image.src}
                alt=""
                width={image.width}
                height={image.height}
                className="h-32 w-full object-cover object-center sm:h-40"
              />
            </div>
            <div className="card-surface p-6 sm:p-8">{children}</div>
          </div>
        </main>
        <PrototypeFooter className="pt-0" />
      </div>

      <aside
        className="relative hidden overflow-hidden lg:flex lg:flex-col lg:justify-between"
        aria-label={
          role === "patient" ? "About the patient portal" : "About the physiotherapist portal"
        }
      >
        <img
          src={image.src}
          alt={image.alt}
          width={image.width}
          height={image.height}
          className="absolute inset-0 size-full object-cover object-center"
        />
        <div
          className="absolute inset-0 bg-gradient-to-t from-[#142D4E]/95 via-[#17365D]/72 to-[#2563B8]/40"
          aria-hidden="true"
        />
        <div className="relative z-10 flex items-center justify-between p-10">
          <span className="inline-flex items-center gap-2 rounded-full border border-white/20 bg-white/12 px-4 py-1.5 text-sm font-semibold text-white backdrop-blur-xs">
            <span className="size-2 rounded-full bg-[#DCEBFA]" aria-hidden="true" />
            {role === "patient" ? "Patient portal" : "Physiotherapist portal"}
          </span>
        </div>
        <div className="relative z-10 p-10 xl:p-12">
          <div className="max-w-lg rounded-[20px] border border-white/16 bg-[#142D4E]/75 p-7 text-white backdrop-blur-sm">
            <h2 className="text-balance text-[2rem] font-bold leading-tight tracking-tight text-white">
              {role === "patient"
                ? "Your exercises, at home and at your own pace."
                : "Clinical review, with you in control."}
            </h2>
            <p className="mt-3 text-base leading-7 text-[#DCEBFA]">
              {role === "patient"
                ? "Follow your prescribed exercise, view your movement progress, and read guidance reviewed by your physiotherapist."
                : "Review recorded sessions, tailor exercise prescriptions, and approve every patient-facing message."}
            </p>
            <ul className="mt-6 grid gap-3 border-t border-white/15 pt-5 text-[0.95rem] text-white">
              {(role === "patient"
                ? [
                    "Camera view is never recorded or stored",
                    "Every message is reviewed by your physiotherapist",
                  ]
                : [
                    "Drafted guidance stays private until approved",
                    "Every record view and change is audited",
                  ]
              ).map((item) => (
                <li key={item} className="flex items-center gap-3">
                  <span
                    className="grid size-6 shrink-0 place-items-center rounded-full bg-white/15 text-[#DCEBFA]"
                    aria-hidden="true"
                  >
                    <Check className="size-3.5" strokeWidth={3} />
                  </span>
                  <span>{item}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </aside>
    </div>
  );
}

function FormError({ message }: { message: string }) {
  if (!message) return null;
  return (
    <p
      className="flex items-start gap-2 rounded-lg border border-danger/25 bg-danger-soft p-3 text-sm font-medium text-danger"
      role="alert"
    >
      <AlertCircle className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
      {message}
    </p>
  );
}

export function PatientSignInPage() {
  const [mode, setMode] = useState<"signin" | "register" | "forgot">("signin");
  return (
    <AuthShell role="patient">
      {mode === "signin" ? (
        <PatientSignInForm
          onRegister={() => setMode("register")}
          onForgot={() => setMode("forgot")}
        />
      ) : mode === "register" ? (
        <PatientRegisterForm onSignIn={() => setMode("signin")} />
      ) : (
        <ForgotPasswordForm onSignIn={() => setMode("signin")} />
      )}
    </AuthShell>
  );
}

function ForgotPasswordForm({ onSignIn }: { onSignIn: () => void }) {
  const [identifier, setIdentifier] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [sent, setSent] = useState("");
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError("");
    setLoading(true);
    try {
      setSent(await requestPasswordReset(identifier));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Please try again.");
    } finally {
      setLoading(false);
    }
  };
  return (
    <section>
      <FormHeading
        eyebrow="Patient portal"
        title="Reset your password"
        description="Enter your patient ID or the email address on your account. We’ll email you a link to choose a new password."
      />
      {sent ? (
        <div className="mt-7 space-y-5" aria-live="polite">
          <InlineNotice tone="brand">{sent}</InlineNotice>
          <p className="text-sm text-muted-foreground">
            Didn’t get it? Check your spam folder, or ask again in a few minutes. Your
            physiotherapist cannot reset your password for you.
          </p>
          <Button size="lg" className="w-full" onClick={onSignIn}>
            Back to sign in
          </Button>
        </div>
      ) : (
        <form className="mt-7 space-y-5" onSubmit={(event) => void submit(event)} noValidate>
          <div>
            <label className={labelStyles} htmlFor="forgot-identifier">
              Patient ID or email address
            </label>
            <input
              id="forgot-identifier"
              className={inputStyles}
              value={identifier}
              onChange={(event) => setIdentifier(event.target.value)}
              autoComplete="username"
              placeholder="PT123456 or you@example.com"
              required
            />
          </div>
          <FormError message={error} />
          <Button type="submit" size="lg" className="w-full" loading={loading}>
            Email me a reset link
          </Button>
          <p className="text-center text-[0.95rem] text-muted-foreground">
            <button
              type="button"
              onClick={onSignIn}
              className="min-h-12 font-semibold text-role underline-offset-4 hover:underline"
            >
              Back to sign in
            </button>
          </p>
        </form>
      )}
    </section>
  );
}

/** Opened from the emailed link: /patient/reset-password?token=… */
export function PatientResetPasswordPage() {
  const navigate = useNavigate();
  const [token] = useState(() =>
    typeof window === "undefined"
      ? ""
      : (new URLSearchParams(window.location.search).get("token") ?? ""),
  );
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [doneFor, setDoneFor] = useState("");
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError("");
    if (password !== confirm) {
      setError("The two passwords are different.");
      return;
    }
    setLoading(true);
    try {
      setDoneFor(await resetPassword(token, password));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Please try again.");
    } finally {
      setLoading(false);
    }
  };
  return (
    <AuthShell role="patient">
      {doneFor ? (
        <section className="text-center" aria-live="polite">
          <span className="mx-auto grid size-14 place-items-center rounded-full bg-success-soft text-success">
            <CheckCircle2 className="size-8" aria-hidden="true" />
          </span>
          <h1 className="mt-5 text-[1.75rem] font-bold tracking-tight">Password changed</h1>
          <p className="mt-2 leading-7 text-muted-foreground">
            Sign in with patient ID <strong className="tabular text-foreground">{doneFor}</strong>{" "}
            and your new password. Your sessions and history are all still there.
          </p>
          <Button
            size="lg"
            className="mt-6 w-full"
            onClick={() => void navigate({ to: "/patient/sign-in" })}
          >
            Go to sign in
          </Button>
        </section>
      ) : (
        <section>
          <FormHeading
            eyebrow="Patient portal"
            title="Choose a new password"
            description="This link works once, for 30 minutes."
          />
          <form className="mt-7 space-y-5" onSubmit={(event) => void submit(event)} noValidate>
            <div>
              <label className={labelStyles} htmlFor="reset-password">
                New password
              </label>
              <PasswordInput
                id="reset-password"
                value={password}
                onChange={setPassword}
                autoComplete="new-password"
              />
              <StrengthMeter password={password} id="reset-password" />
            </div>
            <div>
              <label className={labelStyles} htmlFor="reset-confirm">
                Type it again
              </label>
              <PasswordInput
                id="reset-confirm"
                value={confirm}
                onChange={setConfirm}
                autoComplete="new-password"
              />
            </div>
            <FormError
              message={
                error ||
                (!token ? "This link is not complete. Open the link from your email again." : "")
              }
            />
            <Button type="submit" size="lg" className="w-full" loading={loading} disabled={!token}>
              Save new password
            </Button>
          </form>
        </section>
      )}
    </AuthShell>
  );
}

function PasswordInput({
  id,
  value,
  onChange,
  autoComplete,
}: {
  id: string;
  value: string;
  onChange: (value: string) => void;
  autoComplete: string;
}) {
  const [show, setShow] = useState(false);
  return (
    <div className="relative">
      <input
        id={id}
        className={cn(inputStyles, "pr-14")}
        type={show ? "text" : "password"}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        autoComplete={autoComplete}
        required
        minLength={12}
        aria-describedby={`${id}-help`}
      />
      <button
        type="button"
        className="absolute right-0 top-0 grid size-12 place-items-center rounded-lg text-muted-foreground transition-colors hover:bg-role-soft hover:text-role"
        aria-label={show ? "Hide password" : "Show password"}
        aria-pressed={show}
        onClick={() => setShow((current) => !current)}
      >
        {show ? <EyeOff className="size-5" /> : <Eye className="size-5" />}
      </button>
    </div>
  );
}

function StrengthMeter({ password, id }: { password: string; id: string }) {
  const strength = passwordStrength(password);
  return (
    <div className="mt-3" aria-live="polite">
      <div className="flex gap-1.5" aria-hidden="true">
        {[1, 2, 3, 4].map((step) => (
          <span
            key={step}
            className={cn(
              "h-1.5 flex-1 rounded-full transition-colors",
              step <= strength.score
                ? strength.score >= 3
                  ? "bg-success"
                  : "bg-warning"
                : "bg-muted",
            )}
          />
        ))}
      </div>
      <p id={`${id}-help`} className="mt-2 text-sm text-muted-foreground">
        {password ? `Strength: ${strength.label}. ` : ""}Use at least 12 characters, including
        letters and numbers.
      </p>
    </div>
  );
}

function FormHeading({
  eyebrow,
  title,
  description,
}: {
  eyebrow: string;
  title: string;
  description: string;
}) {
  return (
    <div>
      <p className="text-sm font-semibold text-role">{eyebrow}</p>
      <h1 className="mt-1.5 text-[1.75rem] font-bold tracking-tight text-heading sm:text-[1.875rem]">
        {title}
      </h1>
      <p className="mt-2 leading-7 text-muted-foreground">{description}</p>
    </div>
  );
}

function PatientSignInForm({
  onRegister,
  onForgot,
}: {
  onRegister: () => void;
  onForgot: () => void;
}) {
  const navigate = useNavigate();
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError("");
    if (!identifier.trim()) {
      setError("Enter your patient ID.");
      return;
    }
    setLoading(true);
    try {
      await signInPatient(identifier, password);
      await navigate({ to: "/patient" });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Sign in failed. Please try again.");
    } finally {
      setLoading(false);
    }
  };
  return (
    <section>
      <FormHeading
        eyebrow="Patient portal"
        title="Welcome back"
        description="Sign in with your patient ID (it starts with PT) and your password."
      />
      <form className="mt-7 space-y-5" onSubmit={(event) => void submit(event)} noValidate>
        <div>
          <label className={labelStyles} htmlFor="patient-id">
            Patient ID
          </label>
          <input
            id="patient-id"
            className={inputStyles}
            value={identifier}
            onChange={(event) => setIdentifier(event.target.value)}
            autoComplete="username"
            placeholder="PT123456"
            required
            aria-invalid={Boolean(error) && !identifier.trim()}
          />
        </div>
        <div>
          <label className={labelStyles} htmlFor="patient-password">
            Password
          </label>
          <PasswordInput
            id="patient-password"
            value={password}
            onChange={setPassword}
            autoComplete="current-password"
          />
          <p id="patient-password-help" className="mt-2 text-sm">
            <button
              type="button"
              onClick={onForgot}
              className="font-semibold text-role underline-offset-4 hover:underline"
            >
              Forgot your password?
            </button>
          </p>
        </div>
        <FormError message={error} />
        <Button type="submit" size="lg" className="w-full" loading={loading}>
          {loading ? "Signing in…" : "Sign in"}
        </Button>
      </form>
      <p className="mt-5 text-center text-[0.95rem] text-muted-foreground">
        New to PhysioAI?{" "}
        <button
          type="button"
          onClick={onRegister}
          className="min-h-12 font-semibold text-role underline-offset-4 hover:underline"
        >
          Create an account
        </button>
      </p>
    </section>
  );
}

function PatientRegisterForm({ onSignIn }: { onSignIn: () => void }) {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [language, setLanguage] = useState<Language>("English");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [registered, setRegistered] = useState<Patient | null>(null);
  const navigate = useNavigate();
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError("");
    setLoading(true);
    try {
      const result = await registerPatient(name, password, language, email);
      setRegistered(result.patient);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Registration failed. Please try again.");
    } finally {
      setLoading(false);
    }
  };
  const copy = async () => {
    if (!registered) return;
    try {
      await navigator.clipboard.writeText(registered.code ?? registered.id);
      toast.success("Patient ID copied");
    } catch {
      toast.error("Copy is not available. Please write your ID down.");
    }
  };
  if (registered)
    return (
      <section className="text-center" aria-live="polite">
        <span className="mx-auto grid size-14 place-items-center rounded-full bg-success-soft text-success">
          <CheckCircle2 className="size-8" aria-hidden="true" />
        </span>
        <h1 className="mt-5 text-[1.75rem] font-bold tracking-tight">Your account is ready</h1>
        <p className="mt-2 leading-7 text-muted-foreground">
          Keep your patient ID somewhere safe. You’ll use it to sign in next time.
        </p>
        <div className="mt-6 rounded-2xl border border-border bg-card p-6">
          <p className="text-sm font-medium text-muted-foreground">Your patient ID</p>
          <p className="tabular mt-1 text-4xl font-bold tracking-wider text-navy dark:text-foreground">
            {registered.code ?? registered.id}
          </p>
          <Button variant="outline" className="mt-4" onClick={() => void copy()}>
            <Copy />
            Copy patient ID
          </Button>
        </div>
        <InlineNotice tone="brand" className="mt-5 text-left">
          Next, open Settings and choose “Share with my physiotherapist” to get a code for them.
          They’ll add your first exercise after that.
        </InlineNotice>
        <Button size="lg" className="mt-6 w-full" onClick={() => void navigate({ to: "/patient" })}>
          Continue to my home
        </Button>
      </section>
    );
  return (
    <section>
      <FormHeading
        eyebrow="Patient registration"
        title="Create your account"
        description="Your physiotherapist will prescribe your first exercise after you register."
      />
      <form className="mt-7 space-y-5" onSubmit={(event) => void submit(event)} noValidate>
        <div>
          <label className={labelStyles} htmlFor="register-name">
            Full name
          </label>
          <input
            id="register-name"
            className={inputStyles}
            value={name}
            onChange={(event) => setName(event.target.value)}
            autoComplete="name"
            required
          />
        </div>
        <div>
          <label className={labelStyles} htmlFor="register-email">
            Email address
          </label>
          <input
            id="register-email"
            type="email"
            className={inputStyles}
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            autoComplete="email"
            required
          />
          <p className="mt-2 text-sm text-muted-foreground">
            Only used to send you a link if you forget your password.
          </p>
        </div>
        <div>
          <label className={labelStyles} htmlFor="register-language">
            Preferred language
          </label>
          <select
            id="register-language"
            className={inputStyles}
            value={language}
            onChange={(event) => setLanguage(event.target.value as Language)}
          >
            <option>English</option>
            <option>Sinhala</option>
            <option>Tamil</option>
          </select>
        </div>
        <div>
          <label className={labelStyles} htmlFor="register-password">
            Create a password
          </label>
          <PasswordInput
            id="register-password"
            value={password}
            onChange={setPassword}
            autoComplete="new-password"
          />
          <StrengthMeter password={password} id="register-password" />
        </div>
        <FormError message={error} />
        <Button type="submit" size="lg" className="w-full" loading={loading}>
          Create account
        </Button>
      </form>
      <p className="mt-5 text-center text-[0.95rem] text-muted-foreground">
        Already registered?{" "}
        <button
          type="button"
          onClick={onSignIn}
          className="min-h-12 font-semibold text-role underline-offset-4 hover:underline"
        >
          Sign in
        </button>
      </p>
      <p className="mt-2 text-center text-sm text-muted-foreground">
        Please use fictional details only — this is a research prototype.
      </p>
    </section>
  );
}

export function ClinicSignInPage() {
  const [mode, setMode] = useState<"signin" | "register">("signin");
  return (
    <AuthShell role="clinic">
      {mode === "signin" ? (
        <ClinicSignInForm onRegister={() => setMode("register")} />
      ) : (
        <ClinicRegisterForm onSignIn={() => setMode("signin")} />
      )}
    </AuthShell>
  );
}

function ClinicSignInForm({ onRegister }: { onRegister: () => void }) {
  const navigate = useNavigate();
  const [id, setId] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError("");
    setLoading(true);
    try {
      await signInPhysio(id, password);
      await navigate({ to: "/clinic" });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Sign in failed. Please try again.");
    } finally {
      setLoading(false);
    }
  };
  return (
    <section>
      <FormHeading
        eyebrow="Physiotherapist portal"
        title="Sign in to your workspace"
        description="Review sessions and approve every patient-facing message."
      />
      <form className="mt-7 space-y-5" onSubmit={(event) => void submit(event)} noValidate>
        <div>
          <label className={labelStyles} htmlFor="physio-id">
            Physiotherapist ID
          </label>
          <input
            id="physio-id"
            className={inputStyles}
            value={id}
            onChange={(event) => setId(event.target.value)}
            autoComplete="username"
            placeholder="DR123456"
            required
          />
        </div>
        <div>
          <label className={labelStyles} htmlFor="physio-password">
            Password
          </label>
          <PasswordInput
            id="physio-password"
            value={password}
            onChange={setPassword}
            autoComplete="current-password"
          />
        </div>
        <FormError message={error} />
        <Button type="submit" size="lg" className="w-full" loading={loading}>
          {loading ? "Signing in…" : "Sign in"}
        </Button>
      </form>
      <p className="mt-5 text-center text-[0.95rem] text-muted-foreground">
        New physiotherapist?{" "}
        <button
          type="button"
          onClick={onRegister}
          className="min-h-12 font-semibold text-role underline-offset-4 hover:underline"
        >
          Create an account
        </button>
      </p>
    </section>
  );
}

function ClinicRegisterForm({ onSignIn }: { onSignIn: () => void }) {
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [specialty, setSpecialty] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [newId, setNewId] = useState("");
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError("");
    setLoading(true);
    try {
      const result = await registerPhysio(name, password, specialty);
      setNewId(result.id);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Registration failed. Please try again.");
    } finally {
      setLoading(false);
    }
  };
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(newId);
      toast.success("Physiotherapist ID copied");
    } catch {
      toast.error("Copy is not available. Please write your ID down.");
    }
  };
  if (newId)
    return (
      <section className="text-center" aria-live="polite">
        <span className="mx-auto grid size-14 place-items-center rounded-full bg-success-soft text-success">
          <CheckCircle2 className="size-8" aria-hidden="true" />
        </span>
        <h1 className="mt-5 text-[1.75rem] font-bold tracking-tight">Your account is ready</h1>
        <p className="mt-2 leading-7 text-muted-foreground">
          Keep your physiotherapist ID somewhere safe. You’ll use it with your password to sign in
          next time.
        </p>
        <div className="mt-6 rounded-2xl border border-border bg-card p-6">
          <p className="text-sm font-medium text-muted-foreground">Your physiotherapist ID</p>
          <p className="tabular mt-1 text-4xl font-bold tracking-wider text-navy dark:text-foreground">
            {newId}
          </p>
          <Button variant="outline" className="mt-4" onClick={() => void copy()}>
            <Copy />
            Copy ID
          </Button>
        </div>
        <Button size="lg" className="mt-6 w-full" onClick={() => void navigate({ to: "/clinic" })}>
          Continue to my workspace
        </Button>
      </section>
    );
  return (
    <section>
      <FormHeading
        eyebrow="Physiotherapist registration"
        title="Create your account"
        description="You’ll get a physiotherapist ID to sign in with. Patients you add or prescribe for are assigned to you."
      />
      <form className="mt-7 space-y-5" onSubmit={(event) => void submit(event)} noValidate>
        <div>
          <label className={labelStyles} htmlFor="physio-register-name">
            Full name
          </label>
          <input
            id="physio-register-name"
            className={inputStyles}
            value={name}
            onChange={(event) => setName(event.target.value)}
            autoComplete="name"
            required
          />
        </div>
        <div>
          <label className={labelStyles} htmlFor="physio-register-specialty">
            Specialty <span className="font-normal text-muted-foreground">(optional)</span>
          </label>
          <input
            id="physio-register-specialty"
            className={inputStyles}
            value={specialty}
            onChange={(event) => setSpecialty(event.target.value)}
            placeholder="Physiotherapy"
          />
        </div>
        <div>
          <label className={labelStyles} htmlFor="physio-register-password">
            Create a password
          </label>
          <PasswordInput
            id="physio-register-password"
            value={password}
            onChange={setPassword}
            autoComplete="new-password"
          />
          <StrengthMeter password={password} id="physio-register-password" />
        </div>
        <FormError message={error} />
        <Button type="submit" size="lg" className="w-full" loading={loading}>
          Create account
        </Button>
      </form>
      <p className="mt-5 text-center text-[0.95rem] text-muted-foreground">
        Already registered?{" "}
        <button
          type="button"
          onClick={onSignIn}
          className="min-h-12 font-semibold text-role underline-offset-4 hover:underline"
        >
          Sign in
        </button>
      </p>
    </section>
  );
}
