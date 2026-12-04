import { useId, useMemo, useState } from "react";
import { AlertTriangle, CheckCircle2, Cpu, GitBranch, Layers, ShieldAlert } from "lucide-react";
import { Link } from "react-router-dom";
import type { IncidentSummaryDto, ServiceDto } from "@/lib/contracts";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";

export interface ServiceTopologyGraphProps {
  services: ServiceDto[];
  incidents?: IncidentSummaryDto[];
  highlightedServices?: string[];
  rootCauseService?: string | null;
  selectedServiceId?: string | null;
  onSelectService?: (serviceId: string) => void;
  compact?: boolean;
  filterServiceId?: string;
}

interface PositionedNode {
  service: ServiceDto;
  col: number;
  row: number;
  x: number;
  y: number;
}

interface TopologyEdge {
  from: PositionedNode;
  to: PositionedNode;
  impacted: boolean;
  onBacktrackPath: boolean;
}

const NODE_W = 184;
const NODE_H = 74;
const COL_GAP = 72;
const ROW_GAP = 20;
const PAD_X = 20;
const PAD_Y = 20;

function layoutServices(services: ServiceDto[]): {
  nodes: PositionedNode[];
  edges: TopologyEdge[];
  width: number;
  height: number;
} {
  if (services.length === 0) {
    return { nodes: [], edges: [], width: 640, height: 180 };
  }

  const byId = new Map(services.map((s) => [s.id, s]));
  const inDegree = new Map<string, number>();
  for (const s of services) inDegree.set(s.id, 0);
  for (const s of services) {
    for (const dep of s.dependencies) {
      if (byId.has(dep)) {
        inDegree.set(dep, (inDegree.get(dep) ?? 0) + 1);
      }
    }
  }

  const depth = new Map<string, number>();
  const queue: string[] = [];
  for (const s of services) {
    if ((inDegree.get(s.id) ?? 0) === 0) {
      depth.set(s.id, 0);
      queue.push(s.id);
    }
  }
  if (queue.length === 0) {
    depth.set(services[0].id, 0);
    queue.push(services[0].id);
  }

  let cursor = 0;
  while (cursor < queue.length) {
    const id = queue[cursor++];
    const currentDepth = depth.get(id) ?? 0;
    const svc = byId.get(id);
    if (!svc) continue;
    for (const dep of svc.dependencies) {
      if (!byId.has(dep)) continue;
      const nextDepth = Math.min(currentDepth + 1, services.length);
      if ((depth.get(dep) ?? -1) < nextDepth && nextDepth < services.length) {
        depth.set(dep, nextDepth);
        queue.push(dep);
      }
    }
  }

  for (const s of services) {
    if (!depth.has(s.id)) depth.set(s.id, 0);
  }

  // Place isolated leaf services (no callers and no callees) in the rightmost column
  // so entry/edge services stay cleanly aligned on the left.
  const maxConnectedDepth = Math.max(
    0,
    ...services
      .filter((s) => (inDegree.get(s.id) ?? 0) > 0 || s.dependencies.some((d) => byId.has(d)))
      .map((s) => depth.get(s.id) ?? 0),
  );
  if (maxConnectedDepth > 0) {
    for (const s of services) {
      const hasIncoming = (inDegree.get(s.id) ?? 0) > 0;
      const hasOutgoing = s.dependencies.some((d) => byId.has(d));
      if (!hasIncoming && !hasOutgoing) {
        depth.set(s.id, maxConnectedDepth);
      }
    }
  }

  const columns = new Map<number, ServiceDto[]>();
  for (const s of services) {
    const col = depth.get(s.id) ?? 0;
    const list = columns.get(col) ?? [];
    list.push(s);
    columns.set(col, list);
  }

  const colKeys = [...columns.keys()].sort((a, b) => a - b);
  const maxRows = Math.max(1, ...colKeys.map((c) => columns.get(c)?.length ?? 1));
  const totalHeight = PAD_Y * 2 + maxRows * NODE_H + Math.max(0, maxRows - 1) * ROW_GAP;
  const totalWidth =
    PAD_X * 2 + colKeys.length * NODE_W + Math.max(0, colKeys.length - 1) * COL_GAP;

  const nodes: PositionedNode[] = [];
  const nodeMap = new Map<string, PositionedNode>();

  for (const col of colKeys) {
    const list = columns.get(col) ?? [];
    const colHeight = list.length * NODE_H + Math.max(0, list.length - 1) * ROW_GAP;
    const startY = (totalHeight - colHeight) / 2;
    list.forEach((service, row) => {
      const node: PositionedNode = {
        service,
        col,
        row,
        x: PAD_X + col * (NODE_W + COL_GAP),
        y: startY + row * (NODE_H + ROW_GAP),
      };
      nodes.push(node);
      nodeMap.set(service.id, node);
    });
  }

  const edges: TopologyEdge[] = [];
  for (const node of nodes) {
    for (const dep of node.service.dependencies) {
      const target = nodeMap.get(dep);
      if (target) {
        edges.push({
          from: node,
          to: target,
          impacted: false,
          onBacktrackPath: false,
        });
      }
    }
  }

  return { nodes, edges, width: totalWidth, height: totalHeight };
}

export function ServiceTopologyGraph({
  services,
  incidents = [],
  highlightedServices = [],
  rootCauseService = null,
  selectedServiceId = null,
  onSelectService,
  compact = false,
  filterServiceId = "",
}: ServiceTopologyGraphProps) {
  const uid = useId().replace(/:/g, "");
  const normalMarkerId = `arrow-normal-${uid}`;
  const impactedMarkerId = `arrow-impacted-${uid}`;
  const [internalSelected, setInternalSelected] = useState<string | null>(null);

  const visibleServices = useMemo(() => {
    if (!filterServiceId) return services;
    return services.filter(
      (s) =>
        s.id === filterServiceId ||
        s.dependencies.includes(filterServiceId) ||
        services.some(
          (parent) => parent.id === filterServiceId && parent.dependencies.includes(s.id),
        ),
    );
  }, [services, filterServiceId]);

  const impactedSet = useMemo(() => {
    const set = new Set<string>(highlightedServices);
    if (rootCauseService) set.add(rootCauseService);
    for (const inc of incidents) {
      if (inc.status === "RESOLVED") continue;
      set.add(inc.service);
      for (const s of inc.blast_radius?.affected_services ?? []) set.add(s);
      if (inc.attributed_cause?.object_name) set.add(inc.attributed_cause.object_name);
    }
    return set;
  }, [incidents, highlightedServices, rootCauseService]);

  const backtrackSet = useMemo(() => {
    const set = new Set<string>(highlightedServices);
    if (rootCauseService) set.add(rootCauseService);
    return set;
  }, [highlightedServices, rootCauseService]);

  const { nodes, edges, width, height } = useMemo(() => {
    const base = layoutServices(visibleServices);
    const enrichedEdges = base.edges.map((edge) => {
      const impacted = impactedSet.has(edge.from.service.id) && impactedSet.has(edge.to.service.id);
      const onBacktrackPath =
        backtrackSet.has(edge.from.service.id) && backtrackSet.has(edge.to.service.id);
      return { ...edge, impacted, onBacktrackPath };
    });
    return { ...base, edges: enrichedEdges };
  }, [visibleServices, impactedSet, backtrackSet]);

  const activeId = selectedServiceId ?? internalSelected ?? visibleServices[0]?.id ?? null;
  const activeService = visibleServices.find((s) => s.id === activeId) ?? null;

  const callersOf = useMemo(() => {
    const map = new Map<string, string[]>();
    for (const s of services) {
      for (const dep of s.dependencies) {
        const list = map.get(dep) ?? [];
        list.push(s.id);
        map.set(dep, list);
      }
    }
    return map;
  }, [services]);

  const activeIncidentsForSelected = useMemo(() => {
    if (!activeService) return [];
    return incidents.filter(
      (i) =>
        i.service === activeService.id ||
        i.blast_radius?.affected_services.includes(activeService.id) ||
        i.attributed_cause?.object_name === activeService.id,
    );
  }, [activeService, incidents]);

  const handleSelect = (id: string) => {
    setInternalSelected(id);
    onSelectService?.(id);
  };

  if (visibleServices.length === 0) {
    return (
      <p className="text-sm text-muted-foreground">
        No services match the current filter.
      </p>
    );
  }

  return (
    <div className="space-y-4" data-testid="service-topology-graph">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
        <div className="flex flex-wrap items-center gap-3">
          <span className="inline-flex items-center gap-1.5">
            <span className="size-2.5 rounded-full bg-primary" />
            Healthy
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="size-2.5 rounded-full bg-destructive" />
            Impacted / Blast Radius
          </span>
          {rootCauseService && (
            <span className="inline-flex items-center gap-1.5">
              <span className="size-2.5 rounded-full bg-amber-500" />
              Backtracked Origin ({rootCauseService})
            </span>
          )}
        </div>
        <span className="inline-flex items-center gap-1">
          <GitBranch className="size-3.5 text-primary" />
          Caller → Callee directed flow
        </span>
      </div>

      <div className="overflow-x-auto rounded-2xl border border-border/70 bg-background/60 p-4 dark:bg-[#071015]/80">
        <svg
          viewBox={`0 0 ${width} ${height}`}
          style={{
            width: `${width}px`,
            maxWidth: "100%",
            height: "auto",
            maxHeight: compact ? "240px" : undefined,
          }}
          className="mx-auto block"
          role="img"
          aria-label="Directed service dependency topology graph"
        >
          <defs>
            <marker
              id={normalMarkerId}
              viewBox="0 0 10 10"
              refX="9"
              refY="5"
              markerWidth="8"
              markerHeight="8"
              markerUnits="userSpaceOnUse"
              orient="auto"
            >
              <path d="M 1 1.5 L 9.5 5 L 1 8.5 z" className="fill-muted-foreground/75" />
            </marker>
            <marker
              id={impactedMarkerId}
              viewBox="0 0 10 10"
              refX="9"
              refY="5"
              markerWidth="9"
              markerHeight="9"
              markerUnits="userSpaceOnUse"
              orient="auto"
            >
              <path d="M 1 1.5 L 9.5 5 L 1 8.5 z" className="fill-destructive" />
            </marker>
          </defs>

          {edges.map((edge) => {
            const isHighlighted = edge.impacted || edge.onBacktrackPath;
            let d: string;
            if (edge.to.col > edge.from.col) {
              const x1 = edge.from.x + NODE_W;
              const y1 = edge.from.y + NODE_H / 2;
              const x2 = edge.to.x - 1;
              const y2 = edge.to.y + NODE_H / 2;
              const dx = Math.max(32, (x2 - x1) * 0.48);
              d = `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`;
            } else if (edge.to.col === edge.from.col) {
              const goingDown = edge.to.y >= edge.from.y;
              const x1 = edge.from.x + NODE_W / 2;
              const y1 = goingDown ? edge.from.y + NODE_H : edge.from.y;
              const x2 = edge.to.x + NODE_W / 2;
              const y2 = goingDown ? edge.to.y - 1 : edge.to.y + NODE_H + 1;
              d = `M ${x1} ${y1} L ${x2} ${y2}`;
            } else {
              const x1 = edge.from.x;
              const y1 = edge.from.y + NODE_H / 2;
              const x2 = edge.to.x + NODE_W + 1;
              const y2 = edge.to.y + NODE_H / 2;
              const dx = Math.max(32, Math.abs(x1 - x2) * 0.48);
              d = `M ${x1} ${y1} C ${x1 - dx} ${y1}, ${x2 + dx} ${y2}, ${x2} ${y2}`;
            }
            return (
              <g key={`${edge.from.service.id}->${edge.to.service.id}`}>
                <path
                  d={d}
                  fill="none"
                  strokeWidth={isHighlighted ? 2.2 : 1.5}
                  strokeDasharray={edge.onBacktrackPath ? "6 4" : undefined}
                  markerEnd={`url(#${isHighlighted ? impactedMarkerId : normalMarkerId})`}
                  className={cn(
                    "transition-all duration-300",
                    isHighlighted ? "stroke-destructive" : "stroke-muted-foreground/50",
                  )}
                />
              </g>
            );
          })}

          {nodes.map((node) => {
            const svc = node.service;
            const isRoot = rootCauseService === svc.id;
            const isImpacted = impactedSet.has(svc.id);
            const isSelected = activeId === svc.id;
            const strokeClass = isRoot
              ? "stroke-amber-500"
              : isImpacted
                ? "stroke-destructive"
                : isSelected
                  ? "stroke-primary"
                  : "stroke-border";

            return (
              <g
                key={svc.id}
                transform={`translate(${node.x}, ${node.y})`}
                role="button"
                tabIndex={0}
                aria-label={`Select service ${svc.name}`}
                onClick={() => handleSelect(svc.id)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    handleSelect(svc.id);
                  }
                }}
                className="cursor-pointer outline-none"
              >
                <rect
                  width={NODE_W}
                  height={NODE_H}
                  rx={14}
                  strokeWidth={isSelected || isRoot ? 2.4 : 1.4}
                  className={cn(
                    "transition-all duration-200",
                    isRoot
                      ? "fill-amber-500/12"
                      : isImpacted
                        ? "fill-destructive/10"
                        : isSelected
                          ? "fill-primary/12"
                          : "fill-card",
                    strokeClass,
                  )}
                />
                <circle
                  cx={14}
                  cy={22}
                  r={4}
                  className={cn(
                    isRoot
                      ? "fill-amber-500"
                      : isImpacted
                        ? "fill-destructive"
                        : "fill-primary",
                  )}
                />
                <text
                  x={25}
                  y={26}
                  className="fill-foreground text-[12px] font-semibold"
                >
                  {svc.name.length > 19 ? `${svc.name.slice(0, 18)}…` : svc.name}
                </text>
                <text
                  x={14}
                  y={44}
                  className="fill-muted-foreground text-[10px] font-mono"
                >
                  {svc.id}
                </text>
                <text
                  x={14}
                  y={61}
                  className="fill-muted-foreground text-[10px]"
                >
                  {isRoot
                    ? "Origin / Root Cause"
                    : isImpacted
                      ? "Impacted"
                      : svc.on_edge_path
                        ? "Edge path · Healthy"
                        : "Off path · Healthy"}
                </text>
              </g>
            );
          })}
        </svg>
      </div>

      {activeService && (
        <Card className="glass-card border-border/70">
          <CardHeader className="pb-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <CardTitle className="flex items-center gap-2 text-base">
                {rootCauseService === activeService.id ? (
                  <AlertTriangle className="size-4 text-amber-500" />
                ) : impactedSet.has(activeService.id) ? (
                  <ShieldAlert className="size-4 text-destructive" />
                ) : (
                  <CheckCircle2 className="size-4 text-primary" />
                )}
                <span>{activeService.id}</span>
                <span className="text-xs font-normal text-muted-foreground">
                  · {activeService.owning_team}
                </span>
              </CardTitle>
              <div className="flex flex-wrap gap-1.5">
                <Badge variant="outline">
                  {activeService.on_edge_path ? "Edge path" : "Off path"}
                </Badge>
                {rootCauseService === activeService.id && (
                  <Badge variant="destructive">Backtracked Origin</Badge>
                )}
                {impactedSet.has(activeService.id) && rootCauseService !== activeService.id && (
                  <Badge variant="destructive">Recorded impact</Badge>
                )}
              </div>
            </div>
          </CardHeader>
          <CardContent className="@container grid gap-3 text-xs @xl:grid-cols-3">
            <div className="rounded-lg border border-border/60 bg-background/60 p-2.5 space-y-1">
              <p className="font-medium text-muted-foreground flex items-center gap-1">
                <GitBranch className="size-3.5 text-primary" />
                Outgoing dependencies
              </p>
              <div className="flex flex-wrap gap-1.5 pt-0.5">
                {activeService.dependencies.length > 0 ? (
                  activeService.dependencies.map((d) => (
                    <button
                      key={d}
                      type="button"
                      onClick={() => handleSelect(d)}
                      className="rounded-md border border-border bg-background px-2 py-0.5 font-mono text-foreground hover:border-primary/60"
                    >
                      → {d}
                    </button>
                  ))
                ) : (
                  <span className="text-muted-foreground">No outgoing dependencies</span>
                )}
              </div>
            </div>

            <div className="rounded-lg border border-border/60 bg-background/60 p-2.5 space-y-1">
              <p className="font-medium text-muted-foreground flex items-center gap-1">
                <Layers className="size-3.5 text-primary" />
                Upstream callers
              </p>
              <div className="flex flex-wrap gap-1.5 pt-0.5">
                {(callersOf.get(activeService.id) ?? []).length > 0 ? (
                  (callersOf.get(activeService.id) ?? []).map((caller) => (
                    <button
                      key={caller}
                      type="button"
                      onClick={() => handleSelect(caller)}
                      className="rounded-md border border-border bg-background px-2 py-0.5 font-mono text-foreground hover:border-primary/60"
                    >
                      ← {caller}
                    </button>
                  ))
                ) : (
                  <span className="text-muted-foreground">Entry / edge node</span>
                )}
              </div>
            </div>

            <div className="rounded-lg border border-border/60 bg-background/60 p-2.5 space-y-1">
              <p className="font-medium text-muted-foreground flex items-center gap-1">
                <Cpu className="size-3.5 text-primary" />
                Control-plane objects
              </p>
              <div className="flex flex-wrap gap-1 pt-0.5">
                {activeService.control_plane_objects.length > 0 ? (
                  activeService.control_plane_objects.map((obj) => (
                    <Badge key={obj} variant="secondary" className="font-mono text-[10px]">
                      {obj}
                    </Badge>
                  ))
                ) : (
                  <span className="text-muted-foreground">None recorded</span>
                )}
              </div>
            </div>

            {!compact && activeIncidentsForSelected.length > 0 && (
              <div className="md:col-span-3 flex flex-wrap items-center gap-2 rounded-lg border border-destructive/40 bg-destructive/5 px-3 py-2">
                <span className="font-medium text-destructive">Linked incidents:</span>
                {activeIncidentsForSelected.map((inc) => (
                  <Link
                    key={inc.id}
                    to={`/incidents/${encodeURIComponent(inc.id)}`}
                    className="rounded-md border border-destructive/40 bg-background px-2 py-0.5 font-mono text-primary underline hover:bg-accent"
                  >
                    {inc.id} ({inc.severity})
                  </Link>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
