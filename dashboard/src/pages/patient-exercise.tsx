import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "@tanstack/react-router";
import {
  ArrowRight,
  CameraOff,
  CheckCircle2,
  Hand,
  Pause,
  Play,
  RotateCcw,
  Square,
  Volume2,
  VolumeX,
} from "lucide-react";
import { AngleGauge } from "@/components/angle-gauge";
import {
  abortAiSession,
  ApiError,
  createDraftSession,
  EXERCISE_LABELS,
  getPrescription,
  getSettings,
  formatTarget,
  sendAiFrame,
  startAiSession,
  type PatientSettings,
  type Prescription,
  type AiFrameResult,
} from "@/api";
import { useAuth } from "@/components/auth";
import { Button } from "@/components/ui/button";
import { EmptyState, QueryState, StatusBadge } from "@/components/shared";
import { buttonVariants } from "@/components/ui/button";
import { Link } from "@tanstack/react-router";
import { Modal } from "@/components/modal";
import { useMockData } from "@/hooks/use-mock-data";
import { armLabel, drawTrackedSkeleton, TRACKED_ARM_COLOUR, trackedJoints } from "@/lib/skeleton";
import { readSetupArm } from "@/lib/setup-choice";
import { POSE_WARNING, spoken } from "@/lib/voice";
import { cn } from "@/lib/utils";

export function PatientExercisePage() {
  const auth = useAuth();
  const query = useMockData(async () => {
    const [prescription, settings] = await Promise.all([
      getPrescription(auth.userId),
      getSettings(auth.userId),
    ]);
    return { prescription, settings };
  }, [auth.userId]);
  return (
    <QueryState query={query}>
      {({ prescription, settings }) =>
        prescription ? (
          <LiveExercise prescription={prescription} settings={settings} patientId={auth.userId} />
        ) : (
          <EmptyState
            title="No exercise to start yet"
            message="Your physiotherapist hasn’t added an exercise yet. Please return home — it will appear there when it’s ready."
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

type Phase =
  | "READY"
  | "STARTING"
  | "CALIBRATE"
  | "COUNT"
  | "COMPLETE"
  | "CALIBRATION_FAILED"
  | "TRACKING_LOST";

/** Server phase -> page phase. */
const SERVER_PHASE: Record<string, Phase> = {
  READY: "STARTING",
  CALIB: "CALIBRATE",
  COUNT: "COUNT",
  COMPLETE: "COMPLETE",
  CALIBRATION_FAILED: "CALIBRATION_FAILED",
  TRACKING_LOST: "TRACKING_LOST",
};
const TERMINAL = new Set<Phase>(["COMPLETE", "CALIBRATION_FAILED", "TRACKING_LOST"]);
/** Network drops shorter than this are ridden out; frames pause and retry. */
const OUTAGE_LIMIT_MS = 20000;

function LiveExercise({
  prescription,
  settings,
  patientId,
}: {
  prescription: Prescription;
  settings: PatientSettings;
  patientId: string;
}) {
  const navigate = useNavigate();
  const [phase, setPhase] = useState<Phase>("READY");
  const [side] = useState(readSetupArm);
  const [reps, setReps] = useState(0);
  const [angle, setAngle] = useState<number | null>(null);
  const [feedback, setFeedback] = useState("");
  const [pose, setPose] = useState<[number, number, number][]>([]);
  const [jointIds, setJointIds] = useState<number[]>([]);
  const [link, setLink] = useState<"live" | "slow" | "reconnecting">("live");
  const [paused, setPaused] = useState(false);
  const [muted, setMuted] = useState(!settings.voiceGuidance);
  const [stopOpen, setStopOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const videoRef = useRef<HTMLVideoElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const timerRef = useRef<number | undefined>(undefined);
  const runRef = useRef(0); // bumped to cancel a running frame loop
  const pausedRef = useRef(false);
  const draftedRef = useRef(false);
  const heardRef = useRef({ phase: "", reps: 0, attempts: 0, warnedAt: 0 });
  const mutedRef = useRef(muted);
  const resumeRef = useRef<() => void>(() => {});
  useEffect(() => {
    if (!side) void navigate({ to: "/patient/setup", replace: true });
  }, [navigate, side]);
  const target = prescription.targetReps;

  // The frame loop is created once when the session starts, so it reads the Voice on/off
  // button through a ref: pressing the button takes effect immediately, mid-session too.
  useEffect(() => {
    mutedRef.current = muted;
    if (muted && "speechSynthesis" in window) window.speechSynthesis.cancel();
  }, [muted]);

  const speak = useCallback((text: string) => {
    if (mutedRef.current || !("speechSynthesis" in window)) return;
    window.speechSynthesis.cancel(); // the newest advice replaces anything still being read out
    window.speechSynthesis.speak(new SpeechSynthesisUtterance(spoken(text)));
  }, []);

  const releaseCamera = useCallback(() => {
    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    if (videoRef.current) videoRef.current.srcObject = null;
  }, []);

  const stopLoop = useCallback(() => {
    runRef.current += 1;
    window.clearTimeout(timerRef.current);
  }, []);

  // Leaving the page (or closing the tab) ends an unsaved server session.
  useEffect(() => {
    const leave = () => {
      stopLoop();
      releaseCamera();
      if (!draftedRef.current) abortAiSession();
    };
    window.addEventListener("pagehide", leave);
    return () => {
      window.removeEventListener("pagehide", leave);
      leave();
    };
  }, [releaseCamera, stopLoop]);

  const announce = useCallback(
    (next: Phase, result: AiFrameResult) => {
      const heard = heardRef.current;
      const count = result.rep_count;
      if (next !== heard.phase) {
        heard.phase = next;
        if (next === "CALIBRATE")
          speak("Move slowly through your comfortable range. Stop if you feel pain.");
        else if (next === "COUNT") speak("Good. Begin your exercise now.");
        else if (next === "COMPLETE") speak("Well done. Session complete.");
        else if (next === "TRACKING_LOST") speak("Tracking lost.");
        else if (next === "CALIBRATION_FAILED") speak("Calibration failed. Please try again.");
      }
      const attempts = result.attempt_seq ?? 0;
      if (count > heard.reps) {
        heard.reps = count;
        // Say the count and, when the rep had a problem, the advice in the same sentence
        // (two separate utterances would cut each other off).
        const advice =
          result.feedback && result.feedback !== "Repetition counted." ? result.feedback : "";
        if (next === "COUNT") speak(`Repetition ${count}. ${advice}`);
        if ("vibrate" in navigator) navigator.vibrate?.(45);
      } else if (attempts > heard.attempts && next === "COUNT") {
        // A movement that was not counted: say why (too fast, not far enough, not back to rest).
        speak(result.attempt_msg || result.feedback);
      } else if (
        next === "COUNT" &&
        POSE_WARNING.test(result.feedback) &&
        Date.now() - heard.warnedAt > 8000
      ) {
        heard.warnedAt = Date.now(); // at most every 8 seconds, so it does not nag
        speak("Keep your arm and upper body in view of the camera.");
      }
      heard.attempts = Math.max(heard.attempts, attempts);
    },
    [speak],
  );

  const start = useCallback(async () => {
    if (!side) return;
    stopLoop();
    const run = runRef.current;
    draftedRef.current = false;
    heardRef.current = { phase: "", reps: 0, attempts: 0, warnedAt: 0 };
    setError("");
    setReps(0);
    setAngle(null);
    setPose([]);
    setJointIds([]);
    setFeedback("Opening your camera…");
    setPhase("STARTING");
    try {
      if (!navigator.mediaDevices?.getUserMedia)
        throw new Error("Camera access needs localhost or HTTPS.");
      const media = await navigator.mediaDevices.getUserMedia({
        video: { width: 640, height: 480 },
        audio: false,
      });
      if (run !== runRef.current) {
        media.getTracks().forEach((track) => track.stop());
        return;
      }
      streamRef.current = media;
      const video = videoRef.current;
      if (!video) throw new Error("The camera view is not ready. Please try again.");
      video.srcObject = media;
      await video.play();
      setFeedback("Starting the movement analysis. The first start can take up to a minute…");
      await startAiSession({ side });
      if (run !== runRef.current) {
        abortAiSession();
        return;
      }

      // 640x480 JPEG frames, not mirrored, one request in flight at a time.
      const canvas = document.createElement("canvas");
      canvas.width = 640;
      canvas.height = 480;
      const ctx = canvas.getContext("2d");
      let outageSince: number | null = null;

      const nextFrame = async () => {
        if (run !== runRef.current || pausedRef.current) return;
        const began = performance.now();
        try {
          const element = videoRef.current;
          if (!ctx || !element?.videoWidth || !streamRef.current?.active)
            throw new Error("The camera stopped. Please start again.");
          const scale = Math.min(640 / element.videoWidth, 480 / element.videoHeight);
          const w = element.videoWidth * scale;
          const h = element.videoHeight * scale;
          ctx.fillStyle = "black";
          ctx.fillRect(0, 0, 640, 480);
          ctx.drawImage(element, (640 - w) / 2, (480 - h) / 2, w, h);
          const toJpeg = (quality: number) =>
            new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/jpeg", quality));
          let jpeg = await toJpeg(0.7);
          if (jpeg && jpeg.size > 256 * 1024) jpeg = await toJpeg(0.4);
          if (!jpeg || jpeg.size > 256 * 1024) throw new Error("Could not capture a camera frame.");
          const result = await sendAiFrame(jpeg);
          if (run !== runRef.current) return;

          outageSince = null;
          setLink(performance.now() - began > 1500 ? "slow" : "live");
          const next = SERVER_PHASE[result.phase] ?? "COUNT";
          setPhase(next);
          setReps(result.rep_count);
          setAngle(result.joint_angle == null ? null : Math.round(result.joint_angle));
          setFeedback(result.feedback);
          setPose(result.landmarks);
          if (result.joint_ids) setJointIds(result.joint_ids);
          announce(next, result);
          if (TERMINAL.has(next)) {
            releaseCamera();
            return;
          }
          timerRef.current = window.setTimeout(
            () => void nextFrame(),
            Math.max(10, 60 - (performance.now() - began)),
          );
        } catch (reason) {
          if (run !== runRef.current) return;
          const status = reason instanceof ApiError ? reason.status : -1;
          if (status === 429) {
            timerRef.current = window.setTimeout(() => void nextFrame(), 500);
            return;
          }
          if (status === 0) {
            const since = outageSince ?? (outageSince = Date.now());
            if (Date.now() - since < OUTAGE_LIMIT_MS) {
              setLink("reconnecting");
              const wait = Math.min(
                5000,
                500 * 2 ** Math.min(4, Math.floor((Date.now() - since) / 2000)),
              );
              timerRef.current = window.setTimeout(() => void nextFrame(), wait);
              return;
            }
          }
          stopLoop();
          releaseCamera();
          abortAiSession();
          setPhase("READY");
          setError(
            reason instanceof Error ? reason.message : "The connection to the server failed.",
          );
        }
      };
      pausedRef.current = false;
      setPaused(false);
      void nextFrame();
      resumeRef.current = () => void nextFrame();
    } catch (reason) {
      if (run !== runRef.current) return;
      stopLoop();
      releaseCamera();
      abortAiSession();
      setPhase("READY");
      setError(
        reason instanceof DOMException && reason.name === "NotAllowedError"
          ? "We couldn’t open your camera. Allow camera access in your browser and try again."
          : reason instanceof Error
            ? reason.message
            : "Could not start the exercise.",
      );
    }
  }, [announce, releaseCamera, side, stopLoop]);

  const togglePause = () => {
    const next = !pausedRef.current;
    pausedRef.current = next;
    setPaused(next);
    if (!next) resumeRef.current();
  };

  const startOver = () => {
    stopLoop();
    releaseCamera();
    abortAiSession();
    void start();
  };

  const finish = async () => {
    stopLoop();
    releaseCamera();
    if (reps === 0) {
      abortAiSession();
      await navigate({ to: "/patient" });
      return;
    }
    setSaving(true);
    try {
      await createDraftSession(patientId, prescription.exercise, reps);
      draftedRef.current = true;
      await navigate({ to: "/patient/results" });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not prepare your summary.");
    } finally {
      setSaving(false);
    }
  };

  // Skeleton overlay: landmarks are normalised to the 640x480 frame sent to the
  // server; map them onto the mirrored, object-cover video on screen.
  useEffect(() => {
    const canvas = canvasRef.current;
    const video = videoRef.current;
    if (!canvas || !video) return;
    const context = canvas.getContext("2d");
    if (!context) return;
    const ratio = window.devicePixelRatio || 1;
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    canvas.width = width * ratio;
    canvas.height = height * ratio;
    context.setTransform(ratio, 0, 0, ratio, 0, 0);
    context.clearRect(0, 0, width, height);
    const vw = video.videoWidth;
    const vh = video.videoHeight;
    if (!pose.length || !vw || !vh) return;
    const s = Math.min(640 / vw, 480 / vh);
    const offX = (640 - vw * s) / 2;
    const offY = (480 - vh * s) / 2;
    const cover = Math.max(width / vw, height / vh);
    const dispX = (width - vw * cover) / 2;
    const dispY = (height - vh * cover) / 2;
    const at = new Map<number, { x: number; y: number }>();
    for (const [index, nx, ny] of pose) {
      const x = ((nx * 640 - offX) / s) * cover + dispX;
      const y = ((ny * 480 - offY) / s) * cover + dispY;
      at.set(index, { x: width - x, y }); // the preview is mirrored
    }
    // The selected arm is drawn thick and bright over a pale body, so the
    // patient can see which arm is being measured.
    const tracked = trackedJoints(jointIds, side);
    drawTrackedSkeleton(context, at, tracked.joints, tracked.side, { width, height });
  }, [pose, jointIds, side]);

  const shownAngle = angle ?? 0;
  const message =
    phase === "READY"
      ? "Stand where your whole upper body is visible, then select “I’m ready”."
      : paused
        ? "Session paused. Take a rest if you need one."
        : feedback || "Move slowly and steadily.";
  const status = paused
    ? { label: "Paused", tone: "neutral" as const }
    : link === "reconnecting"
      ? { label: "Reconnecting…", tone: "warning" as const }
      : phase === "READY" || phase === "STARTING"
        ? { label: "Getting ready", tone: "brand" as const }
        : phase === "CALIBRATE"
          ? { label: "Calibrating", tone: "info" as const }
          : link === "slow"
            ? { label: "Counting · slow connection", tone: "warning" as const }
            : { label: "Counting repetitions", tone: "good" as const };
  const progress = Math.min(100, Math.round((reps / target) * 100));

  if (phase === "CALIBRATION_FAILED")
    return (
      <TerminalCard
        icon={<RotateCcw className="size-8" />}
        title="We couldn’t detect your position. Let’s try again."
        message={
          feedback ||
          "Stand where your whole upper body is visible, then move slowly through a comfortable range."
        }
      >
        <Button size="lg" onClick={startOver}>
          <RotateCcw />
          Try again
        </Button>
        <Button
          variant="outline"
          size="lg"
          onClick={() => {
            abortAiSession();
            setPhase("READY");
          }}
        >
          Back to the start
        </Button>
      </TerminalCard>
    );
  if (phase === "TRACKING_LOST")
    return (
      <TerminalCard
        icon={<CameraOff className="size-8" />}
        title="We can’t see your movement clearly"
        message="Please adjust your position so your upper body is visible, and check the lighting. You can keep the repetitions you completed or start again."
      >
        {reps > 0 ? (
          <Button size="lg" onClick={() => void finish()} loading={saving}>
            Finish with {reps} {reps === 1 ? "repetition" : "repetitions"}
          </Button>
        ) : null}
        <Button variant="outline" size="lg" onClick={startOver}>
          <RotateCcw />
          Start again
        </Button>
      </TerminalCard>
    );
  if (phase === "COMPLETE")
    return (
      <TerminalCard
        tone="good"
        icon={<CheckCircle2 className="size-8" />}
        title="Exercise complete"
        message={`You completed ${reps} ${reps === 1 ? "repetition" : "repetitions"}. Next, you’ll see a short summary and can choose whether to save it.`}
      >
        <Button size="lg" onClick={() => void finish()} loading={saving}>
          See my summary
          <ArrowRight />
        </Button>
      </TerminalCard>
    );

  return (
    <div className="page-enter mx-auto max-w-[1440px]">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm font-semibold text-role">
            {EXERCISE_LABELS[prescription.exercise]}
          </p>
          <h1 className="text-[1.75rem] font-bold tracking-tight text-heading sm:text-[2rem]">
            Live exercise
          </h1>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <span role="status" aria-live="polite">
            <StatusBadge tone={status.tone} label={status.label} />
          </span>
          <Button
            variant="outline"
            size="sm"
            aria-pressed={!muted}
            onClick={() => setMuted((value) => !value)}
          >
            {muted ? <VolumeX /> : <Volume2 />}
            {muted ? "Voice off" : "Voice on"}
          </Button>
        </div>
      </div>

      <div
        className="mb-4 flex items-center gap-3 rounded-xl border border-warning/30 bg-warning-soft px-4 py-3 text-[0.95rem]"
        role="note"
      >
        <Hand className="size-5 shrink-0 text-warning" aria-hidden="true" />
        <p>
          <strong className="font-semibold">Stop if you feel pain.</strong> This system does not
          detect pain or give a diagnosis.
        </p>
      </div>

      <div className="grid gap-5 lg:grid-cols-[minmax(0,65fr)_minmax(0,35fr)] lg:gap-6">
        <section aria-label="Movement view" className="card-surface flex overflow-hidden">
          <div className="relative aspect-[4/3] w-full bg-surface-soft lg:aspect-auto lg:min-h-[32rem]">
            <video
              ref={videoRef}
              autoPlay
              muted
              playsInline
              className="absolute inset-0 size-full -scale-x-100 object-cover"
              aria-label="Live camera preview. Video is not stored."
            />
            <canvas
              ref={canvasRef}
              className="absolute inset-0 size-full"
              role="img"
              aria-label={`Skeleton overlay. Your ${side} arm is highlighted. Current angle ${shownAngle} degrees.`}
            />
            {phase !== "READY" ? (
              <span className="absolute bottom-3.5 left-3.5 inline-flex items-center gap-2 rounded-full border border-border bg-card/95 px-3.5 py-1.5 text-sm font-semibold text-heading shadow-xs">
                <span
                  aria-hidden="true"
                  className="size-3 rounded-full ring-2 ring-[#0b1626]/70"
                  style={{ backgroundColor: TRACKED_ARM_COLOUR }}
                />
                Tracking your {armLabel(side ?? "right").toLowerCase()}
              </span>
            ) : null}
            {phase === "READY" ? (
              <div className="absolute inset-0 grid place-items-center p-4 text-center">
                <CameraOff className="size-10 text-muted-foreground" aria-hidden="true" />
              </div>
            ) : null}
            {paused ? (
              <div className="absolute inset-0 grid place-items-center bg-background/85 p-4 text-center backdrop-blur-sm">
                <div>
                  <Pause className="mx-auto size-10 text-role" aria-hidden="true" />
                  <p className="mt-3 text-xl font-semibold text-heading">Session paused</p>
                  <p className="mt-1 text-muted-foreground">
                    Counting has stopped. Take your time.
                  </p>
                  <Button size="lg" className="mt-4" onClick={togglePause}>
                    <Play />
                    Resume
                  </Button>
                </div>
              </div>
            ) : null}
            <span className="absolute left-3.5 top-3.5 rounded-full border border-border bg-card/95 px-3.5 py-1.5 text-sm font-medium text-heading shadow-xs">
              Live preview · frames are analysed by the PhysioAI server, video is not stored
            </span>
          </div>
        </section>

        <div className="flex flex-col gap-4" aria-label="Your progress this session">
          <section className="card-surface p-5 sm:p-6" aria-live="polite" aria-atomic="true">
            <div className="flex items-center justify-between gap-2">
              <p className="text-sm font-semibold text-muted-foreground">Repetitions</p>
              <span className="tabular rounded-full bg-role-soft px-2.5 py-0.5 text-xs font-semibold text-role">
                {progress}%
              </span>
            </div>
            <p className="tabular mt-2 text-[2.75rem] font-bold leading-none tracking-tight text-heading sm:text-[3rem]">
              {reps}
              <span className="ml-2 text-xl font-semibold text-muted-foreground">of {target}</span>
            </p>
            <div
              className="mt-4 h-3 overflow-hidden rounded-full bg-muted"
              role="progressbar"
              aria-label="Repetitions completed"
              aria-valuemin={0}
              aria-valuemax={target}
              aria-valuenow={reps}
            >
              <div
                className="h-full rounded-full bg-role transition-[width] duration-300"
                style={{ width: `${progress}%` }}
              />
            </div>
          </section>

          <div className="grid grid-cols-2 gap-4">
            <section className="card-surface p-4 sm:p-5">
              <p className="text-sm font-semibold text-muted-foreground">Current angle</p>
              <p className="tabular mt-1.5 text-[2rem] font-bold leading-none tracking-tight text-heading sm:text-[2.35rem]">
                {angle == null ? "–" : `${angle}°`}
              </p>
            </section>
            <section className="card-surface p-4 sm:p-5">
              <p className="text-sm font-semibold text-muted-foreground">Target angle</p>
              <p className="tabular mt-1.5 text-[2rem] font-bold leading-none tracking-tight text-role sm:text-[2.35rem]">
                {formatTarget(prescription.targetRom)}
              </p>
            </section>
          </div>

          <section className="card-surface p-5">
            <AngleGauge angle={shownAngle} target={prescription.targetRom} showValue={false} />
          </section>

          <section
            className="rounded-[18px] border border-role/20 bg-role-soft p-5"
            aria-live="polite"
          >
            <p className="text-xs font-semibold uppercase tracking-wide text-role">
              {phase === "CALIBRATE" ? "Calibration" : "Movement guidance"}
            </p>
            <p className="mt-1.5 text-lg font-semibold leading-snug text-heading">{message}</p>
          </section>
        </div>
      </div>

      {error ? (
        <p
          className="mt-4 rounded-lg border border-danger/25 bg-danger-soft p-3 text-[0.95rem] font-medium text-danger"
          role="alert"
        >
          {error}
        </p>
      ) : null}

      <div className="sticky bottom-0 z-20 -mx-4 mt-4 border-t border-border bg-card/95 px-4 py-3 backdrop-blur sm:mx-0 sm:rounded-2xl sm:border sm:p-4 sm:shadow-[var(--shadow-card)]">
        <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
          {phase === "READY" ? (
            <p className="text-[0.95rem] font-medium">
              {side === "left" ? "Left" : "Right"} arm ·{" "}
              <Link to="/patient/setup" className="font-semibold text-role hover:underline">
                Change
              </Link>
            </p>
          ) : (
            <span />
          )}
          <div className="grid grid-cols-2 gap-2 sm:flex">
            {phase !== "READY" ? (
              <Button
                variant="danger-outline"
                size="lg"
                onClick={() => setStopOpen(true)}
                className={cn(phase !== "COUNT" && "col-span-2")}
              >
                <Square className="size-4" fill="currentColor" />
                Stop exercise
              </Button>
            ) : null}
            {phase === "COUNT" ? (
              <Button variant="outline" size="lg" onClick={togglePause}>
                {paused ? <Play /> : <Pause />}
                {paused ? "Resume" : "Pause"}
              </Button>
            ) : null}
            {phase === "READY" ? (
              <Button size="lg" onClick={() => void start()}>
                I’m ready
                <ArrowRight />
              </Button>
            ) : null}
          </div>
        </div>
      </div>

      {stopOpen ? (
        <Modal
          tone="danger"
          title="Stop this exercise?"
          description={
            reps
              ? `You’ve completed ${reps} ${reps === 1 ? "repetition" : "repetitions"}. Nothing is saved automatically — you can review your summary before deciding.`
              : "Nothing has been recorded yet. You’ll return to your home page."
          }
          onClose={() => setStopOpen(false)}
        >
          <p className="mb-5 flex items-start gap-2 rounded-lg bg-warning-soft p-3 text-[0.95rem]">
            <Hand className="mt-0.5 size-5 shrink-0 text-warning" aria-hidden="true" />
            If you feel pain, stop now and contact your physiotherapist.
          </p>
          <div className="flex flex-col gap-3">
            <Button variant="danger" size="lg" onClick={() => void finish()} loading={saving}>
              {reps ? "Stop and review summary" : "Stop and return home"}
            </Button>
            <Button variant="outline" size="lg" onClick={() => setStopOpen(false)}>
              Keep exercising
            </Button>
          </div>
        </Modal>
      ) : null}
    </div>
  );
}

function TerminalCard({
  icon,
  title,
  message,
  children,
  tone = "brand",
}: {
  icon: React.ReactNode;
  title: string;
  message: string;
  children: React.ReactNode;
  tone?: "brand" | "good";
}) {
  return (
    <div
      className="page-enter card-surface mx-auto mt-6 max-w-xl p-7 text-center sm:mt-10 sm:p-10"
      role="status"
      aria-live="polite"
    >
      <span
        className={cn(
          "mx-auto grid size-16 place-items-center rounded-2xl",
          tone === "good" ? "bg-success-soft text-success" : "bg-role-soft text-role",
        )}
        aria-hidden="true"
      >
        {icon}
      </span>
      <h1 className="mt-6 text-balance text-2xl font-bold tracking-tight">{title}</h1>
      <p className="mt-3 text-[1.0625rem] leading-7 text-muted-foreground">{message}</p>
      <div className="mt-7 flex flex-col gap-3">{children}</div>
      <p className="mt-6 flex items-center justify-center gap-2 text-[0.95rem] text-muted-foreground">
        <Hand className="size-4 text-warning" aria-hidden="true" />
        Stop if you feel pain.
      </p>
    </div>
  );
}
