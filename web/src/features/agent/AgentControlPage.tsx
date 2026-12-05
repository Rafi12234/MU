import { TechnicalDetails } from "@/components/WorkflowStep";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, Power, ShieldAlert, ShieldCheck } from "lucide-react";
import { Link } from "react-router-dom";
import { apiClient, USE_MOCKS } from "@/lib/api-client";
import { useAuth } from "@/lib/auth-context";
import type { AutonomyLevel } from "@/lib/contracts";
import { errorInfo, str } from "@/lib/presentation";
import { formatBstTimestamp } from "@/lib/time";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Select } from "@/components/ui/primitives";
import { ErrorView, StateBoundary } from "@/components/StateViews";
import { cn } from "@/lib/utils";
import { AuditTimeline } from "@/components/IncidentVisuals";
import { PlatformHealth } from "@/features/operations/OperationsPages";

const LEVELS: Array<{ level: AutonomyLevel; title: string; desc: string }> = [
  { level: "L0", title: "Disabled / Kill Switch", desc: "Observe-only; new agent execution is blocked." },
  { level: "L1", title: "Advisory Only", desc: "Evidence-bound hypotheses; human owns all actions." },
  { level: "L2", title: "Approved Execution", desc: "Exact digest-approved rollback via isolated worker." },
  { level: "L3", title: "Bounded Auto-Safe", desc: "Idempotent safe actions within strict SLO guardrails." },
];

export function AgentControlPage() {
  const { actorId, permissions, token } = useAuth();
  const client = useQueryClient();
  const [selectedLevel, setSelectedLevel] = useState<AutonomyLevel>("L1");
  const [reason, setReason] = useState("");
  const [selectedIncidentId, setSelectedIncidentId] = useState<string>("");

  const control = useQuery({
    queryKey: ["agent-control", token],
    queryFn: apiClient.getAgentControl,
    enabled: !!token,
    refetchInterval: 5000,
  });

  const incidents = useQuery({
    queryKey: ["incidents", token],
    queryFn: () => apiClient.getIncidents(),
    enabled: !!token,
  });

  const activeIncidentId = selectedIncidentId || incidents.data?.[0]?.id || "";
  const detail = useQuery({
    queryKey: ["incident", token, activeIncidentId],
    queryFn: () => apiClient.getIncident(activeIncidentId),
    enabled: !!token && !!activeIncidentId,
  });

  const history = useQuery({queryKey:["global-control-history",token],queryFn:()=>apiClient.getHistory("GLOBAL-CONTROL"),enabled:!USE_MOCKS&&!!token,retry:false});
  const canControl = !USE_MOCKS && permissions.includes("agent:control") && !!control.data && Number.isInteger(Number(control.data.version)) && Number(control.data.version)>0 && !control.isError;
  const currentVersion = Number(control.data?.version ?? 1);
  const currentLevel = currentVersion > 0 && control.data ? (control.data.kill_switch_active === true ? "L0" : str(control.data.default_autonomy_level)) : "Unknown";
  const currentKill = control.data?.kill_switch_active === true;

  const updateMutation = useMutation({
    mutationFn: (stop: boolean) => {
      if (!canControl || !reason.trim()) throw new Error("Current policy and operator reason required");
      return apiClient.setAgentControl({
        actor: actorId,
        version: currentVersion,
        default_autonomy_level: stop ? "L0" : selectedLevel,
        kill_switch_active: stop,
        reason: reason.trim(),
      });
    },
    onSuccess: () => {
      setReason("");
      void client.invalidateQueries({ queryKey: ["agent-control"] });
      void client.invalidateQueries({ queryKey: ["global-control-history"] });
      void client.invalidateQueries({ queryKey: ["incident"] });
    },
    onError: () => {void client.invalidateQueries({queryKey:["agent-control"]});},
  });

  if (!token) return <p>Switch to a demo role to connect.</p>;

  return (
    <div className="space-y-4" data-testid="agent-control-page">
      <div>
        <h1 className="text-2xl font-bold tracking-tight gradient-text">Agent Control</h1>
        <p className="text-sm text-muted-foreground">
          Global L0–L3 autonomy posture, kill-switch governance, and persisted AI trajectory replay.
        </p>
      </div>

      <StateBoundary
        loading={control.isLoading}
        empty={!control.data}
        error={errorInfo(control.error)}
      >
        <div className="grid gap-4 lg:grid-cols-2">
          <Card className="glass-card-lift">
            <CardHeader className="flex flex-row items-center justify-between gap-2">
              <CardTitle className="flex items-center gap-2">
                <Bot className="size-4 text-primary" />
                Autonomy Posture
              </CardTitle>
              <Badge variant={currentKill ? "destructive" : "default"}>
                {currentKill ? "KILL SWITCH ACTIVE (L0)" : `Active: ${currentLevel}`}
              </Badge>
            </CardHeader>
            <CardContent className="space-y-3">
              <div className="grid gap-2 sm:grid-cols-2">
                {LEVELS.map((item) => {
                  const isActive = currentLevel === item.level;
                  return (
                    <div
                      key={item.level}
                      className={cn(
                        "rounded-xl border p-3 text-xs space-y-1",
                        isActive
                          ? "border-primary bg-primary/10 ring-1 ring-primary/30"
                          : "border-border/60 bg-background/60",
                      )}
                    >
                      <div className="flex items-center justify-between">
                        <span className="font-mono font-bold text-sm">{item.level}</span>
                        {isActive && <Badge variant="outline">Current</Badge>}
                      </div>
                      <p className="font-medium text-foreground">{item.title}</p>
                      <p className="text-muted-foreground">{item.desc}</p>
                    </div>
                  );
                })}
              </div>
              <p className="text-xs text-muted-foreground">
                Last updated by <strong>{str(control.data?.changed_by)}</strong> ·{" "}
                {control.data?.updated_at
                  ? formatBstTimestamp(String(control.data.updated_at))
                  : "timestamp not supplied"}{" "}
                · {str(control.data?.reason)}
              </p>
            </CardContent>
          </Card>

          <Card className="glass-card-lift">
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Power className="size-4 text-destructive" />
                Kill Switch &amp; Level Override
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <label className="block text-sm space-y-1">
                <span>Target autonomy level</span>
                <Select
                  className="block w-full"
                  value={selectedLevel}
                  disabled={!canControl}
                  onChange={(e) => setSelectedLevel(e.target.value as AutonomyLevel)}
                >
                  {LEVELS.map((l) => (
                    <option key={l.level} value={l.level}>
                      {l.level} — {l.title}
                    </option>
                  ))}
                </Select>
              </label>

              <p className="text-xs text-muted-foreground">Global stop is checked at execution boundaries; it cannot undo an already dispatched write.</p>
              <label className="block text-sm space-y-1">
                <span>Audit reason</span>
                <textarea
                  className="input-glow block w-full rounded-xl border border-input bg-background/80 p-2 text-sm"
                  value={reason}
                  maxLength={500}
                  disabled={!canControl}
                  placeholder="Document why autonomy posture is changing…"
                  onChange={(e) => setReason(e.target.value)}
                />
              </label>

              <div className="flex flex-wrap gap-2">
                <Button variant="destructive" disabled={!canControl || !reason.trim() || updateMutation.isPending} onClick={()=>updateMutation.mutate(true)}>Activate kill switch / take over globally</Button>
                <Button disabled={!canControl || !reason.trim() || updateMutation.isPending} onClick={()=>updateMutation.mutate(false)}>Save default / release global stop</Button>
              </div>
              {updateMutation.isSuccess&&<p role="status">Control updated by server.</p>}
              {!canControl && (
                <p className="text-xs text-muted-foreground">
                  Connected API with <code>agent:control</code> permission required to mutate global posture.
                </p>
              )}
              {updateMutation.error && <ErrorView {...errorInfo(updateMutation.error)!} />}
            </CardContent>
          </Card>
        </div>
      </StateBoundary>
      {!USE_MOCKS && (
        <TechnicalDetails title="Control audit history"><StateBoundary
          loading={history.isLoading}
          empty={!history.data?.length}
          error={
            errorInfo(history.error)?.message.startsWith("NOT_FOUND:")
              ? null
              : errorInfo(history.error)
          }
        >
          <AuditTimeline title="Recorded control events" events={history.data ?? []} />
        </StateBoundary></TechnicalDetails>
      )}

      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
          <CardTitle className="flex items-center gap-2">
            <ShieldCheck className="size-4 text-primary" />
            Step-by-Step Trajectory Replay
          </CardTitle>
          <div className="flex items-center gap-2">
            <Select
              aria-label="Select incident trajectory"
              value={activeIncidentId}
              onChange={(e) => setSelectedIncidentId(e.target.value)}
            >
              {(incidents.data ?? []).map((inc) => (
                <option key={inc.id} value={inc.id}>
                  {inc.id} · {inc.service} ({inc.status})
                </option>
              ))}
            </Select>
            {activeIncidentId && (
              <Link
                to={`/incidents/${encodeURIComponent(activeIncidentId)}`}
                className="text-xs font-medium text-primary underline"
              >
                Full incident
              </Link>
            )}
          </div>
        </CardHeader>
        <CardContent className="space-y-2.5">
          {!detail.data?.trajectory.length ? (
            <p className="text-sm text-muted-foreground">
              No persisted reasoning steps for this incident.
            </p>
          ) : (
            detail.data.trajectory.map((step, i) => (
              <div
                key={i}
                className="rounded-xl border border-border/70 bg-background/60 p-3 space-y-1.5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div className="flex items-center gap-1.5">
                    <Badge variant="outline">Step {str(step.step_number ?? i + 1)}</Badge>
                    <Badge variant="secondary">{str(step.decision ?? step.kind ?? "step")}</Badge>
                    {typeof step.tool_name === "string" && step.tool_name && (
                      <Badge variant="outline" className="font-mono">
                        {step.tool_name}()
                      </Badge>
                    )}
                  </div>
                  <span className="font-mono text-muted-foreground">
                    {str(step.model_version)} · {str(step.token_count)} tokens
                  </span>
                </div>
                <p className="text-sm">{str(step.reasoning_summary)}</p>
              </div>
            ))
          )}
        </CardContent>
      </Card>
    </div>
  );
}

export function PlatformHealthPage() {
  const { token } = useAuth();
  const live = useQuery({
    queryKey: ["health-live", token],
    queryFn: apiClient.getHealthLive,
    enabled: !!token,
    refetchInterval: 15000,
  });
  const ready = useQuery({
    queryKey: ["health-ready", token],
    queryFn: apiClient.getHealthReady,
    enabled: !!token,
    refetchInterval: 15000,
  });

  if (!token) return <p>Switch to a demo role to connect.</p>;

  const alerts = [
    {
      name: "Dead-Man's Switch (Worker Heartbeat)",
      ok: ready.data?.worker === true,
      detail: ready.data?.worker
        ? "Worker heartbeat observed within 30s window."
        : "No recent worker heartbeat detected.",
    },
    {
      name: "Primary Database Readiness",
      ok: ready.data?.postgres === true,
      detail: ready.data?.postgres
        ? "PostgreSQL ping succeeded."
        : "PostgreSQL unavailable or degraded.",
    },
    {
      name: "API Process Liveness",
      ok: live.data?.status === "alive",
      detail: live.data
        ? `Instance ${live.data.instance_id} responding.`
        : "Awaiting liveness probe.",
    },
  ];

  return (
    <div className="space-y-4" data-testid="platform-health-page">
      <div>
        <h1 className="text-2xl font-bold tracking-tight gradient-text">Platform Health</h1>
        <p className="text-sm text-muted-foreground">
          Self-observability liveness, shared dependency readiness, and mandatory safety alerts.
        </p>
      </div>

      <StateBoundary
        loading={live.isLoading || ready.isLoading}
        empty={false}
        error={errorInfo(live.error || ready.error)}
      >
        <div className="grid gap-4 md:grid-cols-3">
          <Card className="glass-card-lift">
            <CardHeader>
              <CardTitle className="text-sm">Process Liveness</CardTitle>
            </CardHeader>
            <CardContent className="space-y-1">
              <Badge variant={live.data?.status === "alive" ? "default" : "destructive"}>
                {live.data?.status ?? "unknown"}
              </Badge>
              <p className="text-xs font-mono text-muted-foreground">
                instance: {live.data?.instance_id ?? "—"}
              </p>
            </CardContent>
          </Card>

          <Card className="glass-card-lift">
            <CardHeader>
              <CardTitle className="text-sm">Readiness Probe</CardTitle>
            </CardHeader>
            <CardContent className="space-y-1">
              <Badge variant={ready.data?.status === "ready" ? "default" : "destructive"}>
                {ready.data?.status ?? "unknown"}
              </Badge>
              <p className="text-xs text-muted-foreground">
                Postgres: {ready.data?.postgres ? "OK" : "Down"} · Worker:{" "}
                {ready.data?.worker ? "Active" : "Idle"}
              </p>
            </CardContent>
          </Card>

          <Card className="glass-card-lift">
            <CardHeader>
              <CardTitle className="text-sm">Operating Mode</CardTitle>
            </CardHeader>
            <CardContent className="space-y-1">
              <Badge variant="outline">{USE_MOCKS ? "Synthetic Demo" : "Live API"}</Badge>
              <p className="text-xs text-muted-foreground">
                Worker required: {ready.data?.worker_required ? "Yes" : "Optional"}
              </p>
            </CardContent>
          </Card>
        </div>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <ShieldAlert className="size-4 text-primary" />
              3 Mandatory Platform Safety Alerts
            </CardTitle>
          </CardHeader>
          <CardContent className="grid gap-3 md:grid-cols-3">
            {!USE_MOCKS&&<p className="text-sm text-muted-foreground">See independent observer and actual Prometheus alert states below. Probe failures are not alert verdicts.</p>}
            {USE_MOCKS&&alerts.map((a) => (
              <div
                key={a.name}
                className="rounded-xl border border-border/70 bg-background/60 p-3 space-y-1.5"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold">{a.name}</span>
                  <Badge variant={a.ok ? "secondary" : "destructive"}>
                    {a.ok ? "Healthy" : "Firing"}
                  </Badge>
                </div>
                <p className="text-xs text-muted-foreground">{a.detail}</p>
              </div>
            ))}
          </CardContent>
        </Card>
      </StateBoundary>
      {!USE_MOCKS&&<PlatformHealth embedded/>}
    </div>
  );
}
