import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import {
  Outlet,
  Link,
  createRootRouteWithContext,
  useRouter,
  HeadContent,
  Scripts,
  type ErrorComponentProps,
} from "@tanstack/react-router";
import { useEffect, type ReactNode } from "react";
import { Toaster } from "sonner";
import appCss from "../styles.css?url";
import { reportLovableError } from "../lib/lovable-error-reporting";
import { getAuth, getSettings, type PatientSettings } from "@/api";

function applySettings(settings: PatientSettings | null) {
  const root = document.documentElement;
  // The default experience is always the light blue-and-white theme; dark mode is opt-in.
  root.classList.toggle("dark", settings?.darkMode ?? false);
  root.classList.toggle("high-contrast", settings?.highContrast ?? false);
  root.classList.toggle("reduce-motion", settings?.reduceMotion ?? false);
  root.classList.toggle("text-large", settings?.textLarge ?? false);
  root.lang =
    settings?.language === "Sinhala" ? "si" : settings?.language === "Tamil" ? "ta" : "en";
}

function NotFoundComponent() {
  return (
    <main id="main-content" className="grid min-h-screen place-items-center bg-background px-5">
      <div className="max-w-md text-center">
        <p className="text-6xl font-bold tracking-tight text-role">404</p>
        <h1 className="mt-4 text-2xl font-semibold">We couldn’t find that page</h1>
        <p className="mt-2 leading-7 text-muted-foreground">
          The page may have moved. You can return to the PhysioAI welcome page and choose your
          portal.
        </p>
        <Link
          to="/"
          className="mt-6 inline-flex min-h-12 items-center rounded-lg bg-role px-5 font-semibold text-role-foreground hover:bg-role-strong"
        >
          Go to the welcome page
        </Link>
      </div>
    </main>
  );
}

function ErrorComponent({ error, reset }: ErrorComponentProps) {
  console.error(error);
  const router = useRouter();
  useEffect(() => {
    reportLovableError(error, { boundary: "tanstack_root_error_component" });
  }, [error]);
  return (
    <main id="main-content" className="grid min-h-screen place-items-center bg-background px-5">
      <div className="max-w-md text-center">
        <h1 className="text-2xl font-semibold">This page did not load</h1>
        <p className="mt-2 text-muted-foreground">
          Try loading it again, or return to the welcome page.
        </p>
        <div className="mt-6 flex justify-center gap-3">
          <button
            onClick={() => {
              void router.invalidate();
              reset();
            }}
            className="min-h-12 rounded-lg bg-role px-5 font-semibold text-role-foreground hover:bg-role-strong"
          >
            Try again
          </button>
          <a
            href="/"
            className="inline-flex min-h-12 items-center rounded-lg border border-input bg-card px-5 font-semibold"
          >
            Go home
          </a>
        </div>
      </div>
    </main>
  );
}

export const Route = createRootRouteWithContext<{ queryClient: QueryClient }>()({
  head: () => ({
    meta: [
      { charSet: "utf-8" },
      { name: "viewport", content: "width=device-width, initial-scale=1" },
      { title: "PhysioAI — Small steps. Meaningful progress." },
      {
        name: "description",
        content:
          "PhysioAI: your physiotherapy journey, supported by technology and guided by your physiotherapist. Research prototype — not a medical device.",
      },
      { name: "theme-color", content: "#2563B8" },
      { name: "application-name", content: "PhysioAI" },
      { name: "apple-mobile-web-app-title", content: "PhysioAI" },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
    links: [
      { rel: "stylesheet", href: appCss },
      { rel: "icon", href: "/physioai-icon.svg", type: "image/svg+xml" },
      { rel: "apple-touch-icon", href: "/apple-touch-icon.png" },
      { rel: "icon", href: "/favicon.ico", sizes: "any" },
      { rel: "manifest", href: "/manifest.webmanifest" },
    ],
  }),
  shellComponent: RootShell,
  component: RootComponent,
  notFoundComponent: NotFoundComponent,
  errorComponent: ErrorComponent,
});

function RootShell({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <head>
        <HeadContent />
      </head>
      <body>
        {children}
        <Scripts />
      </body>
    </html>
  );
}

function RootComponent() {
  const { queryClient } = Route.useRouteContext();
  useEffect(() => {
    if (import.meta.env.PROD && "serviceWorker" in navigator) {
      void navigator.serviceWorker.register("/sw.js").catch(() => undefined);
    }
  }, []);
  useEffect(() => {
    let active = true;
    void getAuth().then(async (auth) => {
      if (!active) return;
      applySettings(auth?.role === "patient" ? await getSettings(auth.userId) : null);
    });
    const listener = (event: Event) =>
      applySettings((event as CustomEvent<PatientSettings>).detail);
    window.addEventListener("physioai-settings", listener);
    return () => {
      active = false;
      window.removeEventListener("physioai-settings", listener);
    };
  }, []);
  return (
    <QueryClientProvider client={queryClient}>
      <a
        href="#main-content"
        className="no-print fixed left-4 top-3 z-[100] -translate-y-24 rounded-lg bg-role px-4 py-3 font-semibold text-role-foreground shadow-lg focus:translate-y-0"
      >
        Skip to main content
      </a>
      <Outlet />
      <Toaster
        position="top-center"
        toastOptions={{
          style: {
            borderRadius: 14,
            border: "1px solid var(--color-border)",
            background: "var(--color-card)",
            color: "var(--color-foreground)",
            fontSize: "0.95rem",
          },
        }}
      />
    </QueryClientProvider>
  );
}
