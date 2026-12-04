import { useState } from "react";
import {
  AlertTriangle,
  Check,
  ChevronDown,
  ChevronRight,
  Flame,
  History,
  Route,
  Zap,
} from "lucide-react";
import type { BlastRadiusDto, HistoryEventDto, IncidentStatus } from "@/lib/contracts";
import { formatBstTimestamp } from "@/lib/time";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";

const PIPELINE_STAGES: IncidentStatus[] = [
  "DETECTED",
  "ATTRIBUTING",
  "ATTRIBUTED",
  "PLANNING",
  "AWAITING_APPROVAL",
  "EXECUTING",
  "VERIFYING",
  "RESOLVED",
];

export function IncidentLifecycleStepper({ status }: { status: IncidentStatus }) {
  const isSpecial = status === "NEEDS_REVIEW" || status === "ESCALATED";
  const activeIdx = PIPELINE_STAGES.indexOf(status);

  return (
    <div className="space-y-2" data-testid="incident-lifecycle-stepper">
      <div className="flex items-center justify-between gap-2 text-xs">
        <span className="font-medium text-muted-foreground">Incident lifecycle</span>
        {isSpecial && (
          <Badge variant="destructive" className="gap-1">
            <AlertTriangle className="size-3" />
            {status.replaceAll("_", " ")}
          </Badge>
        )}
      </div>
      <div className="overflow-x-auto pb-1">
        <ol className="flex min-w-[600px] items-center gap-1.5">
          {PIPELINE_STAGES.map((stage, idx) => {
            const completed = activeIdx > idx;
            const current = activeIdx === idx;
            return (
              <li key={stage} className="flex flex-1 items-center gap-1.5">
                <div
                  className={cn(
                    "flex w-full items-center justify-center gap-1 rounded-lg border px-2 py-1.5 text-[10px] font-semibold tracking-tight transition-colors",
                    current
                      ? "border-primary bg-primary text-primary-foreground"
                      : completed
                        ? "border-primary/40 bg-primary/10 text-primary"
                        : "border-border/60 bg-background/50 text-muted-foreground",
                  )}
                >
                  {completed && <Check className="size-3 shrink-0" />}
                  <span className="truncate">{stage.replaceAll("_", " ")}</span>
                </div>
              </li>
            );
          })}
        </ol>
      </div>
    </div>
  );
}

export function BlastRadiusCard({ blast }: { blast: BlastRadiusDto }) {
  const maxErrors = Math.max(1, blast.user_visible_errors, blast.internal_failed_attempts);
  const visiblePct = Math.max(6, (blast.user_visible_errors / maxErrors) * 100);
  const internalPct = Math.max(6, (blast.internal_failed_attempts / maxErrors) * 100);

  return (
    <div
      className="@container rounded-xl border border-destructive/30 bg-destructive/5 p-3 space-y-3"
      data-testid="blast-radius-card"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-destructive">
          <Flame className="size-3.5" />
          Blast Radius &amp; Retry Amplification
        </span>
        <div className="flex flex-wrap gap-1.5">
          <Badge variant="destructive" className="gap-1 font-mono text-[10px]">
            <Zap className="size-2.5" />
            {blast.load_amplification}× amplification
          </Badge>
          <Badge variant="outline" className="font-mono text-[10px]">
            {blast.attempts_per_failed_request} attempts/fail
          </Badge>
        </div>
      </div>

      <div className="grid gap-3 sm:grid-cols-2">
        <div className="space-y-1.5 text-xs">
          <div className="flex items-center justify-between">
            <span className="text-muted-foreground">User-visible errors</span>
            <span className="font-mono font-semibold tabular-nums">
              {blast.user_visible_errors.toLocaleString()}
            </span>
          </div>
          <div className="h-2 overflow-hidden rounded-full bg-muted">
            <div
              className="h-full rounded-full bg-amber-500 transition-all duration-500"
              style={{ width: `${visiblePct}%` }}
            />
          </div>

          <div className="flex items-center justify-between pt-1">
            <span className="text-muted-foreground">Internal failed attempts</span>
            <span className="font-mono font-semibold tabular-nums text-destructive">
              {blast.internal_failed_attempts.toLocaleString()}
            </span>
          </div>
          <div className="h-2 overflow-hidden rounded-full bg-muted">
            <div
              className="h-full rounded-full bg-destructive transition-all duration-500"
              style={{ width: `${internalPct}%` }}
            />
          </div>
        </div>

        <div className="space-y-2 text-xs">
          <div>
            <p className="text-[11px] text-muted-foreground mb-1">Affected services</p>
            <div className="flex flex-wrap gap-1">
              {blast.affected_services.map((svc) => (
                <Badge key={svc} variant="secondary" className="font-mono text-[10px]">
                  {svc}
                </Badge>
              ))}
            </div>
          </div>
          {blast.affected_routes.length > 0 && (
            <div>
              <p className="text-[11px] text-muted-foreground mb-1 inline-flex items-center gap-1">
                <Route className="size-3" />
                Affected routes &amp; journeys
              </p>
              <div className="flex flex-wrap gap-1">
                {blast.affected_routes.map((route) => (
                  <Badge key={route} variant="outline" className="font-mono text-[10px]">
                    {route}
                  </Badge>
                ))}
                {blast.affected_journeys.map((j) => (
                  <Badge key={j} variant="outline" className="text-[10px]">
                    {j}
                  </Badge>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

export function AuditTimeline({
  title = "Audit timeline",
  events,
  onSelectEvidence,
}: {
  title?: string;
  events: HistoryEventDto[];
  onSelectEvidence?: (id: string) => void;
}) {
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});

  return (
    <Card data-testid="audit-timeline">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <History className="size-4 text-primary" />
          {title}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        {events.length === 0 ? (
          <p className="text-sm text-muted-foreground">No audit events recorded.</p>
        ) : (
          events.map((e) => {
            const hasDiff = e.before_value != null || e.after_value != null;
            const isOpen = Boolean(expanded[e.id]);
            return (
              <div
                key={e.id}
                className="rounded-xl border border-border/70 bg-background/60 p-3 space-y-2"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Badge variant="outline" className="font-mono text-[11px]">
                      {e.event_type}
                    </Badge>
                    <Badge variant="secondary" className="text-[10px]">
                      {e.stage}
                    </Badge>
                    <span className="text-xs font-medium">{e.actor}</span>
                    <span className="text-[11px] text-muted-foreground">({e.role})</span>
                  </div>
                  <span className="font-mono text-[11px] text-muted-foreground">
                    {formatBstTimestamp(e.timestamp)}
                  </span>
                </div>

                <p className="text-sm">{e.note}</p>

                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1">
                    {e.evidence_ids.map((evId) =>
                      onSelectEvidence ? (
                        <button
                          key={evId}
                          type="button"
                          onClick={() => onSelectEvidence(evId)}
                          className="rounded border border-border bg-background px-1.5 py-0.5 font-mono text-[10px] text-primary hover:border-primary/60"
                        >
                          {evId}
                        </button>
                      ) : (
                        <Badge key={evId} variant="outline" className="font-mono text-[10px]">
                          {evId}
                        </Badge>
                      ),
                    )}
                  </div>

                  {hasDiff && (
                    <button
                      type="button"
                      onClick={() =>
                        setExpanded((prev) => ({ ...prev, [e.id]: !prev[e.id] }))
                      }
                      className="inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline"
                    >
                      {isOpen ? (
                        <ChevronDown className="size-3.5" />
                      ) : (
                        <ChevronRight className="size-3.5" />
                      )}
                      {isOpen ? "Hide state diff" : "Inspect state diff"}
                    </button>
                  )}
                </div>

                {hasDiff && isOpen && (
                  <div className="grid gap-2 pt-1 sm:grid-cols-2">
                    <div className="rounded-lg border border-border/60 bg-background p-2">
                      <p className="text-[10px] font-semibold uppercase text-muted-foreground mb-1">
                        Before
                      </p>
                      <pre className="whitespace-pre-wrap break-all text-[11px]">
                        {e.before_value ? JSON.stringify(e.before_value, null, 2) : "null"}
                      </pre>
                    </div>
                    <div className="rounded-lg border border-border/60 bg-background p-2">
                      <p className="text-[10px] font-semibold uppercase text-muted-foreground mb-1">
                        After
                      </p>
                      <pre className="whitespace-pre-wrap break-all text-[11px]">
                        {e.after_value ? JSON.stringify(e.after_value, null, 2) : "null"}
                      </pre>
                    </div>
                  </div>
                )}
              </div>
            );
          })
        )}
      </CardContent>
    </Card>
  );
}
