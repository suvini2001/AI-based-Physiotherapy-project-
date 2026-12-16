import { Link, Outlet, useNavigate, useRouterState } from "@tanstack/react-router";
import { Dumbbell, Home, LineChart, LogOut, Mail, Settings, ShieldAlert } from "lucide-react";
import { signOut } from "@/api";
import { RequireRole, useAuth } from "@/components/auth";
import { Avatar, Brand, DemoLabel, PrototypeFooter } from "@/components/shared";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

const sidebarLinks = [
  { to: "/patient", label: "Home", icon: Home, exact: true },
  { to: "/patient/setup", label: "My exercises", icon: Dumbbell },
  { to: "/patient/progress", label: "My progress", icon: LineChart },
  { to: "/patient/messages", label: "Messages", icon: Mail },
  { to: "/patient/settings", label: "Settings", icon: Settings },
] as const;

const mobileTabs = [
  { to: "/patient", label: "Home", icon: Home, exact: true },
  { to: "/patient/progress", label: "Progress", icon: LineChart },
  { to: "/patient/messages", label: "Messages", icon: Mail },
  { to: "/patient/settings", label: "Settings", icon: Settings },
] as const;

export function PatientLayout() {
  return (
    <RequireRole role="patient">
      <PatientShell />
    </RequireRole>
  );
}

function isActive(pathname: string, to: string, exact?: boolean) {
  const normalized = pathname.replace(/\/$/, "") || "/";
  if (exact) return normalized === to;
  if (to === "/patient/setup" && normalized.startsWith("/patient/results")) return false;
  return normalized.startsWith(to);
}

function routeContext(pathname: string) {
  const normalized = pathname.replace(/\/$/, "") || "/";
  if (normalized === "/patient") return "Home";
  if (normalized.startsWith("/patient/setup")) return "Exercise setup";
  if (normalized.startsWith("/patient/results")) return "Session summary";
  if (normalized.startsWith("/patient/progress")) return "My progress";
  if (normalized.startsWith("/patient/messages")) return "Messages";
  if (normalized.startsWith("/patient/settings")) return "Settings";
  return "Patient portal";
}

function PatientShell() {
  const auth = useAuth();
  const navigate = useNavigate();
  const pathname = useRouterState({ select: (state) => state.location.pathname });
  // During an active exercise the workspace is distraction-free: no navigation,
  // only the in-page Stop control (which confirms before leaving).
  const focusMode = pathname.startsWith("/patient/exercise");
  const firstName = auth.name.split(" ")[0] ?? auth.name;

  const logout = async () => {
    await signOut();
    await navigate({ to: "/" });
  };

  return (
    <div className={cn("patient-theme min-h-screen bg-background", !focusMode && "lg:flex")}>
      {!focusMode ? (
        <aside className="no-print sticky top-0 hidden h-screen w-[16.75rem] shrink-0 flex-col border-r border-border bg-card lg:flex">
          <Link
            to="/patient"
            aria-label="PhysioAI patient home"
            className="mx-3 mt-4 flex h-16 items-center rounded-xl px-3"
          >
            <Brand label="Patient portal" />
          </Link>
          <div className="mx-6 my-3 h-px bg-border" />
          <nav aria-label="Patient navigation" className="space-y-1.5 px-3">
            {sidebarLinks.map((item) => {
              const active = isActive(pathname, item.to, "exact" in item ? item.exact : false);
              const Icon = item.icon;
              return (
                <Link
                  key={item.to}
                  to={item.to}
                  aria-current={active ? "page" : undefined}
                  className={cn(
                    "relative flex min-h-12 items-center gap-3 rounded-xl px-3.5 text-[0.95rem] font-medium transition-colors duration-200",
                    active
                      ? "bg-role-soft font-semibold text-role"
                      : "text-muted-foreground hover:bg-role-soft/60 hover:text-heading",
                  )}
                >
                  {active ? (
                    <span
                      className="absolute inset-y-2.5 left-0 w-1 rounded-full bg-role"
                      aria-hidden="true"
                    />
                  ) : null}
                  <Icon
                    className={cn("size-5 shrink-0", active && "text-role")}
                    aria-hidden="true"
                  />
                  {item.label}
                </Link>
              );
            })}
          </nav>

          <div className="mt-auto border-t border-border p-4">
            <div className="flex items-center gap-3 rounded-xl border border-border/80 bg-surface-soft p-3">
              <Avatar name={auth.name} className="size-10 text-xs" />
              <div className="min-w-0">
                <p className="truncate text-sm font-semibold text-heading">{auth.name}</p>
                <p className="truncate text-xs text-muted-foreground">
                  Patient · {auth.code ?? auth.userId}
                </p>
              </div>
            </div>
            <Button
              variant="ghost"
              className="mt-2 w-full justify-start px-3.5 text-[0.95rem] font-medium text-muted-foreground"
              onClick={() => void logout()}
            >
              <LogOut />
              Sign out
            </Button>
          </div>
        </aside>
      ) : null}

      <div className="flex min-w-0 flex-1 flex-col">
        {!focusMode ? (
          <header className="no-print sticky top-0 z-30 hidden h-16 items-center justify-between gap-4 border-b border-border bg-card/90 px-10 backdrop-blur supports-[backdrop-filter]:bg-card/80 lg:flex">
            <nav aria-label="Breadcrumb" className="flex items-center gap-2 text-sm">
              <Link
                to="/patient"
                className="font-medium text-muted-foreground transition-colors hover:text-role"
              >
                Patient portal
              </Link>
              <span className="text-border" aria-hidden="true">
                /
              </span>
              <span className="font-semibold text-heading" aria-current="page">
                {routeContext(pathname)}
              </span>
            </nav>
            <DemoLabel label="Research prototype · simulated data" />
          </header>
        ) : null}
        <header
          className={cn(
            "no-print sticky top-0 z-30 border-b border-border bg-card/95 backdrop-blur supports-[backdrop-filter]:bg-card/85",
            !focusMode && "lg:hidden",
          )}
        >
          <div className="mx-auto flex h-16 max-w-[1440px] items-center justify-between gap-4 px-4 sm:h-[4.5rem] sm:px-6">
            {focusMode ? (
              <span className="flex items-center gap-3">
                <Brand compact />
                <span className="text-base font-semibold text-heading">Exercise session</span>
              </span>
            ) : (
              <Link to="/patient" aria-label="PhysioAI patient home" className="rounded-lg">
                <Brand />
              </Link>
            )}

            {focusMode ? (
              <span className="hidden items-center gap-2 text-sm font-medium text-muted-foreground sm:flex">
                <ShieldAlert className="size-4 text-warning" aria-hidden="true" />
                Stop at any time if you feel pain
              </span>
            ) : (
              <span className="flex items-center gap-2.5">
                <span className="hidden text-right leading-tight sm:block">
                  <span className="block text-sm font-semibold text-heading">{firstName}</span>
                  <span className="block text-xs text-muted-foreground">
                    Patient · {auth.code ?? auth.userId}
                  </span>
                </span>
                <Avatar name={auth.name} className="size-9 text-xs" />
                <span className="sr-only">Signed in as {auth.name}</span>
              </span>
            )}
          </div>
        </header>

        <main
          id="main-content"
          className={cn(
            "mx-auto w-full max-w-[1440px] flex-1 px-4 py-5 sm:px-6 sm:py-7",
            focusMode ? "pb-10" : "lg:px-10 lg:py-9",
          )}
        >
          <Outlet />
        </main>

        <PrototypeFooter
          className={cn(!focusMode && "mb-[calc(4.75rem+env(safe-area-inset-bottom))] lg:mb-0")}
        />
      </div>

      {!focusMode ? (
        <nav
          aria-label="Patient mobile navigation"
          className="no-print fixed inset-x-0 bottom-0 z-40 border-t border-border bg-card/95 pb-[env(safe-area-inset-bottom)] shadow-[0_-4px_16px_rgb(23_54_93/0.06)] backdrop-blur lg:hidden"
        >
          <div className="mx-auto grid max-w-lg grid-cols-4 gap-1 px-2 py-1.5">
            {mobileTabs.map((tab) => {
              const active = isActive(pathname, tab.to, "exact" in tab ? tab.exact : false);
              const Icon = tab.icon;
              return (
                <Link
                  key={tab.to}
                  to={tab.to}
                  aria-current={active ? "page" : undefined}
                  className={cn(
                    "flex min-h-[3.75rem] flex-col items-center justify-center gap-1 rounded-xl px-1 text-[0.78rem] font-medium leading-tight transition-colors duration-200",
                    active
                      ? "bg-role-soft font-semibold text-role"
                      : "text-muted-foreground hover:bg-muted",
                  )}
                >
                  <Icon
                    className="size-[1.35rem]"
                    aria-hidden="true"
                    strokeWidth={active ? 2.3 : 2}
                  />
                  {tab.label}
                </Link>
              );
            })}
          </div>
        </nav>
      ) : null}
    </div>
  );
}
