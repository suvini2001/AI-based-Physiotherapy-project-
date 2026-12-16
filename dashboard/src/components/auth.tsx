import { createContext, useContext, useEffect, type ReactNode } from "react";
import { useNavigate } from "@tanstack/react-router";
import { getAuth, type AuthSession, type Role } from "@/api";
import { useMockData } from "@/hooks/use-mock-data";
import { LoadingSkeleton } from "@/components/shared";

const AuthContext = createContext<AuthSession | null>(null);

export function RequireRole({ role, children }: { role: Role; children: ReactNode }) {
  const navigate = useNavigate();
  const query = useMockData(getAuth, []);
  useEffect(() => {
    if (!query.loading && (!query.data || query.data.role !== role)) {
      void navigate({
        to: role === "patient" ? "/patient/sign-in" : "/clinic/sign-in",
        replace: true,
      });
    }
  }, [navigate, query.data, query.loading, role]);
  if (query.loading)
    return (
      <div className="min-h-screen p-6">
        <LoadingSkeleton />
      </div>
    );
  if (!query.data || query.data.role !== role) return null;
  return <AuthContext.Provider value={query.data}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthSession {
  const auth = useContext(AuthContext);
  if (!auth) throw new Error("This page requires a signed-in demo user.");
  return auth;
}
