import { useMemo, useState } from "react";
import {
  Activity,
  ArrowRight,
  Bot,
  CheckCircle2,
  Database,
  FileText,
  GitCommitHorizontal,
  Network,
  Search,
  ShieldCheck,
  Terminal,
} from "lucide-react";
import type { IncidentDetailDto, ServiceDto } from "@/lib/contracts";
import { str } from "@/lib/presentation";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { ServiceTopologyGraph } from "@/components/ServiceTopologyGraph";
import { cn } from "@/lib/utils";

export interface AiBacktrackFlowProps {
  detail: IncidentDetailDto;
  evidence: Array<Record<string, unknown>>;
  services: ServiceDto[];
  selectedEvidenceId: string | null;
  onSelectEvidence: (id: string) => void;
}

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

function stringList(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is string => typeof item === "string" && item.length > 0);
}

function extractService(ev: Record<string, unknown>): string | null {
  const data = asRecord(ev.data);
  if (typeof data.service === "string" && data.service) return data.service;
  const labels = asRecord(data.labels);
  if (typeof labels.service === "string" && labels.service) return labels.service;
  if (typeof data.object_name === "string" && data.object_name) return data.object_name;
  return null;
}

function evidenceSummary(ev: Record<string, unknown>): string {
  const kind = str(ev.kind);
  const data = asRecord(ev.data);
  if (data.restricted === true) return "[restricted payload]";
  if (kind === "log") return str(data.message).slice(0, 110);
  if (kind === "span") {
    const attrs = asRecord(data.attributes);
    const ms =
      typeof data.duration_ns === "number"
        ? `${(data.duration_ns / 1_000_000).toFixed(0)}ms`
        : "";
    return `${str(attrs.operation)} · HTTP ${str(data.status_code)} ${ms}`.trim();
  }
  if (kind === "metric") return `${str(data.name)} = ${str(data.value)}`;
  if (kind === "revision") {
    return `${str(data.object_kind)}/${str(data.object_name)} · ${str(data.field)}`;
  }
  return str(ev.id);
}

export function AiBacktrackFlow({
  detail,
  evidence,
  services,
  selectedEvidenceId,
  onSelectEvidence,
}: AiBacktrackFlowProps) {
  const [showTopology, setShowTopology] = useState(true);
  const [selectedService, setSelectedService] = useState<string | null>(null);

  const evidenceById = useMemo(
    () => new Map(evidence.map((e) => [String(e.id), e])),
    [evidence],
  );

  const trajectorySteps = useMemo(() => detail.trajectory.slice(-10), [detail.trajectory]);

  const citedIds = useMemo(() => {
    const ids = new Set<string>();
    for (const id of detail.attribution?.evidence_ids ?? []) ids.add(id);
    for (const step of trajectorySteps) {
      const args = asRecord(step.tool_args);
      for (const id of stringList(args.evidence_ids)) ids.add(id);
    }
    return [...ids];
  }, [detail.attribution, trajectorySteps]);

  const matchedQueries = useMemo(() => {
    const citedSet = new Set(citedIds);
    return detail.query_records.map((q) => ({
      ...q,
      matchedIds: q.result_ids.filter((id) => citedSet.has(id)),
    }));
  }, [detail.query_records, citedIds]);

  const backtrackedServices = useMemo(() => {
    const ordered: string[] = [];
    const pushUnique = (svc: string | null | undefined) => {
      if (svc && !ordered.includes(svc)) ordered.push(svc);
    };
    for (const svc of detail.blast_radius?.affected_services ?? []) pushUnique(svc);
    pushUnique(detail.incident.service);
    for (const id of citedIds) {
      const ev = evidenceById.get(id);
      if (ev) pushUnique(extractService(ev));
    }
    pushUnique(detail.attribution?.object_name);
    return ordered;
  }, [detail, citedIds, evidenceById]);

  const rootCauseService =
    detail.attribution?.object_name ??
    backtrackedServices[backtrackedServices.length - 1] ??
    null;

  const latestStep = trajectorySteps[trajectorySteps.length - 1];

  return (
    <Card className="shine-effect" data-testid="ai-backtrack-flow">
      <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
        <div>
          <CardTitle className="flex items-center gap-2">
            <Bot className="size-4 text-primary" />
            AI Investigation &amp; Service Backtrack
          </CardTitle>
          <p className="mt-1 text-xs text-muted-foreground">
            Traces how AI reasoning accessed specific queries and raw logs/spans, then backtracked the failure to its origin service. Advisory only until confirmed.
          </p>
        </div>
        {services.length > 0 && (
          <Button
            type="button"
            size="sm"
            variant={showTopology ? "default" : "outline"}
            onClick={() => setShowTopology((prev) => !prev)}
          >
            <Network className="size-3.5" />
            {showTopology ? "Hide Service Path" : "Show Service Path"}
          </Button>
        )}
      </CardHeader>

      <CardContent className="@container space-y-5">
        {/* 4-Stage Visual Backtrack Chain */}
        <div className="grid gap-3 @xl:grid-cols-2 @4xl:grid-cols-4">
          {/* Stage 1: AI Finding */}
          <div className="rounded-xl border border-primary/30 bg-primary/5 p-3 space-y-2">
            <div className="flex items-center justify-between gap-1">
              <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-primary">
                <Bot className="size-3.5" />
                1. AI Finding
              </span>
              {latestStep && (
                <Badge variant="outline" className="text-[10px]">
                  {str(latestStep.model_version)}
                </Badge>
              )}
            </div>
            <p className="text-xs leading-relaxed text-foreground">
              {latestStep
                ? str(latestStep.reasoning_summary)
                : detail.attribution
                  ? `Attributed to ${detail.attribution.object_kind}/${detail.attribution.object_name} (${detail.attribution.change_event}).`
                  : "No persisted AI trajectory yet. Run bounded analysis to generate an evidence-bound hypothesis."}
            </p>
          </div>

          {/* Stage 2: Queries & Tools */}
          <div className="rounded-xl border border-border/70 bg-background/60 p-3 space-y-2">
            <div className="flex items-center justify-between gap-1">
              <span className="inline-flex items-center gap-1.5 text-xs font-semibold">
                <Search className="size-3.5 text-primary" />
                2. Queries Accessed
              </span>
              <Badge variant="secondary" className="text-[10px]">
                {matchedQueries.length}
              </Badge>
            </div>
            {matchedQueries.length === 0 ? (
              <p className="text-xs text-muted-foreground">No backend queries recorded.</p>
            ) : (
              <div className="space-y-1.5">
                {matchedQueries.map((q, idx) => (
                  <div
                    key={`${q.backend}-${idx}`}
                    className="rounded-lg border border-border/60 bg-background/80 p-2 text-[11px]"
                  >
                    <div className="flex items-center justify-between gap-1">
                      <Badge variant="outline" className="uppercase text-[10px]">
                        {q.backend}
                      </Badge>
                      <span className="font-mono text-muted-foreground">
                        {q.duration_ms ? `${q.duration_ms}ms` : `${q.result_ids.length} hits`}
                      </span>
                    </div>
                    <p className="mt-1 truncate font-mono text-[10px] text-muted-foreground" title={q.query_text}>
                      {q.query_text}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Stage 3: Accessed Logs / Spans / Metrics */}
          <div className="rounded-xl border border-border/70 bg-background/60 p-3 space-y-2">
            <div className="flex items-center justify-between gap-1">
              <span className="inline-flex items-center gap-1.5 text-xs font-semibold">
                <Terminal className="size-3.5 text-primary" />
                3. Cited Observations
              </span>
              <Badge variant="secondary" className="text-[10px]">
                {citedIds.length}
              </Badge>
            </div>
            {citedIds.length === 0 ? (
              <p className="text-xs text-muted-foreground">No evidence IDs cited yet.</p>
            ) : (
              <div className="space-y-1.5">
                {citedIds.map((id) => {
                  const ev = evidenceById.get(id);
                  const kind = ev ? str(ev.kind) : "record";
                  const svc = ev ? extractService(ev) : null;
                  const active = selectedEvidenceId === id;
                  return (
                    <button
                      key={id}
                      type="button"
                      onClick={() => onSelectEvidence(id)}
                      className={cn(
                        "w-full rounded-lg border p-2 text-left text-[11px] transition-colors",
                        active
                          ? "border-primary bg-primary/10 ring-1 ring-primary/40"
                          : "border-border/60 bg-background/80 hover:border-primary/50",
                      )}
                    >
                      <div className="flex items-center justify-between gap-1">
                        <span className="inline-flex items-center gap-1 font-mono font-semibold text-primary">
                          {kind === "log" ? (
                            <FileText className="size-3" />
                          ) : kind === "span" ? (
                            <Activity className="size-3" />
                          ) : (
                            <Database className="size-3" />
                          )}
                          {id}
                        </span>
                        {svc && (
                          <Badge variant="outline" className="text-[10px] font-mono">
                            {svc}
                          </Badge>
                        )}
                      </div>
                      {ev && (
                        <p className="mt-0.5 truncate text-[10px] text-muted-foreground">
                          {evidenceSummary(ev)}
                        </p>
                      )}
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          {/* Stage 4: Backtracked Service & Origin */}
          <div className="rounded-xl border border-amber-500/40 bg-amber-500/5 p-3 space-y-2">
            <div className="flex items-center justify-between gap-1">
              <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-amber-600 dark:text-amber-400">
                <GitCommitHorizontal className="size-3.5" />
                4. Service Backtrack
              </span>
              {rootCauseService && (
                <Badge variant="destructive" className="text-[10px]">
                  Origin
                </Badge>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-1 text-[11px]">
              {backtrackedServices.map((svc, idx) => (
                <span key={svc} className="inline-flex items-center gap-1">
                  <button
                    type="button"
                    onClick={() => setSelectedService(svc)}
                    className={cn(
                      "rounded-md border px-2 py-0.5 font-mono transition-colors",
                      svc === rootCauseService
                        ? "border-amber-500 bg-amber-500/15 font-semibold text-foreground"
                        : "border-border bg-background/80 text-muted-foreground hover:border-primary/50",
                    )}
                  >
                    {svc}
                  </button>
                  {idx < backtrackedServices.length - 1 && (
                    <ArrowRight className="size-3 text-muted-foreground" />
                  )}
                </span>
              ))}
            </div>
            {detail.attribution && (
              <div className="rounded-lg border border-border/60 bg-background/80 p-2 text-[11px] space-y-0.5">
                <p className="font-mono font-semibold text-foreground">
                  {detail.attribution.object_kind}/{detail.attribution.object_name}
                </p>
                <p className="truncate font-mono text-[10px] text-muted-foreground">
                  {detail.attribution.field}
                </p>
                <p className="font-mono text-[10px] text-amber-600 dark:text-amber-400">
                  {detail.attribution.previous_value} → {detail.attribution.current_value} ({detail.attribution.change_event})
                </p>
              </div>
            )}
          </div>
        </div>

        {/* Embedded Compact Service Topology for Visual Backtrack */}
        {showTopology && services.length > 0 && (
          <div className="rounded-xl border border-border/60 bg-background/40 p-3">
            <ServiceTopologyGraph
              services={services}
              highlightedServices={backtrackedServices}
              rootCauseService={rootCauseService}
              selectedServiceId={selectedService}
              onSelectService={setSelectedService}
              compact
            />
          </div>
        )}

        {/* Step-by-Step AI Trajectory Log */}
        <div className="space-y-2">
          <h4 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            Persisted AI Reasoning Steps ({trajectorySteps.length})
          </h4>
          {trajectorySteps.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              No persisted Gemini trajectory yet. A provider error or refused input does not count as a successful AI call.
            </p>
          ) : (
            <div className="space-y-2.5">
              {trajectorySteps.map((step, i) => {
                const args = asRecord(step.tool_args);
                const stepEvidenceIds = stringList(args.evidence_ids);
                const guardrails = stringList(step.guardrails_checked);
                const decision = str(step.decision ?? step.kind ?? "step");
                const toolName = typeof step.tool_name === "string" ? step.tool_name : "";
                const latencyMs =
                  typeof step.latency_ms === "number" ? `${Math.round(step.latency_ms)}ms` : null;

                return (
                  <div
                    key={i}
                    className="rounded-xl border border-border/70 bg-background/60 p-3 space-y-2"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <Badge variant={decision === "hypothesis" ? "default" : "outline"}>
                          Step {str(step.step_number ?? i + 1)} · {decision}
                        </Badge>
                        {toolName && (
                          <Badge variant="secondary" className="font-mono text-[11px]">
                            {toolName}()
                          </Badge>
                        )}
                        <span className="text-xs text-muted-foreground">
                          {str(step.model_version)} · {str(step.token_count)} tokens
                          {latencyMs ? ` · ${latencyMs}` : ""}
                        </span>
                      </div>
                      {guardrails.length > 0 && (
                        <div className="flex flex-wrap gap-1">
                          {guardrails.map((g) => (
                            <span
                              key={g}
                              className="inline-flex items-center gap-1 rounded-full border border-primary/30 bg-primary/5 px-2 py-0.5 text-[10px] text-primary"
                            >
                              <ShieldCheck className="size-2.5" />
                              {g}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>

                    <p className="text-sm leading-relaxed">{str(step.reasoning_summary)}</p>

                    {stepEvidenceIds.length > 0 && (
                      <div className="flex flex-wrap items-center gap-1.5 pt-0.5">
                        <span className="text-[11px] text-muted-foreground">Accessed:</span>
                        {stepEvidenceIds.map((evId) => (
                          <button
                            key={evId}
                            type="button"
                            onClick={() => onSelectEvidence(evId)}
                            className={cn(
                              "inline-flex items-center gap-1 rounded-md border px-2 py-0.5 font-mono text-[11px] transition-colors",
                              selectedEvidenceId === evId
                                ? "border-primary bg-primary text-primary-foreground"
                                : "border-border bg-background hover:border-primary/60",
                            )}
                          >
                            <CheckCircle2 className="size-3" />
                            {evId}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </CardContent>
    </Card>
  );
}
