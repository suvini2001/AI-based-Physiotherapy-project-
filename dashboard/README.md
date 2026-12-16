# PhysioAI

**Small steps. Meaningful progress.**
Your physiotherapy journey, supported by technology and guided by your physiotherapist.

PhysioAI is a research prototype for guided home physiotherapy with physiotherapist-reviewed guidance. It is **not a medical device**. All patient records are fictional, movement tracking is simulated, and data is stored only in the browser.

## Portals

- **Patient portal** (`/patient`) — today’s prescribed exercise, three-step camera setup, live exercise with simulated tracking, session summary, progress and approved messages.
- **Physiotherapist portal** (`/clinic`) — overview, patients, patient records and prescriptions, AI-assisted session review (human approval required), simulated live monitor, printable A4 reports and the audit log.

Demo access is available on both sign-in pages. Manual demo sign-in: `PT1042 / PhysioDemo2026` (patient) and `DR001 / ClinicDemo2026` (physiotherapist).

## Development

```sh
npm install    # or: bun install
npm run dev
npm run build
npm run lint
npm run test
```

Stack: React 19, TypeScript, TanStack Start/Router, Tailwind CSS v4, Radix UI, Lucide, Recharts, Vite, PWA.

## Design system

All colour, radius, shadow and type decisions live in `src/styles.css` as tokens. Shared building blocks (brand, page headers, status badges, metric cards, empty/error/loading states, step indicator, notices) are in `src/components/shared.tsx`; buttons and form controls in `src/components/ui/button.tsx`; the accessible dialog in `src/components/modal.tsx`. Imagery is registered in `src/lib/images.ts` — see `ASSET_CREDITS.md`.
