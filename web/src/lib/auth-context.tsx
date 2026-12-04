import { createContext, useCallback, useContext, useState, type ReactNode } from "react";
import type { Role } from "./contracts";
import { apiClient, getAuthToken, setAuthToken, USE_MOCKS } from "./api-client";
import { ROLE_ACTORS } from "./mock-data";

export interface AuthState {
  role: Role;
  actorId: string;
  token: string | null;
  permissions: string[];
  switching: boolean;
  error: string | null;
  switchRole: (nextRole: Role) => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [role, setRole] = useState<Role>(USE_MOCKS ? "sre" : "viewer");
  const [actorId, setActorId] = useState<string>(USE_MOCKS ? ROLE_ACTORS.sre.actorId : "Not signed in");
  const [permissions, setPermissions] = useState<string[]>(USE_MOCKS ? ROLE_ACTORS.sre.permissions : []);
  const [token, setToken] = useState<string | null>(() => {
    if (!USE_MOCKS) return null;
    const existing = getAuthToken();
    if (existing) return existing;
    const initial = `mock-jwt-sre-${ROLE_ACTORS.sre.actorId}`;
    setAuthToken(initial);
    return initial;
  });
  const [switching, setSwitching] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const switchRole = useCallback(async (nextRole: Role) => {
    setSwitching(true);
    setError(null);
    try {
      const res = await apiClient.switchRole(nextRole);
      setRole(res.role);
      setActorId(res.actor_id);
      setPermissions(res.permissions);
      setToken(res.token);
    } catch {
      setError("Role switch failed; previous session retained.");
    } finally {
      setSwitching(false);
    }
  }, []);

  return (
    <AuthContext.Provider value={{ role, actorId, token, permissions, switching, error, switchRole }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
