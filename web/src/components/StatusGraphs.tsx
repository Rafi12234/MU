import { useState } from "react";
import { BarChart3, CheckCircle2, Network, PieChart, ShieldAlert } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { IncidentSummaryDto, ServiceDto, SloDto } from "@/lib/contracts";
import { percent } from "@/lib/presentation";
import { cn } from "@/lib/utils";

export interface StatusGraphsProps {
  slos: SloDto[];
  incidents: IncidentSummaryDto[];
  services: ServiceDto[];
}

function selectPrimarySlo(slos: SloDto[]): SloDto | undefined {
  return (
    slos.find(
      (s) =>
        s.current_evaluation != null &&
        Number(s.current_evaluation.denominator_eligible) > 0,
    ) ??
    slos.find((s) => s.current_evaluation != null) ??
    slos[0]
  );
}

function SliBudgetDonut({ slos }: { slos: SloDto[] }) {
  const [metric, setMetric] = useState<"sli" | "budget">("sli");
  const primarySlo = selectPrimarySlo(slos);
  const ev = primarySlo?.current_evaluation;

  const sliPct = ev ? Math.min(100, Math.max(0, Number(ev.sli_value) * 100)) : 0;
  const budgetPct = ev
    ? Math.min(100, Math.max(0, Number(ev.error_budget_remaining) * 100))
    : 0;

  const activeValue = metric === "sli" ? sliPct : budgetPct;
  const rawValue = metric === "sli" ? ev?.sli_value : ev?.error_budget_remaining;
  const known = rawValue != null && Number.isFinite(Number(rawValue)) && (metric !== "sli" || Number(ev?.denominator_eligible) > 0);
  const radius = 44;
  const circumference = 2 * Math.PI * radius;
  const dashOffset = circumference - (activeValue / 100) * circumference;

  return (
    <Card className="glass-card-lift shine-effect">
      <CardHeader className="flex flex-row items-center justify-between gap-2">
        <CardTitle className="flex items-center gap-2">
          <PieChart className="size-4 text-primary" />
          SLI &amp; Error Budget
        </CardTitle>
        <div className="flex items-center gap-1">
          <Button
            type="button"
            size="sm"
            variant={metric === "sli" ? "default" : "ghost"}
            onClick={() => setMetric("sli")}
          >
            SLI
          </Button>
          <Button
            type="button"
            size="sm"
            variant={metric === "budget" ? "default" : "ghost"}
            onClick={() => setMetric("budget")}
          >
            Budget
          </Button>
        </div>
      </CardHeader>
      <CardContent>
        {!ev || !known ? (
          <p className="text-sm text-muted-foreground">
            No observed telemetry yet.
          </p>
        ) : (
          <div className="flex flex-col items-center gap-4 sm:flex-row">
            <div className="relative flex size-32 shrink-0 items-center justify-center">
              <svg
                viewBox="0 0 110 110"
                className="size-full -rotate-90"
                role="img"
                aria-label={
                  metric === "sli"
                    ? `Eligible SLI ${activeValue.toFixed(2)}%`
                    : `Error budget remaining ${activeValue.toFixed(2)}%`
                }
              >
                <circle
                  cx="55"
                  cy="55"
                  r={radius}
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="10"
                  className="text-muted/60"
                />
                <circle
                  cx="55"
                  cy="55"
                  r={radius}
                  fill="none"
                  stroke="url(#cyanTealGrad)"
                  strokeWidth="10"
                  strokeLinecap="round"
                  strokeDasharray={circumference}
                  strokeDashoffset={dashOffset}
                  className="transition-all duration-700 ease-out"
                />
                <defs>
                  <linearGradient id="cyanTealGrad" x1="0%" y1="0%" x2="100%" y2="100%">
                    <stop offset="0%" stopColor="#14b8a6" />
                    <stop offset="100%" stopColor="#06b6d4" />
                  </linearGradient>
                </defs>
              </svg>
              <div className="absolute inset-0 flex flex-col items-center justify-center text-center">
                <span className="text-lg font-bold tabular-nums">
                  {activeValue.toFixed(1)}%
                </span>
                <span className="text-[11px] text-muted-foreground">
                  {metric === "sli" ? "Eligible SLI" : "Remaining"}
                </span>
              </div>
            </div>

            <div className="w-full space-y-2 text-xs">
              <div className="flex items-center justify-between rounded-lg border border-border/60 bg-background/50 px-2.5 py-1.5">
                <span className="text-muted-foreground">Service</span>
                <span className="font-medium">{primarySlo.service}</span>
              </div>
              <div className="flex items-center justify-between rounded-lg border border-border/60 bg-background/50 px-2.5 py-1.5">
                <span className="text-muted-foreground">Objective</span>
                <span className="font-medium tabular-nums">
                  {percent(primarySlo.objective)}
                </span>
              </div>
              <div className="flex items-center justify-between rounded-lg border border-border/60 bg-background/50 px-2.5 py-1.5">
                <span className="text-muted-foreground">Eligible Requests</span>
                <span className="font-medium tabular-nums">
                  {ev.numerator_success.toLocaleString()} /{" "}
                  {ev.denominator_eligible.toLocaleString()}
                </span>
              </div>
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function BurnRateBarChart({ slos }: { slos: SloDto[] }) {
  const [hoveredTier, setHoveredTier] = useState<number | null>(null);
  const primarySlo = selectPrimarySlo(slos);
  const tiers = primarySlo?.current_evaluation?.tier_evaluations ?? [];

  const maxVal = Math.max(
    1,
    ...tiers.flatMap((t) => [
      Number(t.long_burn_rate),
      Number(t.short_burn_rate),
      Number(t.threshold),
    ]),
  );

  return (
    <Card className="glass-card-lift shine-effect">
      <CardHeader className="flex flex-row items-center justify-between gap-2">
        <CardTitle className="flex items-center gap-2">
          <BarChart3 className="size-4 text-primary" />
          Burn-Rate Windows
        </CardTitle>
        <div className="flex items-center gap-1.5">
          {primarySlo && tiers.length > 0 && (
            <Badge variant="secondary">{primarySlo.service}</Badge>
          )}
          <Badge variant="outline">{tiers.length} Tier{tiers.length === 1 ? "" : "s"}</Badge>
        </div>
      </CardHeader>
      <CardContent className="space-y-3">
        {tiers.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            No burn-rate tiers evaluated.
          </p>
        ) : (
          tiers.map((tier) => {
            const longRate = Number(tier.long_burn_rate);
            const shortRate = Number(tier.short_burn_rate);
            const threshold = Number(tier.threshold);
            const isHovered = hoveredTier === tier.tier;

            const bars = [
              { label: "Long", value: longRate, color: "bg-chart-1" },
              { label: "Short", value: shortRate, color: "bg-chart-2" },
              { label: "Threshold", value: threshold, color: "bg-muted-foreground/50" },
            ];

            return (
              <div
                key={tier.tier}
                onMouseEnter={() => setHoveredTier(tier.tier)}
                onMouseLeave={() => setHoveredTier(null)}
                className={cn(
                  "rounded-lg border border-border/60 p-3 transition-colors",
                  isHovered && "border-primary/50 bg-accent/20",
                )}
              >
                <div className="mb-2 flex items-center justify-between gap-2">
                  <span className="text-xs font-medium">
                    Tier {tier.tier} · {tier.name}
                  </span>
                  <Badge variant={tier.firing ? "destructive" : "secondary"}>
                    {tier.firing ? "Firing" : "Healthy"}
                  </Badge>
                </div>

                <div className="space-y-1.5">
                  {bars.map((bar) => {
                    const widthPct = Math.max(4, Math.min(100, (bar.value / maxVal) * 100));
                    return (
                      <div key={bar.label} className="flex items-center gap-2 text-xs">
                        <span className="w-16 shrink-0 text-muted-foreground">
                          {bar.label}
                        </span>
                        <div className="h-2.5 flex-1 overflow-hidden rounded-full bg-muted">
                          <div
                            className={cn(
                              "h-full rounded-full transition-all duration-500",
                              bar.color,
                            )}
                            style={{ width: `${widthPct}%` }}
                          />
                        </div>
                        <span className="w-14 shrink-0 text-right font-mono tabular-nums">
                          {bar.value.toFixed(1)}×
                        </span>
                      </div>
                    );
                  })}
                </div>
              </div>
            );
          })
        )}
      </CardContent>
    </Card>
  );
}

function ServiceAndIncidentGraph({
  services,
  incidents,
}: {
  services: ServiceDto[];
  incidents: IncidentSummaryDto[];
}) {
  const navigate = useNavigate();
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const impactedServices = new Set(
    incidents
      .filter((i) => i.status !== "RESOLVED")
      .flatMap((i) => [
        i.service,
        ...(i.blast_radius?.affected_services ?? []),
      ]),
  );

  const selectedService = services.find((s) => s.id === selectedId) ?? services[0];

  const statusCounts = incidents.reduce<Record<string, number>>((acc, inc) => {
    acc[inc.status] = (acc[inc.status] ?? 0) + 1;
    return acc;
  }, {});

  return (
    <Card className="glass-card-lift shine-effect lg:col-span-2">
      <CardHeader className="flex flex-wrap flex-row items-center justify-between gap-2">
        <CardTitle className="flex items-center gap-2">
          <Network className="size-4 text-primary" />
          Interactive Service &amp; Incident Status Graph
        </CardTitle>
        <div className="flex flex-wrap items-center gap-1.5">
          {Object.entries(statusCounts).map(([status, count]) => (
            <Badge key={status} variant="outline">
              {status}: {count}
            </Badge>
          ))}
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => navigate("/topology")}
          >
            Full Map
          </Button>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        {services.length === 0 ? (
          <p className="text-sm text-muted-foreground">No services loaded.</p>
        ) : (
          <>
            <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-5">
              {services.map((svc) => {
                const impacted = impactedServices.has(svc.id);
                const isSelected = selectedService?.id === svc.id;
                return (
                  <button
                    key={svc.id}
                    type="button"
                    onClick={() => setSelectedId(svc.id)}
                    className={cn(
                      "flex flex-col items-start gap-1.5 rounded-xl border p-3 text-left transition-all",
                      isSelected
                        ? "border-primary bg-primary/10 ring-2 ring-primary/30"
                        : "border-border/70 bg-background/50 hover:border-primary/40 hover:bg-accent/20",
                    )}
                  >
                    <div className="flex w-full items-center justify-between gap-1">
                      <span className="truncate text-xs font-semibold">
                        {svc.name}
                      </span>
                      {impacted ? (
                        <ShieldAlert className="size-3.5 shrink-0 text-destructive" />
                      ) : (
                        <CheckCircle2 className="size-3.5 shrink-0 text-primary" />
                      )}
                    </div>
                    <span className="text-[11px] text-muted-foreground">
                      {svc.owning_team}
                    </span>
                    <div className="mt-1 flex flex-wrap gap-1">
                      <Badge variant={impacted ? "destructive" : "secondary"}>
                        {impacted ? "Impacted" : "Healthy"}
                      </Badge>
                      {svc.on_edge_path && (
                        <Badge variant="outline">Edge</Badge>
                      )}
                    </div>
                  </button>
                );
              })}
            </div>

            {selectedService && (
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-border/60 bg-background/60 p-3 text-xs">
                <div className="space-y-1">
                  <div className="font-semibold text-foreground">
                    {selectedService.name} ({selectedService.id})
                  </div>
                  <div className="text-muted-foreground">
                    Dependencies:{" "}
                    {selectedService.dependencies.length > 0
                      ? selectedService.dependencies.join(" → ")
                      : "None (leaf service)"}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    onClick={() => navigate("/incidents")}
                  >
                    View Incidents
                  </Button>
                </div>
              </div>
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}

/**
 * Interactive status visualizations for SLI/budget, burn-rate tiers,
 * and service/incident status.
 */
export function StatusGraphs({ slos, incidents, services }: StatusGraphsProps) {
  return (
    <div
      className="grid gap-4 lg:grid-cols-2 animate-fade-in-up"
      data-testid="status-graphs-panel"
    >
      <SliBudgetDonut slos={slos} />
      <BurnRateBarChart slos={slos} />
      <ServiceAndIncidentGraph services={services} incidents={incidents} />
    </div>
  );
}
