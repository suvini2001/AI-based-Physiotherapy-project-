import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "@tanstack/react-router";
import {
  ArrowLeft,
  ArrowRight,
  Camera,
  CameraOff,
  CheckCircle2,
  Lightbulb,
  LoaderCircle,
  PersonStanding,
  RefreshCw,
  ScanLine,
  ShieldCheck,
  VideoOff,
} from "lucide-react";
import { EXERCISE_LABELS, getPrescription } from "@/api";
import { useAuth } from "@/components/auth";
import { CameraPlacementDiagram } from "@/components/pose-diagram";
import { Button } from "@/components/ui/button";
import {
  BackLink,
  DemoLabel,
  EmptyState,
  InlineNotice,
  QueryState,
  StatusBadge,
  StepIndicator,
} from "@/components/shared";
import { buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { saveSetupArm } from "@/lib/setup-choice";
import { useMockData } from "@/hooks/use-mock-data";

export function PatientSetupPage() {
  const auth = useAuth();
  const query = useMockData(() => getPrescription(auth.userId), [auth.userId]);
  return (
    <QueryState query={query}>
      {(prescription) =>
        prescription ? (
          <SetupFlow prescription={prescription} />
        ) : (
          <EmptyState
            title="No exercise to set up yet"
            message="Your physiotherapist hasn’t added an exercise yet. When they do, setup guidance will appear here."
            action={
              <Link to="/patient" className={buttonVariants()}>
                Return home
              </Link>
            }
          />
        )
      }
    </QueryState>
  );
}

function SetupFlow({
  prescription,
}: {
  prescription: NonNullable<Awaited<ReturnType<typeof getPrescription>>>;
}) {
  const navigate = useNavigate();
  const [step, setStep] = useState(1);
  const [consent, setConsent] = useState(false);
  const [arm, setArm] = useState<"left" | "right">("left");
  const [cameraError, setCameraError] = useState("");
  const [cameraMode, setCameraMode] = useState<"camera" | "simulated">("camera");
  const [ready, setReady] = useState([false, false, false, false]);
  const [loadingCamera, setLoadingCamera] = useState(false);
  const videoRef = useRef<HTMLVideoElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const elbow = prescription.exercise === "elbow_flexion";

  useEffect(
    () => () => {
      streamRef.current?.getTracks().forEach((track) => track.stop());
    },
    [],
  );
  useEffect(() => {
    if (step !== 3) return;
    if (videoRef.current && streamRef.current) {
      videoRef.current.srcObject = streamRef.current;
      void videoRef.current.play();
    }
    const timers = ready.map((_, index) =>
      window.setTimeout(
        () =>
          setReady((current) =>
            current.map((value, itemIndex) => (itemIndex === index ? true : value)),
          ),
        500 + index * 600,
      ),
    );
    return () => timers.forEach(window.clearTimeout);
  }, [step]);

  const requestCamera = async () => {
    if (!consent) {
      setCameraError("Please tick the box to confirm you understand how your camera is used.");
      return;
    }
    setCameraError("");
    setLoadingCamera(true);
    try {
      streamRef.current?.getTracks().forEach((track) => track.stop());
      streamRef.current = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: "user" },
        audio: false,
      });
      setCameraMode("camera");
      setStep(2);
    } catch {
      setCameraError("denied");
    } finally {
      setLoadingCamera(false);
    }
  };
  const continueSimulated = () => {
    if (!consent) {
      setCameraError("Please tick the box to confirm you understand how your camera is used.");
      return;
    }
    streamRef.current?.getTracks().forEach((track) => track.stop());
    setCameraMode("simulated");
    setCameraError("");
    setStep(2);
  };
  const allReady = ready.every(Boolean);
  const checks = [
    { icon: PersonStanding, label: "Person in view", detail: "You are visible to the camera" },
    {
      icon: ScanLine,
      label: "Whole upper body in frame",
      detail: elbow ? "Head, arms and hips visible" : "Both shoulders and hips visible",
    },
    { icon: Lightbulb, label: "Lighting is suitable", detail: "No strong light behind you" },
    {
      icon: Camera,
      label: elbow ? "Standing side-on" : "Facing the camera",
      detail: elbow ? "Turn side-on to the camera" : "Face the camera directly",
    },
  ];

  const steps = ["Privacy", "Camera position", "Ready to begin"];
  const denied = cameraError === "denied";
  const instructions = [
    elbow ? "Stand side-on to the camera." : "Face the camera.",
    `Place the camera at ${elbow ? "shoulder" : "chest"} height.`,
    "Stand 2–3 metres away.",
    elbow ? "Keep your whole upper body in frame." : "Keep both shoulders and hips in frame.",
  ];

  return (
    <div className="page-enter mx-auto max-w-4xl">
      <BackLink to="/patient">Back to home</BackLink>
      <p className="text-sm font-semibold text-role">
        Exercise setup · {EXERCISE_LABELS[prescription.exercise]}
      </p>
      <h1 className="mb-6 mt-1 text-[1.75rem] font-bold tracking-tight text-heading sm:text-[2.125rem]">
        Let’s get you ready
      </h1>
      <StepIndicator steps={steps} current={step} />

      {step === 1 ? (
        <section className="card-surface p-6 sm:p-8" aria-labelledby="privacy-title">
          <div className="flex items-start gap-4">
            <span className="grid size-12 shrink-0 place-items-center rounded-xl bg-role-soft text-role">
              <ShieldCheck className="size-6" aria-hidden="true" />
            </span>
            <div>
              <h2 id="privacy-title" className="text-xl font-semibold tracking-tight text-heading">
                Camera privacy and consent
              </h2>
              <p className="mt-2 text-[1.05rem] leading-7 text-muted-foreground">
                Your camera is used only while you exercise, to measure your movement.{" "}
                <strong className="font-semibold text-heading">
                  Nothing is recorded or saved as video.
                </strong>{" "}
                We will only ask your browser for the camera after you agree below.
              </p>
            </div>
          </div>

          <fieldset className="mt-7">
            <legend className="text-[1.0625rem] font-semibold">Which arm will you exercise?</legend>
            <div className="mt-3 grid grid-cols-2 gap-3">
              {(["left", "right"] as const).map((side) => (
                <label
                  key={side}
                  className={cn(
                    "flex min-h-14 cursor-pointer items-center justify-center gap-3 rounded-xl border-2 px-3 text-[1.0625rem] font-semibold transition-colors duration-200 has-[:focus-visible]:outline-3 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-ring",
                    arm === side
                      ? "border-role bg-role-soft text-role-soft-foreground"
                      : "border-border bg-card hover:border-input",
                  )}
                >
                  <input
                    type="radio"
                    name="arm"
                    value={side}
                    checked={arm === side}
                    onChange={() => setArm(side)}
                    className="size-5 accent-[var(--color-role)]"
                  />
                  {side === "left" ? "Left arm" : "Right arm"}
                </label>
              ))}
            </div>
          </fieldset>

          <label
            className={cn(
              "mt-6 flex min-h-16 cursor-pointer items-start gap-3 rounded-xl border p-4 transition-colors",
              consent ? "border-role/40 bg-role-soft/60" : "border-border bg-surface-soft",
            )}
          >
            <input
              type="checkbox"
              checked={consent}
              onChange={(event) => {
                setConsent(event.target.checked);
                if (event.target.checked && !denied) setCameraError("");
              }}
              className="mt-1 size-5 shrink-0 accent-[var(--color-role)]"
              aria-describedby={cameraError && !denied ? "consent-error" : undefined}
            />
            <span className="leading-7">
              I agree to send camera frames to the PhysioAI server to measure my movement. They are
              not stored as a video.
            </span>
          </label>

          {cameraError && !denied ? (
            <p
              id="consent-error"
              className="mt-4 rounded-lg border border-danger/25 bg-danger-soft p-3 text-sm font-medium text-danger"
              role="alert"
            >
              {cameraError}
            </p>
          ) : null}

          {denied ? (
            <div
              className="mt-5 rounded-xl border border-warning/30 bg-warning-soft p-5"
              role="alert"
            >
              <div className="flex items-start gap-3">
                <CameraOff className="mt-0.5 size-5 shrink-0 text-warning" aria-hidden="true" />
                <div>
                  <p className="font-semibold">We couldn’t open your camera</p>
                  <p className="mt-1 leading-7">
                    This usually happens when camera permission was blocked. To try again:
                  </p>
                  <ol className="mt-2 list-decimal space-y-1 pl-5 leading-7">
                    <li>Select the camera or lock icon in your browser’s address bar.</li>
                    <li>Allow camera access for this site.</li>
                    <li>Select “Try camera again”.</li>
                  </ol>
                  <p className="mt-2 leading-7">
                    You can also continue with the simulated camera to explore the prototype.
                  </p>
                </div>
              </div>
            </div>
          ) : null}

          <div className="mt-7 flex flex-col gap-3 sm:flex-row-reverse sm:justify-between">
            <Button size="lg" onClick={() => void requestCamera()} loading={loadingCamera}>
              {denied ? <RefreshCw /> : <Camera />}
              {denied ? "Try camera again" : "Allow camera and continue"}
            </Button>
            <Button variant="outline" size="lg" onClick={continueSimulated}>
              <VideoOff />
              Use simulated camera
            </Button>
          </div>
        </section>
      ) : null}

      {step === 2 ? (
        <section className="card-surface p-6 sm:p-8" aria-labelledby="position-title">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 id="position-title" className="text-xl font-semibold tracking-tight text-heading">
              Camera positioning
            </h2>
            {cameraMode === "simulated" ? (
              <DemoLabel label="Simulated camera" />
            ) : (
              <StatusBadge tone="good" label="Camera allowed" />
            )}
          </div>
          <div className="mt-5 overflow-hidden rounded-2xl border border-border bg-role-soft/40 p-2">
            <CameraPlacementDiagram exercise={prescription.exercise} />
          </div>
          <ul className="mt-6 grid gap-3 text-[1.02rem] sm:grid-cols-2">
            {instructions.map((item) => (
              <li
                key={item}
                className="flex items-start gap-3 rounded-xl border border-border bg-surface-soft p-3.5 leading-6"
              >
                <CheckCircle2 className="mt-0.5 size-5 shrink-0 text-role" aria-hidden="true" />
                <span>{item}</span>
              </li>
            ))}
          </ul>
          <p className="mt-4 text-[0.95rem] text-muted-foreground">Exercising your {arm} arm.</p>
          <div className="mt-7 flex flex-col-reverse gap-3 sm:flex-row sm:justify-between">
            <Button variant="outline" size="lg" onClick={() => setStep(1)}>
              <ArrowLeft />
              Back
            </Button>
            <Button
              size="lg"
              onClick={() => {
                setReady([false, false, false, false]);
                setStep(3);
              }}
            >
              Continue
              <ArrowRight />
            </Button>
          </div>
        </section>
      ) : null}

      {step === 3 ? (
        <section className="card-surface p-6 sm:p-8" aria-labelledby="ready-title">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 id="ready-title" className="text-xl font-semibold tracking-tight text-heading">
              Calibration and readiness
            </h2>
            <DemoLabel label="Simulated checks" />
          </div>
          <div className="relative mt-5 aspect-video overflow-hidden rounded-2xl border border-border bg-muted">
            <video
              ref={videoRef}
              muted
              playsInline
              autoPlay
              className={cn(
                "size-full -scale-x-100 object-cover",
                cameraMode === "simulated" && "hidden",
              )}
              aria-label="Live camera preview. Not recorded."
            />
            {cameraMode === "simulated" ? (
              <div className="grid size-full place-items-center p-4 text-center text-muted-foreground">
                <div>
                  <VideoOff className="mx-auto size-10" aria-hidden="true" />
                  <p className="mt-3 font-semibold text-foreground">Simulated camera preview</p>
                  <p className="text-sm">No camera image is being used.</p>
                </div>
              </div>
            ) : null}
            <span className="absolute left-3 top-3 rounded-full bg-card/95 px-3 py-1 text-sm font-medium text-card-foreground shadow-sm">
              Preview only · not recorded
            </span>
          </div>
          <ul className="mt-5 space-y-2" aria-live="polite">
            {checks.map((check, index) => {
              const Icon = check.icon;
              return (
                <li
                  key={check.label}
                  className="flex min-h-16 items-center gap-3 rounded-xl border border-border p-3"
                >
                  <span className="grid size-10 shrink-0 place-items-center rounded-lg bg-role-soft text-role">
                    <Icon className="size-5" aria-hidden="true" />
                  </span>
                  <div className="min-w-0 flex-1">
                    <p className="font-semibold">{check.label}</p>
                    <p className="text-sm text-muted-foreground">{check.detail}</p>
                  </div>
                  {ready[index] ? (
                    <StatusBadge tone="good" label="Ready" />
                  ) : (
                    <StatusBadge
                      tone="neutral"
                      label="Checking"
                      icon={<LoaderCircle className="size-3.5 animate-spin" aria-hidden="true" />}
                    />
                  )}
                </li>
              );
            })}
          </ul>
          <InlineNotice tone="neutral" className="mt-4">
            These readiness checks are simulated in this prototype. They show the intended
            experience; they do not analyse your camera image.
          </InlineNotice>
          <div className="mt-7 flex flex-col-reverse gap-3 sm:flex-row sm:justify-between">
            <Button variant="outline" size="lg" onClick={() => setStep(2)}>
              <ArrowLeft />
              Back
            </Button>
            <Button
              size="lg"
              disabled={!allReady}
              onClick={() => {
                streamRef.current?.getTracks().forEach((track) => track.stop());
                saveSetupArm(arm);
                void navigate({ to: "/patient/exercise" });
              }}
            >
              {allReady ? "Start exercise" : "Checking your setup…"}
              {allReady ? <ArrowRight /> : null}
            </Button>
          </div>
        </section>
      ) : null}
    </div>
  );
}
