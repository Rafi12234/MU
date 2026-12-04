import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { apiClient, USE_MOCKS } from "@/lib/api-client";
import { useAuth } from "@/lib/auth-context";
import type { BudgetingStrategy, SloDto } from "@/lib/contracts";
import { errorInfo, percent } from "@/lib/presentation";
import { StateBoundary, ErrorView } from "@/components/StateViews";
import { RevealOnScroll } from "@/components/RevealOnScroll";
import { ServiceTopologyGraph } from "@/components/ServiceTopologyGraph";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Select, Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/primitives";

const inputClass = "input-glow block w-full rounded-xl border border-input bg-background/80 p-2 text-sm dark:border-[#1e3a42] dark:bg-[#071015]/80";
const ruleKeys: Record<string, string> = {
  exclude_canary_rollout: "exclude_canary",
  exclude_local_rate_limiter: "exclude_mesh_rejected",
  exclude_retried_attempts: "exclude_retries",
};

function SloEditor({ slo }: { slo: SloDto }) {
  const { permissions } = useAuth();
  const client = useQueryClient();
  const [objective, setObjective] = useState(slo.objective);
  const [days, setDays] = useState(slo.window_days);
  const [latency, setLatency] = useState(slo.latency_target_ms);
  const [lowTraffic, setLowTraffic] = useState(slo.low_traffic_min_requests);
  const [strategy, setStrategy] = useState(slo.strategy);
  const [exclusions, setExclusions] = useState(Object.fromEntries(
    slo.exclusions.filter(r => ruleKeys[r.id]).map(r => [ruleKeys[r.id], r.enabled]),
  ));
  const allowed = !USE_MOCKS && permissions.includes("slo:write") && slo.config_version != null;
  const update = useMutation({
    mutationFn: () => apiClient.updateSlo(slo.service, {
      objective, window_days: days, latency_target_ms: latency,
      low_traffic_min_requests: lowTraffic, strategy, exclusions,
      config_version: slo.config_version!,
    }),
    onSuccess: () => { void client.invalidateQueries({ queryKey: ["slo"] }); },
  });
  function submit(e: FormEvent) {
    e.preventDefault();
    if (allowed) update.mutate();
  }
  const error = errorInfo(update.error);
  return <form className="space-y-3" onSubmit={submit}>
    <div className="grid gap-3 sm:grid-cols-2">
      <label>Objective (fraction)<input className={inputClass} type="number" min="0.000001" max="0.999999" step="0.000001" value={objective} onChange={e => setObjective(e.target.value)} disabled={!allowed} required /></label>
      <label>Window (days)<input className={inputClass} type="number" min={1} max={365} value={days} onChange={e => setDays(Number(e.target.value))} disabled={!allowed} required /></label>
      <label>Latency target (ms)<input className={inputClass} type="number" min={1} max={60000} value={latency} onChange={e => setLatency(Number(e.target.value))} disabled={!allowed} required /></label>
      <label>Low-traffic minimum<input className={inputClass} type="number" min={0} max={100000} value={lowTraffic} onChange={e => setLowTraffic(Number(e.target.value))} disabled={!allowed} required /></label>
      <label>Budget strategy<Select className="block w-full" value={strategy} onChange={e => setStrategy(e.target.value as BudgetingStrategy)} disabled={!allowed}><option value="occurrences">Occurrences</option><option value="timeslices">Timeslices</option></Select></label>
    </div>
    {slo.exclusions.map(r => <label className="flex gap-2 text-sm" key={r.id}><input type="checkbox" checked={exclusions[ruleKeys[r.id]] ?? r.enabled} disabled={!allowed || !ruleKeys[r.id]} onChange={e => setExclusions(prev => ({...prev, [ruleKeys[r.id]]: e.target.checked}))} />{r.description}</label>)}
    <Button type="submit" disabled={!allowed || update.isPending}>Save SLO configuration</Button>
    {!allowed && <p className="text-xs text-muted-foreground">Connected platform engineer permission and current config version required.</p>}
    {error && <ErrorView {...error} />}
  </form>;
}
function SloPanel({ slo }: { slo: SloDto }) {
  const ev = slo.current_evaluation;
  return <RevealOnScroll><Card className="shine-effect">
    <CardHeader><CardTitle>{slo.service}</CardTitle><p className="text-xs text-muted-foreground">Objective {percent(slo.objective)} · {slo.window_days} days · {slo.strategy}</p></CardHeader>
    <CardContent className="space-y-4">
      {ev ? <>
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          {[["Eligible SLI",percent(ev.sli_value)],["Raw error rate",percent(ev.raw_error_rate)],["Eligible requests",ev.denominator_eligible.toLocaleString()],["Budget remaining",percent(ev.error_budget_remaining)]].map(([label,value]) => <div key={label} className="glass-card glass-card-lift rounded-xl border border-border/60 bg-background/80 p-3 dark:bg-[#071015]/80"><div className="text-xs text-muted-foreground">{label}</div><div className="text-xl font-semibold tabular-nums text-foreground">{value}</div></div>)}
        </div>
        <p className="text-xs text-muted-foreground">{ev.numerator_success} successful / {ev.denominator_eligible} eligible · {ev.raw_total} raw · coverage {percent(ev.coverage)} · {ev.budget_basis ?? "Budget basis not supplied"}</p>
        {ev.low_traffic_triggered && <Badge variant="outline">Low traffic — interpret cautiously</Badge>}
        <h4 className="font-semibold text-sm">Paired burn windows</h4>
        <div className="overflow-x-auto"><Table><TableHeader><TableRow>{["Tier","Long","Short","Threshold","State"].map(c=><TableHead key={c}>{c}</TableHead>)}</TableRow></TableHeader><TableBody>{ev.tier_evaluations.map(t=><TableRow key={t.tier}><TableCell>{t.tier} · {t.name}</TableCell><TableCell>{Number(t.long_burn_rate).toFixed(2)}×</TableCell><TableCell>{Number(t.short_burn_rate).toFixed(2)}×</TableCell><TableCell>{t.threshold}×</TableCell><TableCell><Badge variant={t.firing?"destructive":"outline"}>{t.firing?"Firing":"Not firing"}</Badge></TableCell></TableRow>)}</TableBody></Table></div>
        <h4 className="font-semibold text-sm">Exclusions and counterfactuals</h4>
        {Object.keys(ev.excluded_counts).length === 0 ? <p className="text-sm">No exclusion counts supplied.</p> : (
          <div className="space-y-3 rounded-xl border border-border/60 bg-background/60 p-3" data-testid="slo-exclusions-visual">
            {(() => {
              const rawTotal = Math.max(1, ev.raw_total);
              const eligiblePct = Math.min(100, (ev.denominator_eligible / rawTotal) * 100);
              const colors = ["bg-amber-500", "bg-cyan-500", "bg-rose-500", "bg-violet-500"];
              const entries = Object.entries(ev.excluded_counts);
              return (
                <>
                  <div className="space-y-1">
                    <div className="flex items-center justify-between text-xs text-muted-foreground">
                      <span>Raw traffic breakdown ({ev.raw_total.toLocaleString()} total)</span>
                      <span className="font-mono tabular-nums">{eligiblePct.toFixed(1)}% eligible</span>
                    </div>
                    <div className="flex h-3 w-full overflow-hidden rounded-full bg-muted">
                      <div className="h-full bg-primary transition-all duration-500" style={{ width: `${eligiblePct}%` }} title={`Eligible: ${ev.denominator_eligible.toLocaleString()}`} />
                      {entries.map(([k, v], idx) => (
                        <div key={k} className={`h-full ${colors[idx % colors.length]} transition-all duration-500`} style={{ width: `${Math.min(100, (v / rawTotal) * 100)}%` }} title={`${k}: ${v.toLocaleString()}`} />
                      ))}
                    </div>
                  </div>
                  <div className="grid gap-2 sm:grid-cols-3">
                    {entries.map(([k, v], idx) => {
                      const cf = ev.counterfactual_sli[k];
                      const delta = cf != null ? (Number(cf) - Number(ev.sli_value)) * 100 : null;
                      return (
                        <div key={k} className="rounded-lg border border-border/60 bg-background/80 p-2.5 text-xs space-y-1">
                          <div className="flex items-center gap-1.5">
                            <span className={`size-2 rounded-full ${colors[idx % colors.length]}`} />
                            <span className="truncate font-medium">{k.replaceAll("_", " ")}</span>
                          </div>
                          <div className="flex items-baseline justify-between font-mono tabular-nums">
                            <span>{v.toLocaleString()} removed</span>
                            {cf != null && <span className="text-muted-foreground">w/o: {percent(cf)}</span>}
                          </div>
                          {delta != null && (
                            <p className="text-[11px] font-mono text-amber-600 dark:text-amber-400">
                              Counterfactual delta: {delta >= 0 ? "+" : ""}{delta.toFixed(2)}pp
                            </p>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </>
              );
            })()}
          </div>
        )}
        {Object.entries(ev.overlap_matrix ?? {}).map(([k,v])=><p className="text-xs text-muted-foreground" key={k}>Overlap {k}: {v}</p>)}
        <p className="text-sm">Canary errors: {percent(ev.canary_error_rate)} · shed rate: {percent(ev.shed_rate)}</p>
        {ev.assumptions?.map(a=><p key={a} className="text-xs text-muted-foreground">{a}</p>)}
      </> : <p role="status" className="text-sm text-muted-foreground">No observed SLI — replay telemetry to evaluate.</p>}
      <details className="rounded-md border border-border p-3"><summary className="cursor-pointer text-sm font-medium">Edit configuration</summary><div className="pt-3"><SloEditor key={slo.config_version ?? slo.id} slo={slo} /></div></details>
    </CardContent>
  </Card></RevealOnScroll>;
}
export function OperationsOverview() {
  const { token } = useAuth();
  const slo = useQuery({queryKey:["slo",token], queryFn:apiClient.getSlo, enabled:!!token});
  const incidents = useQuery({queryKey:["incidents",token],queryFn:()=>apiClient.getIncidents(),enabled:!!token});
  const active = incidents.data?.filter(i=>i.status!=="RESOLVED");
  return <div className="space-y-4">
    <div className="flex flex-wrap items-center justify-between gap-3"><div><h1 className="text-2xl font-bold tracking-tight gradient-text">Operations Overview</h1><p className="text-sm text-muted-foreground">Observed availability, error budget and incident impact</p></div><Link className="text-sm font-medium text-primary underline-offset-4 hover:underline" to="/topology">Open dependency map</Link></div>
    {!token ? <p>Switch to a demo role to connect.</p> : <StateBoundary loading={slo.isLoading || incidents.isLoading} empty={false} error={errorInfo(slo.error || incidents.error)}>
      <Card><CardContent className="flex flex-wrap items-center gap-4 p-4"><strong>{active?.length ?? "Unknown"} active incidents</strong><span>{active?.filter(i=>i.severity==="SEV-1").length ?? "Unknown"} SEV-1</span><Link className="text-primary underline text-sm" to="/incidents">Inspect incidents</Link></CardContent></Card>
      {slo.data?.length ? slo.data.map(s=><SloPanel key={s.id} slo={s}/>) : <p>No SLO configurations.</p>}
    </StateBoundary>}
  </div>;
}
export function ServiceMap() {
  const { token } = useAuth();
  const services = useQuery({queryKey:["services",token],queryFn:apiClient.getServices,enabled:!!token});
  const incidents = useQuery({queryKey:["incidents",token],queryFn:()=>apiClient.getIncidents(),enabled:!!token});
  const [selected,setSelected] = useState("");
  const rootCauseService = incidents.data?.find(i=>i.status!=="RESOLVED" && i.attributed_cause)?.attributed_cause?.object_name ?? null;
  return <div className="space-y-4"><h1 className="text-2xl font-bold tracking-tight gradient-text">Service Dependency Map</h1><p className="text-sm text-muted-foreground">Directed caller → callee edges. Highlighting uses recorded incident blast radius, not guessed causality.</p>
    {!token?<p>Switch to a demo role to connect.</p>:<StateBoundary loading={services.isLoading || incidents.isLoading} empty={!services.data?.length} error={errorInfo(services.error || incidents.error)}>
      <Select aria-label="Filter service" value={selected} onChange={e=>setSelected(e.target.value)}><option value="">All services</option>{services.data?.map(s=><option key={s.id}>{s.id}</option>)}</Select>
      <RevealOnScroll>
        <ServiceTopologyGraph
          services={services.data ?? []}
          incidents={incidents.data ?? []}
          rootCauseService={rootCauseService}
          filterServiceId={selected}
        />
      </RevealOnScroll>
    </StateBoundary>}
  </div>;
}
