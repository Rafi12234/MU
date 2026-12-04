import { useMemo, useState } from "react";
import {
  Activity,
  Code2,
  Database,
  FileText,
  GitCommitHorizontal,
  Sparkles,
} from "lucide-react";
import { str } from "@/lib/presentation";
import { formatBstTimestamp } from "@/lib/time";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Select } from "@/components/ui/primitives";
import { cn } from "@/lib/utils";

export interface StructuredObservationsProps {
  evidence: Array<Record<string, unknown>>;
  isLoading: boolean;
  citedIds: Set<string>;
  selectedEvidenceId: string | null;
  onSelectEvidence: (id: string) => void;
  selectedForCorrection: string[];
  onToggleCorrection: (id: string, checked: boolean) => void;
  canReview: boolean;
}

const LOG_PATTERNS: Array<[string, RegExp]> = [
  ["connection_pool", /connection.?pool|pool.?exhaust|upstream_cx|pool.?saturat/i],
  ["pending_overflow", /pending|overflow|overflowed|circuit.break/i],
  ["timeout", /timeout|timed.out|deadline/i],
  ["upstream_failure", /upstream|\b503\b|\b502\b/i],
  ["retry", /retry|retried/i],
  ["rate_limit", /rate.limit|\b429\b|local_rate/i],
  ["database", /database|postgres|sql/i],
  ["latency", /latency|slow/i],
];

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

function getService(item: Record<string, unknown>): string {
  const data = asRecord(item.data);
  if (typeof data.service === "string" && data.service) return data.service;
  const labels = asRecord(data.labels);
  if (typeof labels.service === "string" && labels.service) return labels.service;
  if (typeof data.object_name === "string" && data.object_name) return data.object_name;
  return "unknown";
}

function extractCategories(message: string): string[] {
  return LOG_PATTERNS.filter(([, re]) => re.test(message)).map(([name]) => name);
}

export function StructuredObservations({
  evidence,
  isLoading,
  citedIds,
  selectedEvidenceId,
  onSelectEvidence,
  selectedForCorrection,
  onToggleCorrection,
  canReview,
}: StructuredObservationsProps) {
  const [kindFilter, setKindFilter] = useState<string>("all");
  const [serviceFilter, setServiceFilter] = useState<string>("");
  const [rawOpenIds, setRawOpenIds] = useState<Record<string, boolean>>({});

  const services = useMemo(() => {
    const set = new Set<string>();
    for (const item of evidence) {
      const svc = getService(item);
      if (svc !== "unknown") set.add(svc);
    }
    return [...set].sort();
  }, [evidence]);

  const maxSpanDurationMs = useMemo(() => {
    let max = 1;
    for (const item of evidence) {
      if (item.kind === "span") {
        const data = asRecord(item.data);
        if (typeof data.duration_ns === "number") {
          max = Math.max(max, data.duration_ns / 1_000_000);
        }
      }
    }
    return max;
  }, [evidence]);

  const filtered = useMemo(() => {
    return evidence.filter((item) => {
      const id = String(item.id);
      const kind = str(item.kind);
      if (kindFilter === "cited" && !citedIds.has(id)) return false;
      if (kindFilter !== "all" && kindFilter !== "cited" && kind !== kindFilter) return false;
      if (serviceFilter && getService(item) !== serviceFilter) return false;
      return true;
    });
  }, [evidence, kindFilter, serviceFilter, citedIds]);

  const counts = useMemo(() => {
    const map: Record<string, number> = {
      all: evidence.length,
      cited: 0,
      log: 0,
      span: 0,
      metric: 0,
      revision: 0,
    };
    for (const item of evidence) {
      const id = String(item.id);
      const kind = str(item.kind);
      if (citedIds.has(id)) map.cited += 1;
      if (kind in map) map[kind] += 1;
    }
    return map;
  }, [evidence, citedIds]);

  const toggleRaw = (id: string) => {
    setRawOpenIds((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  return (
    <Card data-testid="structured-observations">
      <CardHeader className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <CardTitle>Linked Observations</CardTitle>
            <p className="mt-1 text-xs text-muted-foreground">
              Run-scoped logs, trace spans, metrics, and revisions with structured parsing and optional raw JSON view.
            </p>
          </div>
          {services.length > 0 && (
            <Select
              aria-label="Filter observations by service"
              value={serviceFilter}
              onChange={(e) => setServiceFilter(e.target.value)}
            >
              <option value="">All services</option>
              {services.map((svc) => (
                <option key={svc} value={svc}>
                  {svc}
                </option>
              ))}
            </Select>
          )}
        </div>

        <div className="flex flex-wrap gap-1.5">
          {(
            [
              ["all", "All"],
              ["cited", "Cited by AI"],
              ["log", "Logs"],
              ["span", "Trace Spans"],
              ["metric", "Metrics"],
              ["revision", "Revisions"],
            ] as const
          ).map(([key, label]) => (
            <Button
              key={key}
              type="button"
              size="sm"
              variant={kindFilter === key ? "default" : "outline"}
              onClick={() => setKindFilter(key)}
            >
              {label} ({counts[key] ?? 0})
            </Button>
          ))}
        </div>
      </CardHeader>

      <CardContent className="space-y-3">
        {isLoading ? (
          <p className="text-sm text-muted-foreground">Loading evidence…</p>
        ) : filtered.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            No linked evidence matches the current filter.
          </p>
        ) : (
          filtered.map((item) => {
            const id = String(item.id);
            const kind = str(item.kind);
            const data = asRecord(item.data);
            const service = getService(item);
            const isCited = citedIds.has(id);
            const isFocused = selectedEvidenceId === id;
            const showRaw = Boolean(rawOpenIds[id]);
            const restricted = data.restricted === true;

            return (
              <div
                key={id}
                id={`evidence-${id}`}
                onClick={() => onSelectEvidence(id)}
                className={cn(
                  "rounded-xl border p-3 transition-all space-y-2.5",
                  isFocused
                    ? "border-primary bg-primary/5 ring-2 ring-primary/25"
                    : "border-border/70 bg-background/60 hover:border-primary/40",
                )}
              >
                {/* Header bar */}
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Badge variant="outline" className="gap-1 font-mono text-[11px]">
                      {kind === "log" ? (
                        <FileText className="size-3 text-primary" />
                      ) : kind === "span" ? (
                        <Activity className="size-3 text-primary" />
                      ) : kind === "revision" ? (
                        <GitCommitHorizontal className="size-3 text-amber-500" />
                      ) : (
                        <Database className="size-3 text-primary" />
                      )}
                      {kind.toUpperCase()} · {id}
                    </Badge>
                    <Badge variant="secondary" className="font-mono text-[11px]">
                      {service}
                    </Badge>
                    {isCited && (
                      <Badge variant="default" className="gap-1 text-[10px]">
                        <Sparkles className="size-2.5" />
                        AI Cited
                      </Badge>
                    )}
                  </div>

                  <div className="flex items-center gap-2">
                    <label
                      className="flex items-center gap-1.5 text-xs text-muted-foreground"
                      onClick={(e) => e.stopPropagation()}
                    >
                      <input
                        type="checkbox"
                        disabled={!canReview}
                        checked={selectedForCorrection.includes(id)}
                        onChange={(e) => onToggleCorrection(id, e.target.checked)}
                      />
                      Include in correction
                    </label>
                    <Button
                      type="button"
                      size="sm"
                      variant="ghost"
                      onClick={(e) => {
                        e.stopPropagation();
                        toggleRaw(id);
                      }}
                    >
                      <Code2 className="size-3.5" />
                      {showRaw ? "Hide JSON" : "Raw JSON"}
                    </Button>
                  </div>
                </div>

                {/* Structured body */}
                {restricted ? (
                  <p className="text-xs italic text-muted-foreground">
                    Payload restricted by privacy policy for current role.
                  </p>
                ) : kind === "log" ? (
                  <div className="space-y-1.5">
                    <div className="flex flex-wrap items-center gap-1.5 text-xs">
                      <Badge
                        variant={
                          String(data.level ?? "").toUpperCase() === "ERROR"
                            ? "destructive"
                            : "outline"
                        }
                      >
                        {str(data.level ?? "INFO")}
                      </Badge>
                      {typeof data.timestamp === "string" && (
                        <span className="font-mono text-[11px] text-muted-foreground">
                          {formatBstTimestamp(data.timestamp)}
                        </span>
                      )}
                      {extractCategories(str(data.message)).map((cat) => (
                        <span
                          key={cat}
                          className="rounded-full border border-amber-500/40 bg-amber-500/10 px-2 py-0.5 font-mono text-[10px] text-amber-600 dark:text-amber-400"
                        >
                          #{cat}
                        </span>
                      ))}
                    </div>
                    <p className="rounded-lg border border-border/60 bg-muted/40 p-2.5 font-mono text-xs leading-relaxed break-all">
                      {str(data.message)}
                    </p>
                  </div>
                ) : kind === "span" ? (
                  (() => {
                    const attrs = asRecord(data.attributes);
                    const durationMs =
                      typeof data.duration_ns === "number"
                        ? data.duration_ns / 1_000_000
                        : 0;
                    const pct = Math.max(8, Math.min(100, (durationMs / maxSpanDurationMs) * 100));
                    const statusCode = Number(data.status_code ?? 0);
                    const isError =
                      statusCode >= 400 ||
                      String(attrs.otel_status ?? "").toUpperCase().includes("ERROR");

                    return (
                      <div className="space-y-2 text-xs">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-mono font-medium">
                            {str(attrs.operation ?? "span")}
                          </span>
                          <div className="flex items-center gap-1.5">
                            {statusCode > 0 && (
                              <Badge variant={isError ? "destructive" : "secondary"}>
                                HTTP {statusCode}
                              </Badge>
                            )}
                            {typeof attrs.response_flags === "string" && (
                              <Badge variant="outline" className="font-mono">
                                {attrs.response_flags}
                              </Badge>
                            )}
                            <span className="font-mono tabular-nums text-muted-foreground">
                              {durationMs.toFixed(1)}ms
                            </span>
                          </div>
                        </div>
                        <div className="h-2.5 w-full overflow-hidden rounded-full bg-muted">
                          <div
                            className={cn(
                              "h-full rounded-full transition-all duration-500",
                              isError ? "bg-destructive" : "bg-primary",
                            )}
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                        {typeof data.started_at === "string" && (
                          <p className="text-[11px] text-muted-foreground">
                            Started {formatBstTimestamp(data.started_at)}
                            {attrs.retries ? ` · retries: ${str(attrs.retries)}` : ""}
                          </p>
                        )}
                      </div>
                    );
                  })()
                ) : kind === "metric" ? (
                  <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border/60 bg-background/80 p-2.5 text-xs">
                    <div className="space-y-0.5">
                      <p className="font-mono font-medium text-foreground">{str(data.name)}</p>
                      <p className="text-[11px] text-muted-foreground">
                        {typeof data.window_start === "string"
                          ? `${formatBstTimestamp(data.window_start)} → ${formatBstTimestamp(String(data.window_end ?? ""))}`
                          : "Observed sample"}
                      </p>
                    </div>
                    <div className="text-right">
                      <span className="text-lg font-bold tabular-nums text-primary">
                        {typeof data.value === "number"
                          ? data.value.toLocaleString()
                          : str(data.value)}
                      </span>
                    </div>
                  </div>
                ) : kind === "revision" ? (
                  <div className="rounded-lg border border-amber-500/40 bg-amber-500/5 p-2.5 text-xs space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant="outline">{str(data.source_type ?? "change")}</Badge>
                      <span className="font-mono font-semibold">
                        {str(data.object_kind)}/{str(data.object_name)}
                      </span>
                      <span className="font-mono text-muted-foreground">
                        {str(data.external_id ?? data.id)}
                      </span>
                    </div>
                    <p className="font-mono text-[11px] text-muted-foreground break-all">
                      {str(data.field)}: {str(data.previous_value)} → {str(data.current_value)}
                    </p>
                  </div>
                ) : (
                  <p className="text-xs text-muted-foreground">
                    Structured preview unavailable — open Raw JSON to inspect.
                  </p>
                )}

                {showRaw && (
                  <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-all rounded-lg border border-border bg-background p-2.5 text-xs">
                    {JSON.stringify(item.data, null, 2)}
                  </pre>
                )}
              </div>
            );
          })
        )}
      </CardContent>
    </Card>
  );
}
