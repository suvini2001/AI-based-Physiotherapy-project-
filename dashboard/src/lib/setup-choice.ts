/** What the patient agreed to and chose on the setup page. Lasts for this tab only. */
export const SETUP_KEY = "physioai.setup.v1";

export type Arm = "left" | "right";

export function saveSetupArm(arm: Arm) {
  window.sessionStorage.setItem(SETUP_KEY, arm);
}

/** null means the patient has not agreed on the setup page yet. */
export function readSetupArm(): Arm | null {
  if (typeof window === "undefined") return null;
  const arm = window.sessionStorage.getItem(SETUP_KEY);
  return arm === "left" || arm === "right" ? arm : null;
}
