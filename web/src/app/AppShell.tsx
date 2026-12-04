import type { ReactNode } from "react";
import { useTheme } from "./theme-provider";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import {
  Activity,
  Bell,
  Bot,
  Boxes,
  CheckCircle2,
  ClipboardCheck,
  FileSearch,
  FlaskConical,
  HeartPulse,
  LayoutDashboard,
  Network,
  ShieldAlert,
} from "lucide-react";
import type { AutonomyLevel, Role } from "@/lib/contracts";
import { USE_MOCKS } from "@/lib/api-client";
import { useAuth } from "@/lib/auth-context";
import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Select, Separator } from "@/components/ui/primitives";
import { DegradedBanner } from "@/components/StateViews";

export interface NavItem {
  to: string;
  label: string;
  icon: typeof Activity;
}

export const NAV_ITEMS: NavItem[] = [
  { to: "/", label: "Overview", icon: Activity },
  { to: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { to: "/topology", label: "Service Map", icon: Network },
  { to: "/incidents", label: "Incidents", icon: ShieldAlert },
  { to: "/plans", label: "Plans & Approvals", icon: ClipboardCheck },
  { to: "/agent", label: "Agent Control", icon: Bot },
  { to: "/verification", label: "Verification", icon: CheckCircle2 },
  { to: "/scenario-lab", label: "Scenario Lab", icon: FlaskConical },
  { to: "/health", label: "Platform Health", icon: HeartPulse },
  { to: "/learning-audit", label: "Learning & Audit", icon: FileSearch },
  { to: "/notifications", label: "Notifications", icon: Bell },
  { to: "/extensions", label: "Extensions", icon: Boxes },
];

const ROLES: Role[] = [
  "sre",
  "platform_engineer",
  "service_owner",
  "engineering_manager",
  "viewer",
  "security_reviewer",
];

export interface AppShellProps {
  children: ReactNode;
  autonomyLevel?: AutonomyLevel;
  killSwitchActive?: boolean;
  degradedReason?: string | null;
}

export function AppShell({
  children,
  autonomyLevel = "L1",
  killSwitchActive = false,
  degradedReason = null,
}: AppShellProps) {
  const { role, actorId, switching, error, switchRole } = useAuth();
  const { theme, setTheme } = useTheme();
  const navigate = useNavigate();
  const location = useLocation();

  return (
    <div className="flex min-h-screen bg-background text-foreground">
      <aside className="flex w-64 shrink-0 flex-col border-r border-border bg-card p-4">
        <div className="mb-4">
          <div className="text-sm font-bold tracking-tight">CHA-BAGAN OPS AI</div>
          <div className="text-xs text-muted-foreground">Kolapata Pay SRE Command</div>
        </div>
        <Separator className="mb-3" />
        <nav className="flex flex-1 flex-col gap-1" aria-label="Primary navigation">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.to === "/"}
                className={({ isActive }) =>
                  cn(
                    "flex items-center gap-2 rounded-md px-3 py-2 text-sm transition-colors",
                    isActive
                      ? "bg-primary text-primary-foreground"
                      : "text-muted-foreground hover:bg-accent hover:text-accent-foreground",
                  )
                }
              >
                <Icon className="h-4 w-4" />
                <span>{item.label}</span>
              </NavLink>
            );
          })}
        </nav>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-border bg-card px-6 py-3">
          <div className="flex items-center gap-2">
            <Badge variant="outline" data-testid="autonomy-badge">
              Autonomy: {USE_MOCKS ? autonomyLevel : "Not connected"}
            </Badge>
            <Badge variant={killSwitchActive ? "destructive" : "secondary"}>
              {USE_MOCKS ? (killSwitchActive ? "KILL SWITCH ACTIVE (L0)" : "Kill Switch: Demo") : "Kill Switch: Unknown"}
            </Badge>
          </div>

          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => navigate("/dashboard")}
            >
              <LayoutDashboard />
              Go to Dashboard
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              aria-label="Toggle color theme"
              onClick={() => setTheme(theme === "dark" ? "light" : "dark")}
            >
              {theme === "dark" ? "Light mode" : "Dark mode"}
            </Button>
            <Badge variant="secondary" data-testid="active-role-badge">
              {actorId} ({role})
            </Badge>
            <Select
              aria-label="Switch demo role"
              value={role}
              disabled={switching}
              onChange={(e) => {
                void switchRole(e.target.value as Role);
              }}
            >
              {ROLES.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </Select>
          </div>
        </header>

        <main className="flex-1 space-y-4 p-6">
          <div role="status" className="rounded-md border border-border bg-muted p-3 text-sm">
            {USE_MOCKS ? "DEMO MODE — synthetic data; no live remediation." : "CONNECTED API MODE — operational data; fixture recovery is explicitly simulated."}
          </div>
          {error ? <DegradedBanner reason={error} /> : null}
          {degradedReason ? <DegradedBanner reason={degradedReason} /> : null}
          <div key={location.pathname} className="page-enter space-y-4">
            {children}
          </div>
        </main>
      </div>
    </div>
  );
}
