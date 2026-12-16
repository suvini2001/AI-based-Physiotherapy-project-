/**
 * Central registry of imagery used in PhysioAI.
 *
 * Photographs are licensed Pexels assets stored locally as optimized WebP
 * files under /public/images/ (see /ASSET_CREDITS.md). The patient welcome
 * illustration is AI-generated artwork supplied by the project team.
 *
 * Do not hotlink external images, do not describe stock-photo subjects as
 * real PhysioAI patients or clinicians, and never place photography inside the
 * live exercise screen.
 */
export interface BrandImage {
  src: string;
  alt: string;
  width: number;
  height: number;
}

export const IMAGES = {
  landingHero: {
    src: "/images/landing-hero.webp",
    alt: "A physiotherapist in light-blue clinical scrubs guiding a seated patient through an upper-body movement exercise in a bright clinic room.",
    width: 612,
    height: 408,
  },
  patientHome: {
    src: "/images/patient-home.webp",
    alt: "A woman in comfortable clothing seated on a sofa in a bright living room, looking at a tablet before a home session.",
    width: 444,
    height: 612,
  },
  patientWelcome: {
    src: "/images/physio-guidance-illustration.webp",
    alt: "Illustration of a physiotherapist gently supporting an older man’s arm as he lifts it to the side while seated in a bright treatment room.",
    width: 1200,
    height: 900,
  },
  patientSignIn: {
    src: "/images/patient-login.webp",
    alt: "A smiling older adult seated comfortably at home in a bright living room.",
    width: 554,
    height: 554,
  },
  clinicianSignIn: {
    src: "/images/clinician-login.webp",
    alt: "A clinician in a white coat and light-blue shirt reviewing information on a laptop at a clean clinic desk.",
    width: 547,
    height: 365,
  },
} as const satisfies Record<string, BrandImage>;
