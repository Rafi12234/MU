import { useEffect, useRef, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { useTheme } from "./theme-provider";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import {
  Activity,
  Bell,
  Bot,
  Boxes,
  CheckCircle2,
  ChevronRight,
  ClipboardCheck,
  FileSearch,
  FlaskConical,
  HeartPulse,
  LayoutDashboard,
  Menu,
  Network,
  Play,
  Search,
  ShieldAlert,
  Sparkles,
  X,
} from "lucide-react";
import type { AutonomyLevel, Role } from "@/lib/contracts";
import { apiClient, USE_MOCKS } from "@/lib/api-client";
import { useAuth } from "@/lib/auth-context";
import { runViewTransition } from "@/lib/view-transition";
import { cn } from "@/lib/utils";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Select, Separator } from "@/components/ui/primitives";
import { DegradedBanner } from "@/components/StateViews";
import { CommandPalette } from "@/components/CommandPalette";

export interface NavItem {
  to: string;
  label: string;
  icon: typeof Activity;
}

export const NAV_ITEMS: NavItem[] = [
  { to: "/flow", label: "Guided Flow", icon: Play },
  { to: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { to: "/", label: "Overview", icon: Activity },
  { to: "/topology", label: "Service Map", icon: Network },
  { to: "/incidents", label: "Incidents", icon: ShieldAlert },
  { to: "/plans", label: "Plans & Approvals", icon: ClipboardCheck },
  { to: "/verification", label: "Verification", icon: CheckCircle2 },
  { to: "/scenario-lab", label: "Scenario Lab", icon: FlaskConical },
  { to: "/agent", label: "Agent Control", icon: Bot },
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
  const { role, actorId, switching, error, switchRole, token } = useAuth();
  const control = useQuery({queryKey:["agent-control",token],queryFn:apiClient.getAgentControl,enabled:!USE_MOCKS&&!!token,refetchInterval:5000});
  const known = !USE_MOCKS && !control.isError && !!control.data;
  const active = known && control.data?.kill_switch_active === true;
  const { theme, setTheme } = useTheme();
  const navigate = useNavigate();
  const location = useLocation();
  const [scrolled, setScrolled] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const progressRef = useRef<HTMLDivElement | null>(null);
  const drawerRef = useRef<HTMLDialogElement | null>(null);

  useEffect(() => {
    const supportsScrollTimeline =
      typeof CSS !== "undefined" &&
      typeof CSS.supports === "function" &&
      CSS.supports("animation-timeline", "scroll()");

    const onScroll = () => {
      const nextScrolled = window.scrollY > 10;
      setScrolled((prev) => (prev === nextScrolled ? prev : nextScrolled));
      if (!supportsScrollTimeline && progressRef.current) {
        const totalH = document.documentElement.scrollHeight - window.innerHeight;
        const ratio = totalH > 0 ? Math.min(window.scrollY / totalH, 1) : 0;
        progressRef.current.style.setProperty("--scroll-progress", String(ratio));
      }
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    onScroll();
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((prev) => !prev);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  useEffect(() => {
    const dialog = drawerRef.current;
    if (!dialog) return;
    if (mobileMenuOpen) {
      if (!dialog.open) {
        if (typeof dialog.showModal === "function") {
          dialog.showModal();
        } else {
          dialog.setAttribute("open", "");
        }
      }
    } else if (dialog.open || dialog.hasAttribute("open")) {
      if (typeof dialog.close === "function") {
        dialog.close();
      } else {
        dialog.removeAttribute("open");
      }
    }
  }, [mobileMenuOpen]);

  const renderNavLinks = (onNavigate?: () => void) =>
    NAV_ITEMS.map((item, idx) => {
      const Icon = item.icon;
      return (
        <NavLink
          key={item.to}
          to={item.to}
          end={item.to === "/"}
          onClick={onNavigate}
          style={{ animationDelay: `${idx * 0.03}s` }}
          className={({ isActive }) =>
            cn(
              "sidebar-item-in group flex items-center gap-2.5 rounded-xl border px-3 py-2 text-sm font-medium transition-all duration-300",
              isActive
                ? "border-[#14b8a6]/30 bg-[#14b8a6]/12 text-[#0d9488] shadow-[0_0_20px_-8px_rgba(20,184,166,0.45)] dark:text-[#2dd4bf]"
                : "border-transparent text-muted-foreground hover:border-border/60 hover:bg-accent/40 hover:text-foreground",
            )
          }
        >
          {({ isActive }) => (
            <>
              <Icon
                className={cn(
                  "h-4 w-4 shrink-0 transition-transform duration-300 group-hover:scale-110",
                  isActive && "text-[#14b8a6] dark:text-[#2dd4bf]",
                )}
              />
              <span className="flex-1 truncate">{item.label}</span>
              {isActive ? <ChevronRight className="h-3.5 w-3.5 opacity-80" /> : null}
            </>
          )}
        </NavLink>
      );
    });

  return (
    <div className="relative flex min-h-screen bg-background text-foreground cp-grid-bg">
      {/* CareerPath ambient atmospheric glow orbs */}
      <div className="pointer-events-none fixed inset-0 overflow-hidden" aria-hidden="true">
        <div
          className="absolute -top-32 -right-20 h-[460px] w-[460px] rounded-full bg-[#14b8a6]/[.06] blur-[110px]"
          style={{ animation: "cpPulse 8s ease-in-out infinite" }}
        />
        <div
          className="absolute bottom-0 left-1/4 h-[420px] w-[420px] rounded-full bg-[#06b6d4]/[.045] blur-[110px]"
          style={{ animation: "cpFloat 10s ease-in-out infinite" }}
        />
      </div>

      {/* Desktop frosted glass sidebar */}
      <aside className="relative z-20 hidden w-64 shrink-0 flex-col border-r border-border/60 bg-card/85 p-4 backdrop-blur-2xl dark:bg-[#071015]/90 lg:flex">
        <div className="mb-4 flex items-center gap-3">
          <div className="relative flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-[#14b8a6]/25 bg-[#14b8a6]/10">
            <Sparkles className="h-5 w-5 text-[#2dd4bf]" />
            <span className="status-dot absolute -top-1 -right-1 h-2 w-2 rounded-full bg-[#2dd4bf] shadow-[0_0_10px_rgba(45,212,191,0.75)]" />
          </div>
          <div className="min-w-0">
            <div className="truncate text-sm font-black tracking-tight gradient-text">
              CHA-BAGAN OPS AI
            </div>
            <div className="truncate text-[10px] font-semibold uppercase tracking-[0.14em] text-muted-foreground">
              Kolapata Pay SRE Command
            </div>
          </div>
        </div>
        <Separator className="mb-3 opacity-60" />
        <nav className="flex flex-1 flex-col gap-1" aria-label="Primary navigation">
          {renderNavLinks()}
        </nav>
      </aside>

      {/* Mobile native top-layer <dialog> navigation drawer */}
      <dialog
        ref={drawerRef}
        aria-label="Mobile navigation"
        data-testid="mobile-nav-drawer"
        onCancel={(e) => {
          e.preventDefault();
          setMobileMenuOpen(false);
        }}
        onClick={(e) => {
          if (e.target === drawerRef.current) setMobileMenuOpen(false);
        }}
        className="mobile-drawer-dialog w-72 border-r border-border/60 bg-card p-4 text-card-foreground shadow-2xl"
      >
        {mobileMenuOpen && (
          <div className="flex h-full flex-col">
            <div className="mb-4 flex items-center justify-between gap-2">
              <div className="flex items-center gap-2.5">
                <Sparkles className="h-5 w-5 text-[#2dd4bf]" />
                <span className="text-sm font-black tracking-tight gradient-text">
                  CHA-BAGAN OPS AI
                </span>
              </div>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                aria-label="Close navigation menu"
                onClick={() => setMobileMenuOpen(false)}
              >
                <X className="size-4" />
              </Button>
            </div>
            <Separator className="mb-3 opacity-60" />
            <nav className="flex flex-1 flex-col gap-1 overflow-y-auto" aria-label="Mobile links">
              {renderNavLinks(() => setMobileMenuOpen(false))}
            </nav>
          </div>
        )}
      </dialog>

      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        routes={NAV_ITEMS.map(({ to, label }) => ({ to, label }))}
      />

      <div className="relative z-10 flex min-w-0 flex-1 flex-col">
        {/* CareerPath sticky frosted glass header with scroll progress bar */}
        <header
          className={cn(
            "sticky top-0 z-30 flex flex-wrap items-center justify-between gap-3 border-b border-border/50 px-6 py-3 transition-all duration-500",
            scrolled
              ? "nav-glass-heavy shadow-[0_8px_36px_-10px_rgba(0,0,0,0.45),0_2px_14px_-4px_rgba(20,184,166,0.1)]"
              : "nav-glass shadow-[0_4px_20px_-6px_rgba(0,0,0,0.25)]",
          )}
          style={{ animation: "nav-slide-down 0.55s cubic-bezier(0.16, 1, 0.3, 1)" }}
        >
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="lg:hidden"
              aria-label="Open navigation menu"
              onClick={() => setMobileMenuOpen(true)}
            >
              <Menu className="size-4" />
            </Button>
            <Badge variant="outline" data-testid="autonomy-badge" className="border-[#14b8a6]/30">
              Autonomy: {USE_MOCKS ? autonomyLevel : known ? (active ? "L0" : String(control.data?.default_autonomy_level)) : "Unknown"}
            </Badge>
            <Badge variant={killSwitchActive || active ? "destructive" : "secondary"}>
              {USE_MOCKS
                ? killSwitchActive
                  ? "KILL SWITCH ACTIVE (L0)"
                  : "Kill Switch: Demo"
                : known ? (active ? "KILL SWITCH ACTIVE (L0)" : "Kill Switch: Off") : "Kill Switch: Unknown"}
            </Badge>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              aria-label="Open command palette"
              onClick={() => setPaletteOpen(true)}
            >
              <Search className="size-3.5" />
              <span className="hidden sm:inline">Search</span>
              <kbd className="hidden rounded border border-border bg-muted px-1 font-mono text-[10px] text-muted-foreground md:inline">
                ⌘K
              </kbd>
            </Button>
            <Button
              type="button"
              size="sm"
              onClick={() => runViewTransition(() => navigate("/flow"))}
            >
              <Play className="size-3.5" />
              Guided Flow
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => runViewTransition(() => navigate("/dashboard"))}
            >
              <LayoutDashboard />
              Go to Dashboard
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              aria-label="Toggle color theme"
              onClick={() =>
                runViewTransition(() => setTheme(theme === "dark" ? "light" : "dark"))
              }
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

          {/* Compositor-driven CSS scroll-progress bar */}
          <div
            className="pointer-events-none absolute right-0 bottom-0 left-0 h-[2px] bg-transparent"
            aria-hidden="true"
          >
            <div
              ref={progressRef}
              className="scroll-progress-bar h-full w-full bg-gradient-to-r from-[#14b8a6] via-[#06b6d4] to-[#2dd4bf]"
              style={{ animationName: undefined }}
            />
          </div>
        </header>

        <main className="min-w-0 flex-1 space-y-4 p-3 sm:p-6">
          <div
            role="status"
            className="glass-card flex items-center gap-2.5 rounded-xl border border-border/60 bg-muted/70 px-4 py-2.5 text-sm"
          >
            <span className="status-dot h-2 w-2 shrink-0 rounded-full bg-[#14b8a6]" />
            <span>
              {USE_MOCKS
                ? "DEMO MODE — synthetic data; no live remediation."
                : "CONNECTED API MODE — operational data; fixture recovery is explicitly simulated."}
            </span>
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
