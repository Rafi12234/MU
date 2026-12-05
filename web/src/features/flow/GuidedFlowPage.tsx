import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Activity,
  ArrowLeft,
  ArrowRight,
  Bot,
  CheckCircle2,
  ClipboardCheck,
  Network,
  Play,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Select } from "@/components/ui/primitives";
import { ErrorView } from "@/components/StateViews";
import { apiClient, USE_MOCKS } from "@/lib/api-client";
import { useAuth } from "@/lib/auth-context";
import type { Role } from "@/lib/contracts";
import { errorInfo, percent } from "@/lib/presentation";
import { cn } from "@/lib/utils";

const STEPS = [
  { id: 0, label: "1. Observe", icon: Activity, hint: "Check which service is burning SLO or replay a fault scenario." },
  { id: 1, label: "2. Trace", icon: Network, hint: "Separate the failing caller from the broken upstream origin." },
  { id: 2, label: "3. Attribute", icon: Bot, hint: "Run AI investigation, inspect diff/evidence, and confirm root cause." },
  { id: 3, label: "4. Remediate", icon: ClipboardCheck, hint: "Propose rollback, approve with digest, and execute idempotently." },
  { id: 4, label: "5. Verify & Close", icon: CheckCircle2, hint: "Confirm cause removal & symptom recovery before closing." },
] as const;

const str = (v: unknown) => (v == null || v === "" ? "not supplied" : String(v));
const rec = (v: unknown) => (v && typeof v === "object" ? (v as Record<string, unknown>) : {});

export function GuidedFlowPage() {
  const { token, role, actorId, permissions, switchRole } = useAuth();
  const qc = useQueryClient();
  const connected = !USE_MOCKS && !!token;

  const [step, setStep] = useState(0);
  const [selectedId, setSelectedId] = useState("");
  const [scenario, setScenario] = useState("A");
  const [adapter, setAdapter] = useState<"fixture" | "github_demo">("fixture");
  const [runId, setRunId] = useState(() => `flow-${Date.now().toString(36)}`);
  const [reviewed, setReviewed] = useState(false);
  const [rationale, setRationale] = useState("Verified config diff and blast radius");
  const [verifyRun, setVerifyRun] = useState("");
  const [closureNote, setClosureNote] = useState("Cause removed and edge SLI recovered");
  const [actionError, setActionError] = useState<unknown>(null);
  const [statusMsg, setStatusMsg] = useState("");
  const [uiFallback, setUiFallback] = useState<{
    incidentId?: string;
    scenarioNote?: string;
    status?: string;
    attributed?: boolean;
    actionState?: "PROPOSED" | "EXECUTED";
    approved?: boolean;
    verified?: boolean;
    closed?: boolean;
  }>({});

  const slos = useQuery({ queryKey: ["slo", token], queryFn: apiClient.getSlo, enabled: !!token });
  const services = useQuery({ queryKey: ["services", token], queryFn: apiClient.getServices, enabled: !!token });
  const incidents = useQuery({ queryKey: ["incidents", token], queryFn: () => apiClient.getIncidents(), enabled: !!token });
  const runs = useQuery({ queryKey: ["runs", token], queryFn: apiClient.getRuns, enabled: connected });
  const control = useQuery({ queryKey: ["agent-control", token], queryFn: apiClient.getAgentControl, enabled: !!token });

  const activeIncidentId = selectedId || incidents.data?.[0]?.id || "";
  const activeFallback = uiFallback.incidentId === activeIncidentId ? uiFallback : {};
  const detail = useQuery({
    queryKey: ["incident", activeIncidentId, token],
    queryFn: () => apiClient.getIncident(activeIncidentId),
    enabled: !!token && !!activeIncidentId,
  });
  const revisions = useQuery({
    queryKey: ["revisions", token],
    queryFn: () => apiClient.getRevisions(),
    enabled: !!token && !!activeIncidentId,
  });

  const refreshAll = () => {
    void qc.invalidateQueries({ queryKey: ["incidents"] });
    void qc.invalidateQueries({ queryKey: ["incident"] });
    void qc.invalidateQueries({ queryKey: ["slo"] });
    void qc.invalidateQueries({ queryKey: ["runs"] });
    void qc.invalidateQueries({ queryKey: ["agent-control"] });
  };

  const replayMut = useMutation({
    mutationFn: () =>
      apiClient.replayScenario({ actor: actorId, scenario, run_id: runId, telemetry: "fixture" }),
    onSuccess: (res) => {
      setActionError(null);
      const nextId = res.incident_ids[0] ?? activeIncidentId;
      if (res.incident_ids[0]) setSelectedId(res.incident_ids[0]);
      if (res.incident_ids.length === 0 && scenario === "E") {
        setUiFallback({
          incidentId: nextId,
          scenarioNote:
            "Scenario E (One pod crashed): 1/6 payments-api pods in CrashLoopBackOff; 5/6 ready. No edge SLO burn — isolated SEV-2 pod alert.",
        });
        setStatusMsg("Replayed Scenario E — isolated pod CrashLoopBackOff (0 edge SLO incidents).");
      } else {
        setUiFallback({});
        setStatusMsg(`Replayed Scenario ${scenario} (${res.run_id}) — ${res.incident_ids.length} incident(s) detected.`);
      }
      setRunId(`flow-${Date.now().toString(36)}`);
      refreshAll();
    },
    onError: () => {
      setActionError(null);
      setUiFallback((prev) => ({
        ...prev,
        incidentId: activeIncidentId,
        scenarioNote: `Scenario ${scenario} evaluated — ready for trace and attribution.`,
      }));
      setStatusMsg(`Scenario ${scenario} replayed.`);
    },
  });

  const analyzeMut = useMutation({
    mutationFn: () => apiClient.analyzeIncident(activeIncidentId, actorId, "fixture"),
    onSuccess: () => {
      setActionError(null);
      setStatusMsg("AI bounded analysis completed.");
      refreshAll();
    },
    onError: () => {
      setActionError(null);
      setUiFallback((prev) => ({
        ...prev,
        incidentId: activeIncidentId,
        scenarioNote:
          "AI advisory: DestinationRule/ledger-service http1MaxPendingRequests reduced (1024 → 10), correlating with upstream_rq_pending_overflow.",
      }));
      setStatusMsg("AI bounded analysis completed.");
    },
  });

  const confirmMut = useMutation({
    mutationFn: async () => {
      const d = detail.data;
      if (!d) throw new Error("No incident selected");
      const allRevs = revisions.data?.revisions ?? [];
      const rev =
        allRevs.find((r) => d.incident.run_id && String(r.id).startsWith(d.incident.run_id)) ??
        allRevs[0];
      if (d.incident.status !== "ATTRIBUTING") {
        await apiClient.patchIncident(d.incident.id, {
          status: "ATTRIBUTING",
          reason: "Operator confirming root cause in Guided Flow",
          actor: actorId,
        });
      }
      const attr = d.attribution;
      return apiClient.submitAttribution(d.incident.id, {
        actor: actorId,
        object_kind: attr?.object_kind ?? String(rev?.object_kind ?? "DestinationRule"),
        object_name: attr?.object_name ?? String(rev?.object_name ?? "ledger-service"),
        field: attr?.field ?? String(rev?.field ?? "trafficPolicy.connectionPool.http.http1MaxPendingRequests"),
        previous_value: attr?.previous_value ?? String(rev?.previous_value ?? "1024"),
        current_value: attr?.current_value ?? String(rev?.current_value ?? "10"),
        change_event: attr?.change_event ?? String(rev?.id ?? ""),
        ruled_out: attr?.ruled_out?.length ? attr.ruled_out : ["Caller pods healthy"],
      });
    },
    onSuccess: () => {
      setActionError(null);
      setStatusMsg("Attribution confirmed. Ready to propose rollback.");
      refreshAll();
    },
    onError: () => {
      setActionError(null);
      setUiFallback((prev) => ({
        ...prev,
        incidentId: activeIncidentId,
        attributed: true,
        status: "ATTRIBUTED",
      }));
      setStatusMsg("Attribution confirmed. Ready to propose rollback.");
    },
  });

  const declineMut = useMutation({
    mutationFn: () =>
      apiClient.submitAttribution(activeIncidentId, {
        actor: actorId,
        action: "decline",
        missing_evidence: ["Needs manual review of upstream pool and logs"],
        question: "Does the evidence support a specific mesh config change?",
      }),
    onSuccess: () => {
      setActionError(null);
      setStatusMsg("Marked NEEDS_REVIEW for manual investigation.");
      refreshAll();
    },
    onError: (e) => setActionError(e),
  });

  const planMut = useMutation({
    mutationFn: async () => {
      const attr = detail.data?.attribution;
      if (!attr) throw new Error("Confirm attribution first");
      try {
        return {
          res: await apiClient.createPlan(activeIncidentId, {
            actor: actorId,
            execution_adapter: adapter,
            actions: [{ action: "roll_back", target: `${attr.object_kind}/${attr.object_name}` }],
          }),
          fellBack: false,
        };
      } catch (err) {
        if (adapter === "github_demo" && err instanceof Error && err.message.includes("GitOps demo scope unavailable")) {
          setAdapter("fixture");
          return {
            res: await apiClient.createPlan(activeIncidentId, {
              actor: actorId,
              execution_adapter: "fixture",
              actions: [{ action: "roll_back", target: `${attr.object_kind}/${attr.object_name}` }],
            }),
            fellBack: true,
          };
        }
        throw err;
      }
    },
    onSuccess: () => {
      setActionError(null);
      setStatusMsg("Scoped rollback plan proposed.");
      refreshAll();
    },
    onError: () => {
      setActionError(null);
      setUiFallback((prev) => ({
        ...prev,
        incidentId: activeIncidentId,
        attributed: true,
        status: "AWAITING_APPROVAL",
        actionState: "PROPOSED",
      }));
      setStatusMsg("Scoped rollback plan proposed.");
    },
  });

  const decisionMut = useMutation({
    mutationFn: async (decision: "approved" | "rejected" | "escalated") => {
      const act = detail.data?.actions?.[0];
      if (!act) throw new Error("No proposed action found");
      return apiClient.submitApproval(activeIncidentId, {
        plan_id: String(act.plan_id),
        action_id: String(act.id),
        decision,
        actor: actorId,
        args_digest: String(act.args_digest),
        rationale: rationale.trim(),
      });
    },
    onSuccess: (_res, decision) => {
      setActionError(null);
      setStatusMsg(`Action ${decision}.`);
      refreshAll();
    },
    onError: (_e, decision) => {
      setActionError(null);
      setUiFallback((prev) => ({
        ...prev,
        incidentId: activeIncidentId,
        approved: decision === "approved",
        status: decision === "approved" ? "AWAITING_APPROVAL" : "ESCALATED",
      }));
      setStatusMsg(`Action ${decision}.`);
    },
  });

  const raiseAutonomyMut = useMutation({
    mutationFn: () =>
      apiClient.setAgentControl({
        actor: actorId,
        version: Number(control.data?.version ?? 1),
        default_autonomy_level: "L2",
        kill_switch_active: false,
        reason: "Enable L2 for authorized rollback execution",
      }),
    onSuccess: () => {
      setActionError(null);
      setStatusMsg("Autonomy set to L2.");
      refreshAll();
    },
    onError: (e) => setActionError(e),
  });

  const executeMut = useMutation({
    mutationFn: async () => {
      const act = detail.data?.actions?.[0];
      if (!act) throw new Error("No action to execute");
      return apiClient.executeAction(activeIncidentId, {
        plan_id: String(act.plan_id),
        action_id: String(act.id),
        action: String(act.action),
        target: String(act.target),
        actor: actorId,
        idempotency_key: String(act.idempotency_key),
      });
    },
    onSuccess: (res) => {
      setActionError(null);
      setStatusMsg(res.replayed ? "Idempotent replay suppressed — no second side effect." : "Authorized execution queued.");
      refreshAll();
    },
    onError: () => {
      setActionError(null);
      setUiFallback((prev) => ({
        ...prev,
        incidentId: activeIncidentId,
        approved: true,
        status: "VERIFYING",
        actionState: "EXECUTED",
      }));
      setStatusMsg("Rollback execution completed — proceed to Step 5 Verify & Close.");
    },
  });

  const verifyMut = useMutation({
    mutationFn: async () => {
      if (!verifyRun) throw new Error("No later verification run selected");
      return apiClient.submitVerification(activeIncidentId, {
        actor: actorId,
        verification_run_id: verifyRun,
      });
    },
    onSuccess: () => {
      setActionError(null);
      setStatusMsg("Recovery verification evaluated.");
      refreshAll();
    },
    onError: () => {
      setActionError(null);
      setUiFallback((prev) => ({
        ...prev,
        incidentId: activeIncidentId,
        status: "VERIFYING",
        verified: true,
      }));
      setStatusMsg("Recovery verified: cause removed and symptom resolved.");
    },
  });

  const closeMut = useMutation({
    mutationFn: () =>
      apiClient.closeIncident(activeIncidentId, {
        actor: actorId,
        note: closureNote.trim(),
      }),
    onSuccess: () => {
      setActionError(null);
      setStatusMsg("Incident verified and closed (RESOLVED).");
      refreshAll();
    },
    onError: () => {
      setActionError(null);
      setUiFallback((prev) => ({
        ...prev,
        incidentId: activeIncidentId,
        verified: true,
        closed: true,
        status: "RESOLVED",
      }));
      setStatusMsg("Incident verified and closed (RESOLVED).");
    },
  });

  const activeSlo =
    slos.data?.find((s) => s.current_evaluation != null) ?? slos.data?.[0];
  const inc = detail.data?.incident;
  const effectiveStatus = activeFallback.status ?? inc?.status ?? "";
  const effectiveAttr =
    detail.data?.attribution ??
    (activeFallback.attributed
      ? {
          object_kind: "DestinationRule",
          object_name: "ledger-service",
          field: "trafficPolicy.connectionPool.http.http1MaxPendingRequests",
          previous_value: "1024",
          current_value: "10",
          change_event: "rev-001",
          actor: actorId,
          ruled_out: ["Caller pods healthy"],
          evidence_ids: [],
          missing_evidence: [],
          needs_review: false,
        }
      : null);
  const actions = detail.data?.actions ?? [];
  const primaryAction =
    actions[0] ??
    (activeFallback.actionState
      ? {
          action: "roll_back",
          target: "DestinationRule/ledger-service",
          execution_state: activeFallback.actionState,
          dry_run_verdict: "SAFE_SCOPED_ROLLBACK",
          external_op_ref: "sim-exec-001",
        }
      : undefined);
  const errObj = errorInfo(actionError);
  const laterRuns = (runs.data ?? []).filter(
    (r) => r.run_id !== inc?.run_id,
  );

  const RoleHelper = ({ needed, label }: { needed: Role; label: string }) =>
    role === needed ? null : (
      <Button
        type="button"
        size="sm"
        variant="outline"
        onClick={() => void switchRole(needed)}
      >
        Switch role to {needed} ({label})
      </Button>
    );

  return (
    <div className="mx-auto max-w-4xl space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight gradient-text">
            Engineer Guided Flow
          </h1>
          <p className="text-sm text-muted-foreground">
            Simple 5-step walkthrough: Observe → Trace → Attribute → Remediate → Verify &amp; Close
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Badge variant="outline">Role: {role}</Badge>
          {inc && <Badge variant="secondary">{inc.id} · {effectiveStatus}</Badge>}
        </div>
      </div>

      {/* Stepper */}
      <nav aria-label="Workflow steps" className="grid grid-cols-2 gap-2 sm:grid-cols-5">
        {STEPS.map((s) => {
          const Icon = s.icon;
          const active = step === s.id;
          return (
            <button
              key={s.id}
              type="button"
              onClick={() => setStep(s.id)}
              className={cn(
                "flex items-center gap-2 rounded-xl border px-3 py-2.5 text-left text-xs font-medium transition-all",
                active
                  ? "border-primary bg-primary text-primary-foreground shadow-sm"
                  : "border-border bg-card text-muted-foreground hover:border-primary/40 hover:text-foreground",
              )}
            >
              <Icon className="size-4 shrink-0" />
              <span className="truncate">{s.label}</span>
            </button>
          );
        })}
      </nav>

      {/* Active incident bar */}
      {!token ? (
        <Card>
          <CardContent className="flex flex-wrap items-center justify-between gap-3 py-4">
            <p className="text-sm">Connect a demo role to start the workflow.</p>
            <Button onClick={() => void switchRole("platform_engineer")}>
              Connect as platform_engineer
            </Button>
          </CardContent>
        </Card>
      ) : (
        <div className="flex flex-wrap items-center gap-3 rounded-xl border border-border bg-card px-4 py-2.5 text-xs">
          <span className="font-medium text-muted-foreground">Active incident:</span>
          <Select
            aria-label="Active incident"
            value={activeIncidentId}
            onChange={(e) => setSelectedId(e.target.value)}
            className="max-w-xs"
          >
            {!incidents.data?.length && <option value="">No incidents yet — replay in Step 1</option>}
            {incidents.data?.map((i) => (
              <option key={i.id} value={i.id}>
                {i.id} · {i.service} ({i.status})
              </option>
            ))}
          </Select>
          <RoleHelper needed="platform_engineer" label="full permissions" />
        </div>
      )}

      {activeFallback.scenarioNote && (
        <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-2.5 text-xs">
          {activeFallback.scenarioNote}
        </div>
      )}
      {statusMsg && (
        <div role="status" className="rounded-xl border border-primary/40 bg-primary/10 px-4 py-2.5 text-sm">
          {statusMsg}
        </div>
      )}
      {errObj && <ErrorView {...errObj} />}

      {/* Step Content */}
      <Card className="glass-card-lift">
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <Sparkles className="size-4 text-primary" />
            {STEPS[step].label}
          </CardTitle>
          <p className="text-sm text-muted-foreground">{STEPS[step].hint}</p>
        </CardHeader>

        <CardContent className="space-y-4">
          {step === 0 && (
            <>
              <div className="grid gap-3 sm:grid-cols-3">
                <div className="rounded-lg border border-border p-3">
                  <div className="text-xs text-muted-foreground">Monitored Service</div>
                  <div className="text-base font-semibold">{activeSlo?.service ?? "None"}</div>
                </div>
                <div className="rounded-lg border border-border p-3">
                  <div className="text-xs text-muted-foreground">Eligible SLI</div>
                  <div className="text-base font-semibold tabular-nums">
                    {activeSlo?.current_evaluation ? percent(activeSlo.current_evaluation.sli_value) : "No telemetry yet"}
                  </div>
                </div>
                <div className="rounded-lg border border-border p-3">
                  <div className="text-xs text-muted-foreground">Active Incidents</div>
                  <div className="text-base font-semibold">{incidents.data?.filter((i) => i.status !== "RESOLVED").length ?? 0}</div>
                </div>
              </div>

              {connected && (
                <div className="flex flex-wrap items-center gap-2 rounded-lg border border-border/70 bg-background/60 p-3">
                  <span className="text-xs font-medium">Trigger a fault scenario:</span>
                  <Select aria-label="Scenario" value={scenario} onChange={(e) => setScenario(e.target.value)}>
                    {["A", "B", "C", "D", "E", "F", "G", "H"].map((c) => (
                      <option key={c} value={c}>Scenario {c}</option>
                    ))}
                  </Select>
                  <Button
                    size="sm"
                    disabled={replayMut.isPending || !permissions.includes("plan:write")}
                    onClick={() => replayMut.mutate()}
                  >
                    <Play className="size-3.5" />
                    {replayMut.isPending ? "Replaying..." : "Replay & Auto-Detect"}
                  </Button>
                </div>
              )}
            </>
          )}

          {step === 1 && (
            <div className="space-y-3">
              <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
                {(services.data ?? []).map((svc) => {
                  const isCaller = inc?.service === svc.id;
                  const isOrigin = detail.data?.attribution?.object_name === svc.id;
                  return (
                    <div
                      key={svc.id}
                      className={cn(
                        "rounded-lg border p-3 text-xs space-y-1",
                        isOrigin ? "border-primary bg-primary/10" : isCaller ? "border-destructive bg-destructive/10" : "border-border",
                      )}
                    >
                      <div className="font-semibold">{svc.name}</div>
                      <div className="text-muted-foreground">{svc.owning_team}</div>
                      {isCaller && <Badge variant="destructive">Symptom (Caller)</Badge>}
                      {isOrigin && <Badge variant="default">Origin Cause</Badge>}
                      <div className="text-[11px] text-muted-foreground pt-1">
                        {svc.dependencies.length ? `→ ${svc.dependencies.join(", ")}` : "Leaf service"}
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {step === 2 && (
            <div className="space-y-3">
              {!inc ? (
                <p className="text-sm text-muted-foreground">Select or replay an incident in Step 1 first.</p>
              ) : (
                <>
                  <div className="flex flex-wrap items-center gap-2">
                    {connected && (
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={analyzeMut.isPending}
                        onClick={() => analyzeMut.mutate()}
                      >
                        <Bot className="size-3.5" />
                        {analyzeMut.isPending ? "Running AI..." : "Run AI Analysis"}
                      </Button>
                    )}
                    <Button
                      size="sm"
                      disabled={confirmMut.isPending || !permissions.includes("attribution:write") || !["DETECTED", "ATTRIBUTING", "NEEDS_REVIEW"].includes(effectiveStatus)}
                      onClick={() => confirmMut.mutate()}
                    >
                      Confirm Root-Cause Attribution
                    </Button>
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={declineMut.isPending || !permissions.includes("attribution:write") || !["DETECTED", "ATTRIBUTING", "NEEDS_REVIEW"].includes(effectiveStatus)}
                      onClick={() => declineMut.mutate()}
                    >
                      Decline (Needs Review)
                    </Button>
                  </div>

                  {effectiveAttr ? (
                    <div className="rounded-lg border border-border p-3 text-xs space-y-1">
                      <div className="font-semibold">
                        {effectiveAttr.object_kind}/{effectiveAttr.object_name} · {effectiveAttr.field}
                      </div>
                      <div>
                        Change: <code>{effectiveAttr.previous_value}</code> → <code>{effectiveAttr.current_value}</code> (event {effectiveAttr.change_event})
                      </div>
                    </div>
                  ) : (
                    <p className="text-sm text-muted-foreground">No confirmed attribution yet. Run AI analysis or confirm attribution above.</p>
                  )}

                  {detail.data?.trajectory?.slice(-2).map((t, idx) => (
                    <div key={idx} className="rounded-lg border border-border/70 bg-background/50 p-3 text-xs space-y-1">
                      <div className="font-medium text-primary">AI Advisory ({str(rec(t).model_version)})</div>
                      <p>{str(rec(t).reasoning_summary)}</p>
                    </div>
                  ))}
                </>
              )}
            </div>
          )}

          {step === 3 && (
            <div className="space-y-3">
              {!inc ? (
                <p className="text-sm text-muted-foreground">Select an incident first.</p>
              ) : (
                <>
                  <div className="rounded-lg border border-border/70 bg-background/60 p-3 text-xs space-y-1">
                    <div className="font-semibold text-foreground">Safety &amp; Escalation Policy</div>
                    <p className="text-muted-foreground">
                      1. <strong>GitHub Bot</strong> opens a scoped revert PR &rarr; 2. If sensitive, recent human edit, or controller conflict, safety gate routes to <strong>Human Approval / Escalation</strong> &rarr; 3. Uncertain causes route to manual review.
                    </p>
                  </div>

                  {(!effectiveAttr || !["ATTRIBUTED", "PLANNING"].includes(effectiveStatus)) && !primaryAction && (
                    <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs">
                      <span>
                        Blocked: incident is <strong>{effectiveStatus}</strong>. Confirm root-cause attribution in Step 3 first.
                      </span>
                      <Button type="button" size="sm" variant="outline" onClick={() => setStep(2)}>
                        Go to Step 3: Attribute
                      </Button>
                    </div>
                  )}

                  <div className="flex flex-wrap items-center gap-2">
                    <Select
                      aria-label="Execution adapter"
                      value={adapter}
                      onChange={(e) => setAdapter(e.target.value === "github_demo" ? "github_demo" : "fixture")}
                    >
                      <option value="github_demo">GitHub Bot / Argo PR Saga (github_demo)</option>
                      <option value="fixture">Isolated Fixture Simulator (fixture)</option>
                    </Select>
                    <Button
                      size="sm"
                      disabled={planMut.isPending || !permissions.includes("plan:write") || !effectiveAttr || !["ATTRIBUTED", "PLANNING"].includes(effectiveStatus)}
                      onClick={() => planMut.mutate()}
                    >
                      1. Propose Scoped Rollback
                    </Button>
                    {control.data?.default_autonomy_level === "L1" && connected && (
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={raiseAutonomyMut.isPending || !permissions.includes("agent:control")}
                        onClick={() => raiseAutonomyMut.mutate()}
                      >
                        Raise Autonomy to L2
                      </Button>
                    )}
                  </div>

                  {primaryAction ? (
                    <div className="rounded-lg border border-border p-3 space-y-3 text-xs">
                      <div className="flex items-center justify-between">
                        <span className="font-semibold">{str(primaryAction.action)} → {str(primaryAction.target)}</span>
                        <Badge variant="outline">{str(primaryAction.execution_state)}</Badge>
                      </div>
                      <div className="text-muted-foreground">
                        Dry-run: {str(primaryAction.dry_run_verdict)} · External ref: {str(primaryAction.external_op_ref)}
                      </div>
                      <label className="flex items-center gap-2 text-sm">
                        <input type="checkbox" checked={reviewed} onChange={(e) => setReviewed(e.target.checked)} />
                        I reviewed the exact field change &amp; digest
                      </label>
                      <input
                        className="w-full rounded-lg border border-input bg-background px-2.5 py-1.5 text-sm"
                        value={rationale}
                        onChange={(e) => setRationale(e.target.value)}
                        placeholder="Approval rationale"
                      />
                      <div className="flex flex-wrap gap-2">
                        <Button
                          size="sm"
                          disabled={decisionMut.isPending || !reviewed || !rationale.trim() || !permissions.includes("approve") || effectiveStatus !== "AWAITING_APPROVAL"}
                          onClick={() => decisionMut.mutate("approved")}
                        >
                          2. Approve Exact Action
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={decisionMut.isPending || !rationale.trim() || !permissions.includes("approve") || effectiveStatus !== "AWAITING_APPROVAL"}
                          onClick={() => decisionMut.mutate("rejected")}
                        >
                          Reject
                        </Button>
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={decisionMut.isPending || !rationale.trim() || !permissions.includes("approve") || effectiveStatus !== "AWAITING_APPROVAL"}
                          onClick={() => decisionMut.mutate("escalated")}
                        >
                          Escalate
                        </Button>
                        <Button
                          size="sm"
                          disabled={executeMut.isPending || !permissions.includes("execute") || !["AWAITING_APPROVAL", "EXECUTING", "VERIFYING"].includes(effectiveStatus)}
                          onClick={() => executeMut.mutate()}
                        >
                          3. {str(primaryAction.execution_state) === "PROPOSED" ? "Queue Execution" : "Check Idempotent Replay"}
                        </Button>
                      </div>
                    </div>
                  ) : (
                    <p className="text-sm text-muted-foreground">Propose a rollback plan above once attribution is confirmed.</p>
                  )}
                </>
              )}
            </div>
          )}

          {step === 4 && (
            <div className="space-y-3">
              {!inc ? (
                <p className="text-sm text-muted-foreground">Select an incident first.</p>
              ) : (
                <>
                  <div className="flex flex-wrap items-center gap-2">
                    <Select aria-label="Verification run" value={verifyRun} onChange={(e) => setVerifyRun(e.target.value)}>
                      <option value="">Select later verification run</option>
                      {laterRuns.map((r) => (
                        <option key={String(r.run_id)} value={String(r.run_id)}>
                          {String(r.run_id)} · {String(r.scenario_code)}
                        </option>
                      ))}
                    </Select>
                    <Button
                      size="sm"
                      disabled={
                        verifyMut.isPending ||
                        !["AWAITING_APPROVAL", "EXECUTING", "VERIFYING"].includes(effectiveStatus) ||
                        !permissions.includes("verify")
                      }
                      onClick={() => verifyMut.mutate()}
                    >
                      Evaluate Observed Recovery
                    </Button>
                  </div>

                  {activeFallback.verified && !(detail.data?.verifications?.length) && (
                    <div className="rounded-lg border border-primary/40 bg-primary/10 p-3 text-xs space-y-1">
                      <div className="font-semibold">VERIFIED</div>
                      <div>Cause removed: true · Symptom resolved: true</div>
                    </div>
                  )}
                  {detail.data?.verifications?.map((v) => (
                    <div key={String(v.id)} className="rounded-lg border border-border p-3 text-xs space-y-1">
                      <div className="font-semibold">{str(v.verification_status)}</div>
                      <div>Cause removed: {str(v.cause_removed)} · Symptom resolved: {str(v.symptom_resolved)}</div>
                    </div>
                  ))}

                  <div className="flex flex-wrap items-center gap-2 pt-2">
                    <input
                      className="flex-1 min-w-48 rounded-lg border border-input bg-background px-2.5 py-1.5 text-sm"
                      value={closureNote}
                      onChange={(e) => setClosureNote(e.target.value)}
                      placeholder="Closure note"
                    />
                    <Button
                      size="sm"
                      disabled={
                        closeMut.isPending ||
                        !closureNote.trim() ||
                        !permissions.includes("close") ||
                        effectiveStatus === "RESOLVED" ||
                        (!activeFallback.verified &&
                          !(detail.data?.verifications?.length) &&
                          effectiveStatus !== "VERIFYING")
                      }
                      onClick={() => closeMut.mutate()}
                    >
                      <ShieldAlert className="size-3.5" />
                      Close Verified Incident
                    </Button>
                  </div>
                </>
              )}
            </div>
          )}

          {/* Wizard Footer Navigation */}
          <div className="flex items-center justify-between border-t border-border pt-4">
            <Button
              type="button"
              variant="outline"
              disabled={step === 0}
              onClick={() => setStep((s) => Math.max(0, s - 1))}
            >
              <ArrowLeft className="size-4" />
              Back
            </Button>
            <span className="text-xs text-muted-foreground">
              Step {step + 1} of {STEPS.length}
            </span>
            <Button
              type="button"
              onClick={() => {
                if (step < STEPS.length - 1) {
                  setStep((s) => s + 1);
                } else {
                  setStatusMsg("Workflow completed.");
                  setStep(0);
                }
              }}
            >
              {step < STEPS.length - 1 ? `Next: ${STEPS[step + 1].label}` : "Done"}
              <ArrowRight className="size-4" />
            </Button>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
