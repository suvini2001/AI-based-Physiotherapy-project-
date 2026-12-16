import { createFileRoute, Link } from "@tanstack/react-router";
import {
  Accessibility,
  Activity,
  ArrowRight,
  BellRing,
  CameraOff,
  Check,
  ChevronRight,
  ClipboardCheck,
  Contrast,
  FlaskConical,
  Hand,
  Keyboard,
  LineChart,
  LockKeyhole,
  MessageSquareText,
  ShieldCheck,
  Stethoscope,
  Type,
  UserRound,
  UserRoundCheck,
} from "lucide-react";
import { BRAND, Brand } from "@/components/shared";
import { buttonVariants } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { PoseDiagram } from "@/components/pose-diagram";
import { IMAGES } from "@/lib/images";
import { pageHead } from "@/lib/seo";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/")({
  component: LandingPage,
  head: () =>
    pageHead("Small steps. Meaningful progress.", `${BRAND.statement} ${BRAND.disclosure}`),
});

const features = [
  {
    icon: Activity,
    title: "Guided home exercises",
    text: "Clear posture illustrations, comfortable setup instructions, and step-by-step repetition counting tailored to your prescription.",
    visual: "exercise" as const,
  },
  {
    icon: LineChart,
    title: "Movement and progress tracking",
    text: "Follow your completed repetitions and measured joint range over time against your physiotherapist’s target in calm, readable charts.",
    visual: "chart" as const,
  },
  {
    icon: ShieldCheck,
    title: "Physiotherapist-reviewed guidance",
    text: "Every coaching message is reviewed and approved by your physiotherapist before you see it. Automated drafts never reach patients unapproved.",
    visual: "review" as const,
  },
];

const steps = [
  {
    icon: ClipboardCheck,
    title: "Follow your prescribed exercise",
    text: "Your physiotherapist sets the exercise, repetitions, and target range. Guided camera setup helps you get ready comfortably at home.",
  },
  {
    icon: LineChart,
    title: "Review your movement feedback",
    text: "See your repetitions and measured movement range during and after each session, presented in clear, encouraging language.",
  },
  {
    icon: MessageSquareText,
    title: "Receive guidance from your physiotherapist",
    text: "Your physiotherapist reviews your saved sessions and sends approved feedback directly to your patient portal.",
  },
];

const safety = [
  {
    icon: CameraOff,
    title: "Your camera stays private",
    text: "We ask before using your camera. The live view is used only during exercise to measure movement and is never recorded or stored.",
  },
  {
    icon: UserRoundCheck,
    title: "Your physiotherapist stays in control",
    text: "Automated suggestions stay as private drafts until your physiotherapist approves them. Prescriptions are never changed automatically.",
  },
  {
    icon: Hand,
    title: "Stop whenever you need to",
    text: "You can pause or stop at any time. Stop immediately if an exercise causes pain. PhysioAI does not detect pain or provide a diagnosis.",
  },
  {
    icon: FlaskConical,
    title: "Transparent research prototype",
    text: "Movement tracking in this prototype is simulated and all patient records are fictional. Demonstration data stays locally in this browser.",
  },
];

const access = [
  { icon: Type, label: "Larger text across the whole patient portal" },
  { icon: Contrast, label: "High-contrast and dark display options" },
  { icon: BellRing, label: "Optional spoken guidance during exercise" },
  { icon: Keyboard, label: "Full keyboard navigation and visible focus" },
];

function LandingPage() {
  return (
    <div id="top" className="min-h-screen bg-background">
      {/* Header */}
      <header className="sticky top-0 z-30 border-b border-border bg-card/95 backdrop-blur supports-[backdrop-filter]:bg-card/85">
        <div className="mx-auto flex h-[4.75rem] max-w-[1280px] items-center justify-between gap-4 px-4 sm:px-6 lg:px-10">
          <Link to="/" aria-label="PhysioAI home" className="rounded-lg">
            <Brand />
          </Link>
          <nav aria-label="Main" className="flex items-center gap-1 sm:gap-2">
            <a
              href="#top"
              className="hidden min-h-11 items-center rounded-xl px-3.5 text-[0.95rem] font-medium text-muted-foreground transition-colors hover:bg-role-soft hover:text-heading md:inline-flex"
            >
              Home
            </a>
            <a
              href="#how-it-works"
              className="hidden min-h-11 items-center rounded-xl px-3.5 text-[0.95rem] font-medium text-muted-foreground transition-colors hover:bg-role-soft hover:text-heading md:inline-flex"
            >
              How it works
            </a>
            <a
              href="#privacy"
              className="hidden min-h-11 items-center rounded-xl px-3.5 text-[0.95rem] font-medium text-muted-foreground transition-colors hover:bg-role-soft hover:text-heading md:inline-flex"
            >
              Privacy and safety
            </a>
            <a
              href="#portals"
              className={buttonVariants({
                variant: "outline",
                size: "sm",
                className: "ml-1 hidden px-4 sm:inline-flex",
              })}
            >
              Sign in
            </a>
            <Link
              to="/patient/sign-in"
              className={buttonVariants({ size: "sm", className: "px-3.5 sm:px-4" })}
            >
              Get started
              <ArrowRight className="size-4" />
            </Link>
          </nav>
        </div>
      </header>

      <main id="main-content">
        {/* Hero */}
        <section
          className="mx-auto grid max-w-[1280px] items-center gap-10 px-4 pb-16 pt-8 sm:px-6 lg:grid-cols-[1.04fr_.96fr] lg:gap-14 lg:px-10 lg:pb-24 lg:pt-16"
          aria-labelledby="hero-title"
        >
          <div className="page-enter min-w-0">
            <p className="inline-flex items-center gap-2 rounded-full border border-role/15 bg-role-soft px-3.5 py-1.5 text-sm font-semibold text-role-soft-foreground">
              <span className="size-2 rounded-full bg-role" aria-hidden="true" />
              Guided home physiotherapy
            </p>
            <h1
              id="hero-title"
              className="mt-5 text-balance text-[2.25rem] font-bold leading-[1.1] tracking-[-0.03em] text-heading sm:text-[3.25rem] lg:text-[3.75rem]"
            >
              Small steps.
              <br />
              <span className="text-role">Meaningful progress.</span>
            </h1>
            <p className="mt-6 max-w-xl text-pretty text-lg leading-8 text-muted-foreground">
              Follow your prescribed exercises, understand your movement progress, and stay
              connected with your physiotherapist — from the comfort of your home.
            </p>
            <div className="mt-8 flex flex-col gap-3 sm:flex-row sm:items-center">
              <Link to="/patient/sign-in" className={buttonVariants({ size: "lg" })}>
                Continue as patient
                <ArrowRight />
              </Link>
              <Link
                to="/clinic/sign-in"
                className={buttonVariants({ size: "lg", variant: "outline" })}
              >
                <Stethoscope />
                Physiotherapist portal
              </Link>
            </div>
            <div className="mt-8 flex max-w-xl items-start gap-3 rounded-2xl border border-border bg-card/85 p-4 text-[0.95rem] leading-6 text-muted-foreground shadow-[var(--shadow-card)]">
              <span
                className="grid size-9 shrink-0 place-items-center rounded-xl bg-role-soft text-role"
                aria-hidden="true"
              >
                <LockKeyhole className="size-4.5" />
              </span>
              <p>
                Your camera view is never recorded, and every message you receive is reviewed by
                your physiotherapist first.
              </p>
            </div>
          </div>

          {/* Right column: clean high-resolution editorial photography with soft-blue backdrop */}
          <div className="relative min-w-0 lg:pl-4">
            <div
              className="absolute -inset-3 -z-10 rounded-[2rem] bg-gradient-to-br from-role-soft via-accent/80 to-role-soft/40 sm:-inset-4"
              aria-hidden="true"
            />
            <div className="overflow-hidden rounded-[24px] border border-border bg-card p-2 shadow-[var(--shadow-raised)]">
              <img
                src={IMAGES.landingHero.src}
                alt={IMAGES.landingHero.alt}
                width={IMAGES.landingHero.width}
                height={IMAGES.landingHero.height}
                fetchPriority="high"
                className="aspect-[3/2] w-full rounded-[18px] object-cover object-top"
              />
            </div>
          </div>
        </section>

        {/* Portal Selection */}
        <section
          id="portals"
          aria-labelledby="portals-title"
          className="border-y border-border bg-card py-16 lg:py-20"
        >
          <div className="mx-auto max-w-[1280px] px-4 sm:px-6 lg:px-10">
            <div className="max-w-2xl">
              <p className="text-sm font-semibold text-role">Portals</p>
              <h2
                id="portals-title"
                className="mt-1.5 text-[1.75rem] font-bold tracking-tight text-heading sm:text-[2.125rem]"
              >
                Choose your portal
              </h2>
              <p className="mt-2.5 text-lg leading-8 text-muted-foreground">
                Two connected spaces designed around each role: calm guidance for patients at home,
                structured clinical oversight for physiotherapists.
              </p>
            </div>
            <div className="mt-10 grid gap-6 md:grid-cols-2">
              <PortalCard
                to="/patient/sign-in"
                icon={<UserRound />}
                title="Patient portal"
                description="Follow your daily physiotherapy plan at your own pace with clear movement feedback."
                points={[
                  "Manage prescribed exercises",
                  "Understand movement feedback",
                  "Track progress",
                  "Receive approved guidance",
                ]}
                cta="Continue as patient"
              />
              <PortalCard
                to="/clinic/sign-in"
                icon={<Stethoscope />}
                title="Physiotherapist portal"
                description="Review recorded patient sessions, monitor movement trends, and approve all coaching."
                points={[
                  "Manage patients",
                  "Review recorded sessions",
                  "Monitor movement information",
                  "Personalize rehabilitation plans",
                ]}
                cta="Open physiotherapist portal"
                clinic
              />
            </div>
          </div>
        </section>

        {/* Feature Highlights */}
        <section
          aria-labelledby="features-title"
          className="mx-auto max-w-[1280px] px-4 py-16 sm:px-6 lg:px-10 lg:py-24"
        >
          <div className="max-w-2xl">
            <p className="text-sm font-semibold text-role">Designed for clarity</p>
            <h2
              id="features-title"
              className="mt-1.5 text-[1.75rem] font-bold tracking-tight text-heading sm:text-[2.125rem]"
            >
              Built around everyday rehabilitation
            </h2>
            <p className="mt-2.5 text-lg leading-8 text-muted-foreground">
              Readable controls, honest movement metrics, and human clinical oversight in one
              cohesive workspace.
            </p>
          </div>
          <div className="mt-10 grid gap-6 md:grid-cols-3">
            {features.map((feature) => {
              const Icon = feature.icon;
              return (
                <Card key={feature.title} className="flex flex-col overflow-hidden p-6">
                  <div className="flex h-40 items-center justify-center overflow-hidden rounded-2xl border border-border/80 bg-role-soft/65 p-4">
                    {feature.visual === "exercise" ? (
                      <PoseDiagram
                        exercise="elbow_flexion"
                        target={120}
                        background={false}
                        labelled={false}
                        className="max-h-32 w-auto"
                      />
                    ) : feature.visual === "chart" ? (
                      <div className="w-full max-w-[13rem] space-y-2.5">
                        <div className="flex items-center justify-between text-xs font-semibold text-heading">
                          <span>Measured range</span>
                          <span className="tabular text-role">118° / 120°</span>
                        </div>
                        <div className="flex h-16 items-end gap-2 rounded-xl bg-card p-3 shadow-xs">
                          {[48, 62, 70, 78, 86, 94].map((h, idx) => (
                            <span
                              key={idx}
                              className="flex-1 rounded-t-md bg-role/80"
                              style={{ height: `${h}%`, opacity: 0.45 + idx * 0.1 }}
                            />
                          ))}
                        </div>
                      </div>
                    ) : (
                      <div className="w-full max-w-[14rem] rounded-2xl border border-border bg-card p-3.5 shadow-xs">
                        <div className="flex items-center gap-2">
                          <span className="grid size-7 place-items-center rounded-full bg-success-soft text-success">
                            <Check className="size-4" strokeWidth={2.5} />
                          </span>
                          <span className="text-xs font-semibold text-heading">
                            Approved by clinician
                          </span>
                        </div>
                        <p className="mt-2 text-xs leading-5 text-muted-foreground">
                          “Steady control across all 10 repetitions today.”
                        </p>
                      </div>
                    )}
                  </div>
                  <div className="mt-5 flex items-center gap-3">
                    <span
                      className="grid size-10 shrink-0 place-items-center rounded-xl bg-role-soft text-role"
                      aria-hidden="true"
                    >
                      <Icon className="size-5" />
                    </span>
                    <h3 className="text-lg font-semibold tracking-tight text-heading">
                      {feature.title}
                    </h3>
                  </div>
                  <p className="mt-2.5 text-[0.95rem] leading-7 text-muted-foreground">
                    {feature.text}
                  </p>
                </Card>
              );
            })}
          </div>
        </section>

        {/* How it works */}
        <section
          id="how-it-works"
          aria-labelledby="how-title"
          className="border-t border-border bg-surface-soft py-16 lg:py-24"
        >
          <div className="mx-auto max-w-[1280px] px-4 sm:px-6 lg:px-10">
            <div className="max-w-2xl">
              <p className="text-sm font-semibold text-role">How it works</p>
              <h2
                id="how-title"
                className="mt-1.5 text-[1.75rem] font-bold tracking-tight text-heading sm:text-[2.125rem]"
              >
                Three clear steps, guided at every stage
              </h2>
              <p className="mt-2.5 text-lg leading-8 text-muted-foreground">
                Your physiotherapist sets the plan, reviews your sessions, and guides what comes
                next.
              </p>
            </div>
            <ol className="relative mt-10 grid gap-6 md:grid-cols-3">
              {steps.map((step, index) => {
                const Icon = step.icon;
                return (
                  <li key={step.title} className="relative flex">
                    <Card className="flex w-full flex-col p-6">
                      <div className="flex items-center justify-between">
                        <span
                          className="grid size-12 place-items-center rounded-xl bg-role-soft text-role"
                          aria-hidden="true"
                        >
                          <Icon className="size-6" />
                        </span>
                        <span className="rounded-full bg-role-soft px-3 py-1 text-xs font-semibold text-role">
                          Step {index + 1}
                        </span>
                      </div>
                      <h3 className="mt-5 text-xl font-semibold tracking-tight text-heading">
                        {step.title}
                      </h3>
                      <p className="mt-2.5 flex-1 text-[0.95rem] leading-7 text-muted-foreground">
                        {step.text}
                      </p>
                    </Card>
                    {index < steps.length - 1 ? (
                      <span
                        className="pointer-events-none absolute -right-4 top-1/2 z-10 hidden size-8 -translate-y-1/2 place-items-center rounded-full border border-border bg-card text-role shadow-xs md:grid"
                        aria-hidden="true"
                      >
                        <ChevronRight className="size-4" />
                      </span>
                    ) : null}
                  </li>
                );
              })}
            </ol>
          </div>
        </section>

        {/* Privacy and safety */}
        <section
          id="privacy"
          aria-labelledby="privacy-title"
          className="bg-navy py-16 text-white lg:py-24 dark:bg-card"
        >
          <div className="mx-auto max-w-[1280px] px-4 sm:px-6 lg:px-10">
            <div className="max-w-2xl">
              <p className="text-sm font-semibold text-[#9CC3F0]">Privacy &amp; safety</p>
              <h2
                id="privacy-title"
                className="mt-1.5 text-[1.75rem] font-bold tracking-tight text-white sm:text-[2.125rem] dark:text-foreground"
              >
                Privacy and safety by design
              </h2>
              <p className="mt-2.5 text-lg leading-8 text-[#CFE0F5] dark:text-muted-foreground">
                Technology supports your care. It never replaces your physiotherapist’s clinical
                judgement.
              </p>
            </div>
            <div className="mt-10 grid gap-5 sm:grid-cols-2">
              {safety.map((item) => {
                const Icon = item.icon;
                return (
                  <div
                    key={item.title}
                    className="rounded-[18px] border border-white/14 bg-white/[0.06] p-6 dark:border-border dark:bg-background"
                  >
                    <span
                      className="grid size-11 place-items-center rounded-xl bg-white/10 text-[#9CC3F0]"
                      aria-hidden="true"
                    >
                      <Icon className="size-5" />
                    </span>
                    <h3 className="mt-4 text-lg font-semibold text-white dark:text-foreground">
                      {item.title}
                    </h3>
                    <p className="mt-2 text-[0.95rem] leading-7 text-[#D7E5F6] dark:text-muted-foreground">
                      {item.text}
                    </p>
                  </div>
                );
              })}
            </div>
            <div
              id="accessibility"
              className="mt-10 rounded-[18px] border border-border bg-card p-6 text-foreground shadow-[var(--shadow-raised)] sm:p-8"
            >
              <div className="flex flex-col gap-6 lg:flex-row lg:items-center lg:justify-between">
                <div className="max-w-md">
                  <h3 className="flex items-center gap-2.5 text-xl font-semibold tracking-tight text-heading">
                    <span className="grid size-10 place-items-center rounded-xl bg-role-soft text-role">
                      <Accessibility className="size-5" aria-hidden="true" />
                    </span>
                    Designed to be easy to use
                  </h3>
                  <p className="mt-2.5 text-[0.95rem] leading-7 text-muted-foreground">
                    Adjust the patient portal in Settings to match your eyesight, mobility, and
                    comfort with technology.
                  </p>
                </div>
                <ul className="grid gap-3.5 sm:grid-cols-2 lg:max-w-xl">
                  {access.map((item) => {
                    const Icon = item.icon;
                    return (
                      <li
                        key={item.label}
                        className="flex items-start gap-3 rounded-xl bg-surface-soft p-3 text-[0.95rem] leading-6 ring-1 ring-border"
                      >
                        <Icon className="mt-0.5 size-5 shrink-0 text-role" aria-hidden="true" />
                        <span>{item.label}</span>
                      </li>
                    );
                  })}
                </ul>
              </div>
            </div>
          </div>
        </section>
      </main>

      <footer className="border-t border-border bg-card">
        <div className="mx-auto grid max-w-[1280px] gap-10 px-4 py-12 sm:px-6 md:grid-cols-[1.5fr_1fr_1fr] lg:px-10">
          <div>
            <Brand />
            <p className="mt-4 max-w-sm text-[0.95rem] leading-7 text-muted-foreground">
              {BRAND.statement}
            </p>
          </div>
          <nav aria-labelledby="footer-portals">
            <h2 id="footer-portals" className="text-sm font-semibold text-heading">
              Portals
            </h2>
            <ul className="mt-3 space-y-1">
              <li>
                <Link
                  to="/patient/sign-in"
                  className="inline-flex min-h-11 items-center text-[0.95rem] text-muted-foreground hover:text-role hover:underline"
                >
                  Patient sign in
                </Link>
              </li>
              <li>
                <Link
                  to="/clinic/sign-in"
                  className="inline-flex min-h-11 items-center text-[0.95rem] text-muted-foreground hover:text-role hover:underline"
                >
                  Physiotherapist sign in
                </Link>
              </li>
            </ul>
          </nav>
          <nav aria-labelledby="footer-info">
            <h2 id="footer-info" className="text-sm font-semibold text-heading">
              Information
            </h2>
            <ul className="mt-3 space-y-1">
              <li>
                <a
                  href="#how-it-works"
                  className="inline-flex min-h-11 items-center text-[0.95rem] text-muted-foreground hover:text-role hover:underline"
                >
                  How it works
                </a>
              </li>
              <li>
                <a
                  href="#privacy"
                  className="inline-flex min-h-11 items-center text-[0.95rem] text-muted-foreground hover:text-role hover:underline"
                >
                  Privacy and safety
                </a>
              </li>
              <li>
                <a
                  href="#accessibility"
                  className="inline-flex min-h-11 items-center text-[0.95rem] text-muted-foreground hover:text-role hover:underline"
                >
                  Accessibility
                </a>
              </li>
            </ul>
          </nav>
        </div>
        <div className="border-t border-border bg-surface-soft">
          <p className="mx-auto max-w-[1280px] px-4 py-5 text-sm text-muted-foreground sm:px-6 lg:px-10">
            <span className="font-semibold text-heading">PhysioAI</span> · {BRAND.disclosure}{" "}
            Fictional demonstration data only.
          </p>
        </div>
      </footer>
    </div>
  );
}

function PortalCard({
  to,
  icon,
  title,
  description,
  points,
  cta,
  clinic = false,
}: {
  to: "/patient/sign-in" | "/clinic/sign-in";
  icon: React.ReactNode;
  title: string;
  description: string;
  points: string[];
  cta: string;
  clinic?: boolean;
}) {
  return (
    <Link
      to={to}
      className={cn("interactive-card group flex flex-col p-6 sm:p-8", clinic && "clinic-theme")}
    >
      <div className="flex items-start justify-between gap-4">
        <span
          className="grid size-14 place-items-center rounded-2xl bg-role-soft text-role transition-colors duration-200 group-hover:bg-accent [&_svg]:size-7"
          aria-hidden="true"
        >
          {icon}
        </span>
        <span className="rounded-full bg-surface-soft px-3 py-1 text-xs font-semibold text-muted-foreground ring-1 ring-border">
          {clinic ? "Clinician" : "Patient"}
        </span>
      </div>
      <h3 className="mt-5 text-2xl font-bold tracking-tight text-heading">{title}</h3>
      <p className="mt-2 text-[0.95rem] leading-7 text-muted-foreground">{description}</p>
      <ul className="mt-5 flex-1 space-y-2.5 border-t border-border pt-5">
        {points.map((point) => (
          <li key={point} className="flex items-center gap-3 text-[1.02rem] text-foreground">
            <span
              className="grid size-6 shrink-0 place-items-center rounded-full bg-role-soft text-role"
              aria-hidden="true"
            >
              <Check className="size-3.5" strokeWidth={3} />
            </span>
            {point}
          </li>
        ))}
      </ul>
      <span
        className={buttonVariants({
          size: "lg",
          variant: clinic ? "outline" : "default",
          className: "mt-7 w-full justify-between px-6",
        })}
      >
        <span>{cta}</span>
        <ArrowRight className="transition-transform duration-200 group-hover:translate-x-1" />
      </span>
    </Link>
  );
}
