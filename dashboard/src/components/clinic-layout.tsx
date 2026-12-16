import { useEffect, useState } from "react";
import { Link, Outlet, useNavigate, useRouterState } from "@tanstack/react-router";
import {
  Bell,
  ClipboardList,
  FileText,
  LayoutDashboard,
  LogOut,
  Menu,
  Radio,
  Search,
  Users,
  X,
} from "lucide-react";
import { signOut } from "@/api";
import { RequireRole, useAuth } from "@/components/auth";
import { Avatar, Brand, PrototypeFooter } from "@/components/shared";
import { Button } from "@/components/ui/button";
import { useMockData } from "@/hooks/use-mock-data";
import { loadPatientSummaries } from "@/lib/clinic-data";
import { cn } from "@/lib/utils";

const items = [
  { to: "/clinic", label: "Overview", icon: LayoutDashboard, exact: true },
  { to: "/clinic/patients", label: "Patients", icon: Users },
  { to: "/clinic/monitor", label: "Live monitor", icon: Radio },
  { to: "/clinic/reports", label: "Reports", icon: FileText },
  { to: "/clinic/audit", label: "Audit log", icon: ClipboardList },
] as const;

export function ClinicLayout() {
  return (
    <RequireRole role="clinic">
      <ClinicShell />
    </RequireRole>
  );
}

function isActive(pathname: string, item: (typeof items)[number]) {
  const normalized = pathname.replace(/\/$/, "") || "/";
  if ("exact" in item && item.exact) return normalized === item.to;
  // Session reviews belong to the Patients area.
  if (item.to === "/clinic/patients" && normalized.startsWith("/clinic/sessions")) return true;
  return normalized.startsWith(item.to);
}

function routeContext(pathname: string) {
  const normalized = pathname.replace(/\/$/, "") || "/";
  if (normalized === "/clinic") return "Clinical overview";
  if (normalized.startsWith("/clinic/sessions")) return "Session review";
  if (normalized.startsWith("/clinic/patients/")) return "Patient record";
  if (normalized.startsWith("/clinic/patients")) return "Patient management";
  if (normalized.startsWith("/clinic/monitor")) return "Live monitor";
  if (normalized.startsWith("/clinic/reports")) return "Progress reports";
  if (normalized.startsWith("/clinic/audit")) return "Audit log";
  return "Clinician workspace";
}

function ClinicShell() {
  const auth = useAuth();
  const pathname = useRouterState({ select: (state) => state.location.pathname });
  const navigate = useNavigate();
  const [menuOpen, setMenuOpen] = useState(false);
  const summaries = useMockData(loadPatientSummaries);
  const pendingCount =
    summaries.data
      ?.flatMap((s) => s.sessions)
      .filter((s) => s.insights.coaching.status === "pending_review").length ?? 0;

  const logout = async () => {
    await signOut();
    await navigate({ to: "/" });
  };
  useEffect(() => setMenuOpen(false), [pathname]);

  return (
    <div className="clinic-theme min-h-screen bg-background lg:flex">
      <aside className="no-print sticky top-0 hidden h-screen w-[17rem] shrink-0 flex-col border-r border-border bg-card lg:flex">
        <Link
          to="/clinic"
          className="mx-3 mt-4 flex h-16 items-center rounded-xl px-3"
          aria-label="PhysioAI clinician overview"
        >
          <Brand label="Clinician workspace" />
        </Link>
        <div className="mx-6 my-3 h-px bg-border" />
        <ClinicNav pathname={pathname} pendingCount={pendingCount} />
        <div className="mt-auto border-t border-border p-4">
          <div className="flex items-center gap-3 rounded-xl border border-border/80 bg-surface-soft p-3">
            <Avatar name={auth.name} className="bg-navy text-white dark:text-background" />
            <div className="min-w-0">
              <p className="truncate text-sm font-semibold text-heading">{auth.name}</p>
              <p className="truncate text-xs text-muted-foreground">
                Physiotherapist · {auth.userId}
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

      <div className="flex min-w-0 flex-1 flex-col">
        {/* Desktop enterprise top bar */}
        <header className="no-print sticky top-0 z-30 hidden h-[4.5rem] items-center justify-between gap-4 border-b border-border bg-card/95 px-10 backdrop-blur supports-[backdrop-filter]:bg-card/85 lg:flex">
          <div className="flex items-center gap-2 text-sm">
            <span className="font-medium text-muted-foreground">PhysioAI Clinic</span>
            <span className="text-border" aria-hidden="true">
              /
            </span>
            <span className="font-semibold text-heading">{routeContext(pathname)}</span>
          </div>
          <div className="flex items-center gap-3">
            <Link
              to="/clinic/patients"
              className="inline-flex min-h-10 items-center gap-2 rounded-xl border border-border bg-surface-soft px-3.5 text-sm font-medium text-muted-foreground transition-colors hover:border-border-hover hover:bg-role-soft hover:text-heading"
            >
              <Search className="size-4" aria-hidden="true" />
              Find patient
            </Link>
            <Link
              to="/clinic"
              hash="pending-reviews"
              className="relative inline-flex min-h-10 items-center gap-2 rounded-xl border border-border bg-card px-3.5 text-sm font-medium text-heading transition-colors hover:border-border-hover hover:bg-role-soft"
              aria-label={
                pendingCount
                  ? `${pendingCount} pending coaching reviews`
                  : "No pending coaching reviews"
              }
            >
              <Bell className="size-4 text-role" aria-hidden="true" />
              <span>Reviews</span>
              <span
                className={cn(
                  "tabular inline-flex min-w-6 items-center justify-center rounded-full px-1.5 py-0.5 text-xs font-semibold",
                  pendingCount ? "bg-warning-soft text-warning" : "bg-success-soft text-success",
                )}
              >
                {pendingCount}
              </span>
            </Link>
          </div>
        </header>

        {/* Mobile / tablet header */}
        <header className="no-print sticky top-0 z-30 border-b border-border bg-card/95 backdrop-blur lg:hidden">
          <div className="flex h-16 items-center justify-between gap-3 px-4 sm:px-6">
            <Link to="/clinic" aria-label="PhysioAI clinician overview" className="rounded-lg">
              <Brand label="Clinician workspace" />
            </Link>
            <Button
              variant="outline"
              size="sm"
              aria-expanded={menuOpen}
              aria-controls="clinic-mobile-menu"
              onClick={() => setMenuOpen((open) => !open)}
            >
              {menuOpen ? <X /> : <Menu />}
              Menu
            </Button>
          </div>
          {menuOpen ? (
            <div
              id="clinic-mobile-menu"
              className="border-t border-border bg-card px-3 pb-4 pt-3 shadow-[var(--shadow-raised)]"
            >
              <ClinicNav pathname={pathname} pendingCount={pendingCount} />
              <div className="mx-3 mt-3 flex items-center justify-between gap-3 border-t border-border pt-3">
                <span className="min-w-0 text-sm">
                  <span className="block truncate font-semibold text-heading">{auth.name}</span>
                  <span className="block text-xs text-muted-foreground">{auth.userId}</span>
                </span>
                <Button variant="outline" size="sm" onClick={() => void logout()}>
                  <LogOut />
                  Sign out
                </Button>
              </div>
            </div>
          ) : null}
        </header>

        <main
          id="main-content"
          className="mx-auto w-full max-w-[1440px] flex-1 px-4 py-6 sm:px-6 sm:py-7 lg:px-10 lg:py-9"
        >
          <Outlet />
        </main>
        <PrototypeFooter />
      </div>
    </div>
  );
}

function ClinicNav({ pathname, pendingCount }: { pathname: string; pendingCount: number }) {
  return (
    <nav aria-label="Clinician navigation" className="space-y-1.5 px-3">
      {items.map((item) => {
        const active = isActive(pathname, item);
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
                className="absolute inset-y-2 left-0 w-1 rounded-full bg-role"
                aria-hidden="true"
              />
            ) : null}
            <Icon className={cn("size-5 shrink-0", active && "text-role")} aria-hidden="true" />
            <span className="flex-1">{item.label}</span>
            {item.to === "/clinic" && pendingCount > 0 ? (
              <span className="tabular rounded-full bg-warning-soft px-2 py-0.5 text-xs font-semibold text-warning">
                {pendingCount}
              </span>
            ) : null}
          </Link>
        );
      })}
    </nav>
  );
}
