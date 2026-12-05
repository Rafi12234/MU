import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  Activity,
  BarChart3,
  Bot,
  Network,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import { useNavigate } from "react-router-dom";
import { RevealOnScroll } from "@/components/RevealOnScroll";
import { StatusGraphs } from "@/components/StatusGraphs";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { apiClient, USE_MOCKS } from "@/lib/api-client";
import { useAuth } from "@/lib/auth-context";

/**
 * Minimal application dashboard introducing CHA-BAGAN OPS AI with toggleable
 * interactive status graphs and quick navigation to core SRE workflows.
 */
export function DashboardPage() {
  const navigate = useNavigate();
  const { role, actorId, token } = useAuth();
  const [showGraphs, setShowGraphs] = useState(true);

  const slos = useQuery({
    queryKey: ["slo", token],
    queryFn: apiClient.getSlo,
    enabled: !!token,
  });
  const incidents = useQuery({
    queryKey: ["incidents", token],
    queryFn: () => apiClient.getIncidents(),
    enabled: !!token,
  });
  const services = useQuery({
    queryKey: ["services", token],
    queryFn: apiClient.getServices,
    enabled: !!token,
  });

  const activeCount = incidents.data?.filter((item) => item.status !== "RESOLVED").length;
  const serviceCount = services.data?.length ?? 0;

  return (
    <div className="space-y-6">
      <section className="hero-cinematic dot-grid shine-effect rounded-2xl border border-border/60 p-6 md:p-8">
        <div className="hero-haze" aria-hidden="true">
          <div className="haze-orb haze-orb--center" />
          <div className="haze-orb haze-orb--right" />
          <div className="haze-orb haze-orb--left" />
        </div>

        <div className="relative z-10 max-w-3xl space-y-4 animate-fade-in-up">
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant="outline" className="gap-1">
              <Sparkles className="size-3 text-primary" />
              Kolapata Pay SRE Command
            </Badge>
            <Badge variant="secondary">
              {USE_MOCKS ? "Demo Mode" : "Connected API"}
            </Badge>
          </div>

          <h1 className="text-3xl font-bold tracking-tight md:text-4xl">
            <span className="gradient-text">CHA-BAGAN OPS AI</span>
          </h1>

          <p className="text-sm leading-relaxed text-muted-foreground md:text-base">
            Autonomous SRE &amp; incident resilience platform for Kolapata Pay.
            Monitor real-time SLIs, inspect blast-radius attribution, and review
            bounded recovery plans with human-in-the-loop verification.
          </p>

          <div className="flex flex-wrap items-center gap-2.5 pt-1">
            <Button
              size="lg"
              className="nav-shimmer-btn animate-pulse-glow"
              onClick={() => navigate("/overview")}
            >
              <Activity className="size-4" />
              Open Operations Overview
              <ArrowRight className="size-4" />
            </Button>
            <Button
              variant="outline"
              size="lg"
              onClick={() => navigate("/incidents")}
            >
              <ShieldAlert className="size-4" />
              Inspect Incidents
            </Button>
            <Button
              variant="secondary"
              size="lg"
              onClick={() => navigate("/topology")}
            >
              <Network className="size-4" />
              Service Map
            </Button>
          </div>
        </div>
      </section>

      <RevealOnScroll>
        <div className="grid gap-4 md:grid-cols-3">
          <Card className="glass-card-lift shine-effect card-entrance">
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Activity className="size-4 text-primary" />
                Observed Telemetry
              </CardTitle>
            </CardHeader>
            <CardContent className="text-muted-foreground">
              <p>
                Tracks eligible SLI, paired burn-rate windows, and error budget
                consumption across {serviceCount || "monitored"} services.
              </p>
            </CardContent>
          </Card>

          <Card className="glass-card-lift shine-effect card-entrance">
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <ShieldAlert className="size-4 text-primary" />
                Incident Attribution
              </CardTitle>
            </CardHeader>
            <CardContent className="text-muted-foreground">
              <p>
                {activeCount ?? "Unknown number of"} active incident{activeCount === 1 ? "" : "s"} in
                the current workspace with recorded root-cause diffs and linked
                evidence.
              </p>
            </CardContent>
          </Card>

          <Card className="glass-card-lift shine-effect card-entrance">
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Bot className="size-4 text-primary" />
                Bounded Autonomy
              </CardTitle>
            </CardHeader>
            <CardContent className="text-muted-foreground">
              <p>
                Signed in as <strong className="text-foreground">{actorId}</strong>{" "}
                ({role}). Recovery actions require digest approval and dual-dimension
                verification.
              </p>
            </CardContent>
          </Card>
        </div>
      </RevealOnScroll>

      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-lg font-semibold tracking-tight">
              Interactive Status Graphs
            </h2>
            <p className="text-xs text-muted-foreground">
              Toggle live visual telemetry, burn-rate tiers, and service health status.
            </p>
          </div>
          <Button
            type="button"
            variant={showGraphs ? "default" : "outline"}
            size="sm"
            aria-pressed={showGraphs}
            onClick={() => setShowGraphs((prev) => !prev)}
          >
            <BarChart3 className="size-3.5" />
            {showGraphs ? "Status Graphs: On" : "Show Status Graphs"}
          </Button>
        </div>

        {showGraphs && (slos.isError || incidents.isError || services.isError ? <p role="alert" className="text-destructive text-sm">Dashboard evidence unavailable. Refresh or inspect API connectivity.</p> : slos.isLoading || incidents.isLoading || services.isLoading ? <p role="status">Loading observed telemetry…</p> : !token ? <p>Switch to a demo role to connect.</p> : (
          <StatusGraphs
            slos={slos.data ?? []}
            incidents={incidents.data ?? []}
            services={services.data ?? []}
          />
        ))}
      </div>
    </div>
  );
}
