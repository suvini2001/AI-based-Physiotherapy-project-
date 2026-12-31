/**
 * Tests for the real API layer (src/api/index.ts). fetch is replaced by a fake
 * server, so these check what the dashboard sends and how it reads the replies,
 * without a running backend.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  BASE,
  createDraftSession,
  discardDraftSession,
  getAuth,
  getDraftSession,
  getPatientMessages,
  getPrescription,
  getSession,
  listPatients,
  passwordStrength,
  linkPatient,
  registerPatient,
  registerPhysio,
  requestPasswordReset,
  resetPassword,
  saveDraftSession,
  savePrescription,
  sendAiFrame,
  signInPatient,
  signInPhysio,
  startAiSession,
  updateCoaching,
  validatePassword,
} from "@/api";

type Handler = (init: RequestInit) => unknown;
let routes: Record<string, Handler>;
let calls: { method: string; path: string; init: RequestInit }[];

function reply(status: number, body: unknown) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

beforeEach(() => {
  window.localStorage.clear();
  window.sessionStorage.clear();
  routes = {};
  calls = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit = {}) => {
      const method = init.method ?? "GET";
      const path = url.replace(BASE, "");
      calls.push({ method, path, init });
      const handler = routes[`${method} ${path}`];
      if (!handler) return reply(404, { detail: "Not Found" });
      const result = handler(init);
      return result instanceof Response ? result : reply(200, result);
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

async function asClinician() {
  routes["POST /auth/login"] = () => ({
    access_token: "doc-token",
    physio: { id: "DR001", name: "Dr Silva" },
  });
  await signInPhysio("DR001", "secret");
}
async function asPatient() {
  routes["POST /patient/login-secure"] = () => ({
    access_token: "pt-token",
    patient: { id: 7, patient_id: "PT000007", name: "Nimali" },
  });
  await signInPatient("pt000007", "secret");
}
const authHeader = (i: number) =>
  (calls[i]?.init.headers as Record<string, string>)["Authorization"];

describe("passwords for new accounts", () => {
  it("needs 12 characters with letters and numbers", () => {
    expect(validatePassword("short")).toBe("Use at least 12 characters.");
    expect(validatePassword("onlylettersx")).toBe("Include both letters and numbers.");
    expect(validatePassword("PhysioDemo2026")).toBeNull();
    expect(passwordStrength("PhysioDemo2026!!").label).toBe("Very strong");
  });
});

describe("sign-in", () => {
  it("signs a physiotherapist in with the form login and sends the token afterwards", async () => {
    await asClinician();
    expect(calls[0]?.init.body).toBeInstanceOf(URLSearchParams);
    expect(await getAuth()).toMatchObject({ role: "clinic", userId: "DR001", name: "Dr Silva" });
    routes["GET /api/patients"] = () => [];
    await listPatients();
    expect(authHeader(1)).toBe("Bearer doc-token");
  });

  it("signs a patient in by upper-case ID and keeps the token for this tab only", async () => {
    await asPatient();
    expect(JSON.parse(String(calls[0]?.init.body))).toEqual({
      patient_id: "PT000007",
      password: "secret",
    });
    expect(window.sessionStorage.getItem("patient_token")).toBe("pt-token");
    expect(await getAuth()).toMatchObject({ role: "patient", userId: "7" });
  });

  it("shows the server's message for a wrong password", async () => {
    routes["POST /auth/login"] = () => reply(401, { detail: "Incorrect ID or password" });
    await expect(signInPhysio("DR001", "wrong")).rejects.toThrow("Incorrect ID or password");
  });
});

describe("clinic data", () => {
  it("maps patients and their current prescription", async () => {
    await asClinician();
    routes["GET /api/patients"] = () => [
      {
        id: 3,
        patient_id: "PT123456",
        name: "Kamal",
        dob: null,
        notes: "Left elbow",
        prescription: { exercise: "elbow_flexion", target_reps: 10, target_rom: 120 },
        assigned_to_me: true,
      },
    ];
    const [patient] = await listPatients();
    expect(patient).toMatchObject({
      id: "3",
      code: "PT123456",
      notes: "Left elbow",
      assignedPhysioId: "DR001",
    });
    expect(await getPrescription("3")).toMatchObject({
      exercise: "elbow_flexion",
      targetReps: 10,
      targetRom: 120,
    });
  });

  it("rejects prescriptions outside 1-50 reps or 10-180 degrees before calling the server", async () => {
    await asClinician();
    const base = { patientId: "3", exercise: "elbow_flexion" as const, notes: "" };
    await expect(savePrescription({ ...base, targetReps: 0, targetRom: 120 })).rejects.toThrow(
      "between 1 and 50",
    );
    await expect(savePrescription({ ...base, targetReps: 10, targetRom: 200 })).rejects.toThrow(
      "between 10 and 180",
    );
    expect(calls.filter((c) => c.path === "/api/prescriptions")).toHaveLength(0);
  });

  it("reads a session with reps, fault codes and agent insights", async () => {
    await asClinician();
    routes["GET /api/patients"] = () => [
      {
        id: 3,
        patient_id: null,
        name: "Kamal",
        dob: null,
        notes: null,
        prescription: null,
        assigned_to_me: true,
      },
    ];
    routes["GET /api/patients/3/sessions"] = () => [
      {
        id: 42,
        exercise: "elbow_flexion",
        total_reps: 2,
        mean_rom: 110.4,
        mean_quality: 0.82,
        date: "2026-12-10",
      },
    ];
    routes["GET /api/sessions/42/reps"] = () => [
      {
        rep_number: 1,
        max_angle: 140,
        min_angle: 30,
        rom: 110,
        duration_s: 3.2,
        quality_score: 85,
        faults: ["Keep your back straight"],
      },
    ];
    routes["GET /api/sessions/42/insights"] = () => ({
      id: 9,
      session_id: 42,
      coaching_status: "pending_review",
      assessment: { quality_band: "good", summary_for_physio: "Good control." },
      progress: { trend: "improving", summary_for_physio: "ROM up." },
      review: {
        needs_physio_attention: false,
        flags: [{ code: "NEW_COMPENSATION", severity: "medium" }],
      },
      coaching: { patient_message: "Keep your trunk upright.", cue_ids: ["cue_trunk_upright"] },
      agent_trace: [{ from: "coaching", to: "safety_check", reply_summary: "approve" }],
    });
    const session = await getSession("42");
    expect(session).toMatchObject({ meanQuality: 82, meanRom: 110, totalReps: 2 });
    expect(session.reps[0]).toMatchObject({ qualityScore: 85, faults: ["TRUNK_LEAN"] });
    expect(session.insights).toMatchObject({
      insightId: 9,
      assessment: { qualityBand: "good" },
      review: { flags: ["NEW_COMPENSATION (medium)"] },
      coaching: { patientMessage: "Keep your trunk upright.", status: "pending_review" },
    });
  });

  it("approves coaching through the review endpoint with the edited text", async () => {
    await asClinician();
    routes["GET /api/patients"] = () => [
      {
        id: 3,
        patient_id: null,
        name: "Kamal",
        dob: null,
        notes: null,
        prescription: null,
        assigned_to_me: true,
      },
    ];
    routes["GET /api/patients/3/sessions"] = () => [
      {
        id: 42,
        exercise: "elbow_flexion",
        total_reps: 1,
        mean_rom: 100,
        mean_quality: 80,
        date: "2026-12-10",
      },
    ];
    routes["GET /api/sessions/42/reps"] = () => [];
    routes["GET /api/sessions/42/insights"] = () => ({
      id: 9,
      session_id: 42,
      coaching_status: "pending_review",
    });
    routes["POST /api/insights/9/review"] = () => ({ ok: true });
    await updateCoaching("42", "approved", "Well done today.");
    const review = calls.find((c) => c.path === "/api/insights/9/review");
    expect(JSON.parse(String(review?.init.body))).toEqual({
      status: "approve",
      edited_message: "Well done today.",
    });
  });

  it("sends an escalation as an internal note, never as a message to the patient", async () => {
    await asClinician();
    routes["GET /api/sessions/42"] = () => ({
      id: 42,
      patient_id: 3,
      exercise: "elbow_flexion",
      total_reps: 1,
      mean_rom: 100,
      mean_quality: 80,
      date: "2026-12-10",
    });
    routes["GET /api/sessions/42/reps"] = () => [];
    routes["GET /api/sessions/42/insights"] = () => ({
      id: 9,
      session_id: 42,
      coaching_status: "pending_review",
    });
    routes["POST /api/sessions/42/feedback"] = () => reply(201, { id: 1 });
    await updateCoaching("42", "escalated", "", "Pain reported").catch(() => undefined);
    const note = calls.find((c) => c.path === "/api/sessions/42/feedback");
    expect(JSON.parse(String(note?.init.body))).toEqual({
      message: "Escalated for follow-up: Pain reported",
      internal: true,
    });
  });
});

describe("patient side", () => {
  it("shows only approved coaching and the physiotherapist's feedback", async () => {
    await asPatient();
    routes["GET /patient/me/coaching"] = () => ({ message: "Well done today.", session_id: 42 });
    routes["GET /patient/me/feedback/history"] = () => ({
      feedback: [
        {
          id: 6,
          session_id: 41,
          physio_id: "DR001",
          message: "Try 12 reps.",
          next_target_reps: 12,
          created_at: "2026-12-09T10:00:00+00:00",
        },
        {
          id: 4,
          session_id: 40,
          physio_id: "DR001",
          message: "Good first session.",
          next_target_reps: null,
          created_at: "2026-12-08T10:00:00+00:00",
        },
      ],
    });
    const messages = await getPatientMessages("7");
    expect(messages.map((m) => m.message)).toEqual([
      "Try 12 reps.",
      "Good first session.",
      "Well done today.",
    ]);
    expect(messages[0]?.nextTargetReps).toBe(12);
  });

  it("shows results after the exercise and saves only when the patient presses Save", async () => {
    await asPatient();
    routes["POST /patient/me/ai-sessions"] = () => reply(201, { session_id: "abc" });
    routes["POST /patient/me/ai-sessions/abc/frame"] = () => ({
      phase: "COUNT",
      joint_angle: 90,
      tracking: true,
      rep_count: 1,
      target_reps: 5,
      feedback: "",
      calibrated: true,
      landmarks: [],
      last_rep: {
        rep_number: 1,
        max_angle: 140,
        min_angle: 30,
        rom: 110,
        duration_s: 3,
        quality_score: 0.9,
      },
    });
    routes["POST /patient/me/ai-sessions/abc/finish"] = () => ({
      saved: true,
      session_id: 77,
      summary: {
        total_reps: 1,
        mean_rom: 110,
        mean_quality: 0.9,
        reps: [
          {
            rep_number: 1,
            max_angle: 140,
            min_angle: 30,
            rom: 110,
            duration_s: 3,
            quality_score: 0.9,
          },
        ],
      },
    });
    await startAiSession();
    await sendAiFrame(new Blob(["jpeg"], { type: "image/jpeg" }));
    const draft = await createDraftSession("7", "elbow_flexion");
    expect(draft).toMatchObject({ totalReps: 1, meanQuality: 90 });
    expect(calls.some((c) => c.path.endsWith("/finish"))).toBe(false);
    expect(await getDraftSession()).not.toBeNull();
    const saved = await saveDraftSession();
    expect(saved.id).toBe("77");
    expect(await getDraftSession()).toBeNull();
  });

  it("discarding tells the server to throw the session away", async () => {
    await asPatient();
    routes["POST /patient/me/ai-sessions"] = () => reply(201, { session_id: "xyz" });
    routes["DELETE /patient/me/ai-sessions/xyz"] = () => ({ discarded: true });
    await startAiSession();
    await createDraftSession("7", "elbow_flexion");
    await discardDraftSession();
    expect(
      calls.some((c) => c.method === "DELETE" && c.path === "/patient/me/ai-sessions/xyz"),
    ).toBe(true);
    expect(await getDraftSession()).toBeNull();
  });
});

/** Made-up value generated per run, so no password-like text is stored in the code. */
function fakeSecret(): string {
  return `Tt${Math.random().toString(36).slice(2, 10)}123`;
}

describe("clinician sign-up", () => {
  it("sends name, password and specialty, then signs the new clinician in", async () => {
    const secret = fakeSecret();
    routes["POST /auth/register"] = (init) => {
      const body = JSON.parse(String(init.body)) as Record<string, string>;
      expect(body).toEqual({
        name: "Fictional Clinician",
        password: secret,
        specialty: "Sports",
      });
      return reply(201, {
        access_token: "tok-new",
        physio: { id: "DR123456", name: "Fictional Clinician", specialty: "Sports" },
      });
    };
    const result = await registerPhysio(" Fictional Clinician ", secret, " Sports ");
    expect(result.id).toBe("DR123456");
    expect(await getAuth()).toMatchObject({ role: "clinic", userId: "DR123456" });
    expect(window.localStorage.getItem("physio_token")).toBe("tok-new");
  });

  it("checks the password before calling the server", async () => {
    await expect(registerPhysio("Fictional Clinician", "short")).rejects.toThrow("12 characters");
    expect(calls).toHaveLength(0);
  });
});

describe("patient account", () => {
  it("links a patient with the code the patient made (and nothing else)", async () => {
    await asClinician();
    routes["POST /api/patients/link"] = (init) => {
      expect(JSON.parse(String(init.body))).toEqual({ code: "abcd-2345" });
      return { id: 9, patient_id: "PT000009", name: "Fictional" };
    };
    expect(await linkPatient(" abcd-2345 ")).toEqual({
      id: "9",
      code: "PT000009",
      name: "Fictional",
    });
    await expect(linkPatient("abc")).rejects.toThrow("8-character");
  });

  it("asks for a reset link without sending any sign-in", async () => {
    await asClinician(); // even when someone is signed in on this browser
    routes["POST /auth/patient/forgot-password"] = (init) => {
      expect(JSON.parse(String(init.body))).toEqual({ identifier: "PT000009" });
      expect(new Headers(init.headers).get("Authorization")).toBeNull();
      return reply(202, { detail: "If that account has an email address, we sent a link." });
    };
    expect(await requestPasswordReset(" PT000009 ")).toContain("If that account");
  });

  it("checks the new password before using the reset link", async () => {
    await expect(resetPassword("t".repeat(40), "short")).rejects.toThrow("12 characters");
    expect(calls).toHaveLength(0);
    const secret = fakeSecret();
    routes["POST /auth/patient/reset-password"] = (init) => {
      expect(JSON.parse(String(init.body))).toEqual({
        token: "t".repeat(40),
        new_password: secret,
      });
      return { status: "ok", patient_id: "PT000009" };
    };
    expect(await resetPassword("t".repeat(40), secret)).toBe("PT000009");
  });

  it("needs an email address to register", async () => {
    const secret = fakeSecret();
    await expect(registerPatient("Fictional Person", secret, "English", "nope")).rejects.toThrow(
      "valid email",
    );
    expect(calls).toHaveLength(0);
  });
});
