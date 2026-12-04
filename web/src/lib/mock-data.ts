import type {
  AuthSwitchRoleResponseDto,
  HistoryEventDto,
  IncidentDetailDto,
  IncidentSummaryDto,
  ObservationsDto,
  Role,
  ServiceDto,
  SloDto,
} from "./contracts";

export const ROLE_ACTORS: Record<Role, { actorId: string; permissions: string[] }> = {
  sre: {
    actorId: "sre-demo",
    permissions: [
      "read:operational",
      "replay:scenarios",
      "incident:confirm_attribution",
      "incident:decline_attribution",
      "incident:change_severity",
      "incident:propose_plan",
      "action:execute_l3_safe",
      "agent:lower_autonomy",
      "agent:kill_switch",
      "agent:takeover",
      "incident:verify",
      "incident:close",
    ],
  },
  platform_engineer: {
    actorId: "platform-demo",
    permissions: [
      "read:operational",
      "slo:write",
      "plan:approve",
      "plan:edit",
      "plan:reject",
      "action:execute_approved",
      "agent:set_autonomy",
      "agent:kill_switch",
      "incident:verify",
      "incident:close",
    ],
  },
  service_owner: {
    actorId: "service-owner-demo",
    permissions: [
      "read:operational",
      "incident:confirm_attribution",
      "incident:correct_attribution",
      "incident:decline_attribution",
      "incident:supply_review",
      "plan:edit_owned",
      "plan:reject_owned",
    ],
  },
  engineering_manager: {
    actorId: "manager-demo",
    permissions: [
      "read:operational",
      "read:calibration",
      "review:generate_pir",
      "plan:approve_budget_escalation",
    ],
  },
  viewer: {
    actorId: "viewer-demo",
    permissions: ["read:operational"],
  },
  security_reviewer: {
    actorId: "security-demo",
    permissions: [
      "read:operational",
      "read:security_events",
      "read:redacted_audit",
      "ledger:verify",
      "notifications:test",
    ],
  },
};

export function mockSwitchRole(role: Role): AuthSwitchRoleResponseDto {
  const meta = ROLE_ACTORS[role];
  return {
    actor_id: meta.actorId,
    role,
    token: `mock-jwt-${role}-${meta.actorId}`,
    permissions: meta.permissions,
  };
}

export const MOCK_SERVICES: ServiceDto[] = [
  {
    id: "gateway-edge",
    name: "Gateway Edge",
    owning_team: "TEAM-EDGE",
    on_edge_path: true,
    dependencies: ["payments-api"],
    control_plane_objects: ["VirtualService/gateway-edge"],
  },
  {
    id: "payments-api",
    name: "Payments API",
    owning_team: "TEAM-PAYMENTS",
    on_edge_path: true,
    dependencies: ["ledger-service", "kyc-service", "fx-rates-service"],
    control_plane_objects: ["Deployment/payments-api", "Rollout/payments-api"],
  },
  {
    id: "ledger-service",
    name: "Ledger Service",
    owning_team: "TEAM-LEDGER",
    on_edge_path: true,
    dependencies: [],
    control_plane_objects: ["DestinationRule/ledger-service"],
  },
  {
    id: "fx-rates-service",
    name: "FX Rates Service",
    owning_team: "TEAM-FX",
    on_edge_path: true,
    dependencies: [],
    control_plane_objects: ["DestinationRule/fx-rates-service"],
  },
  {
    id: "fx-rates-cache",
    name: "FX Rates Cache",
    owning_team: "TEAM-FX",
    on_edge_path: false,
    dependencies: [],
    control_plane_objects: ["DestinationRule/fx-rates-cache"],
  },
];

export const MOCK_SLOS: SloDto[] = [
  {
    id: "slo-payments-api",
    service: "payments-api",
    objective: "0.999",
    window_days: 30,
    exclusions: [
      {
        id: "exclude_canary_rollout",
        description: "Canary rollout",
        field: "is_canary",
        operator: "eq",
        value: true,
        enabled: true,
      },
      {
        id: "exclude_local_rate_limiter",
        description: "Local rate limiter",
        field: "mesh_rejected",
        operator: "eq",
        value: true,
        enabled: true,
      },
      {
        id: "exclude_retried_attempts",
        description: "Internal retry attempts",
        field: "is_retry_attempt",
        operator: "eq",
        value: true,
        enabled: true,
      },
    ],
    page_burn_rate: "14.4",
    page_windows: [60, 5],
    latency_target_ms: 500,
    low_traffic_min_requests: 100,
    strategy: "occurrences",
    current_evaluation: {
      numerator_success: 25740,
      denominator_eligible: 30000,
      raw_total: 38420,
      sli_value: "0.858",
      raw_error_rate: "0.194",
      eligible_error_rate: "0.142",
      error_budget_remaining: "0.9836",
      error_budget_consumed: "0.0164",
      excluded_counts: {
        exclude_canary_rollout: 1420,
        exclude_local_rate_limiter: 2150,
        exclude_retried_attempts: 4850,
      },
      counterfactual_sli: {
        exclude_canary_rollout: "0.849",
        exclude_local_rate_limiter: "0.831",
        exclude_retried_attempts: "0.784",
      },
      canary_error_rate: "0.024",
      shed_rate: "0.056",
      tier_evaluations: [
        {
          tier: 1,
          name: "critical_page",
          long_burn_rate: "11.8",
          short_burn_rate: "142.0",
          threshold: "14.4",
          firing: false,
        },
        {
          tier: 2,
          name: "high_burn_ticket",
          long_burn_rate: "7.4",
          short_burn_rate: "36.2",
          threshold: "6.0",
          firing: true,
        },
      ],
      coverage: "1.0",
      low_traffic_triggered: false,
    },
  },
];

export const MOCK_INCIDENTS: IncidentSummaryDto[] = [
  {
    id: "INC-001",
    run_id: "RUN-DEMO-001",
    version: 3,
    autonomy_level: "L1",
    kill_switch_active: false,
    service: "payments-api",
    summary: "Synthetic demo: 503 UO overflow on ledger-service",
    severity: "SEV-1",
    severity_reason: "Edge SLO burn threshold crossed",
    status: "ATTRIBUTED",
    decision_state: "UNCONFIRMED",
    attributed_cause: {
      object_kind: "DestinationRule",
      object_name: "ledger-service",
      field: "trafficPolicy.connectionPool.http.http1MaxPendingRequests",
      previous_value: "1024",
      current_value: "10",
      change_event: "a41f9c2",
      actor: "sre-demo",
      ruled_out: ["ledger-service pod failure: all 8 replicas Ready"],
      evidence_ids: ["MET-A1", "LOG-A1", "SPN-A1"],
      missing_evidence: [],
      needs_review: false,
    },
    blast_radius: {
      affected_services: ["gateway-edge", "payments-api", "ledger-service"],
      affected_routes: ["POST /v1/payments/authorize", "POST /v1/ledger/commit"],
      affected_journeys: ["merchant-checkout", "instant-payout"],
      user_visible_errors: 4260,
      internal_failed_attempts: 11928,
      attempts_per_failed_request: "2.80",
      load_amplification: "2.80",
      severity: "SEV-1",
      severity_reason: "Edge SLO burn threshold crossed",
    },
    error_budget_consumed: "0.0164",
    error_budget_remaining: "0.9836",
    created_at: "2026-12-02T20:00:00Z",
    updated_at: "2026-12-02T20:05:00Z",
  },
];

export const MOCK_EVIDENCE: Array<Record<string, unknown>> = [
  {
    kind: "log",
    id: "LOG-A1",
    data: {
      id: "LOG-A1",
      service: "payments-api",
      level: "ERROR",
      timestamp: "2026-12-02T20:01:12Z",
      message:
        "upstream_reset_before_response_started: 503 UO pending_overflow calling ledger-service (circuit_breaker http1MaxPendingRequests exceeded)",
    },
  },
  {
    kind: "log",
    id: "LOG-A2",
    data: {
      id: "LOG-A2",
      service: "gateway-edge",
      level: "WARN",
      timestamp: "2026-12-02T20:01:15Z",
      message:
        "upstream failure 503 from payments-api on POST /v1/payments/authorize after 2 retry attempts",
    },
  },
  {
    kind: "span",
    id: "SPN-A1",
    data: {
      id: "SPN-A1",
      service: "ledger-service",
      status_code: 503,
      duration_ns: 482_000_000,
      started_at: "2026-12-02T20:01:11.600Z",
      attributes: {
        operation: "POST /v1/ledger/commit",
        otel_status: "ERROR",
        upstream_cluster: "outbound|8080||ledger-service.prod.svc.cluster.local",
        response_flags: "UO",
      },
    },
  },
  {
    kind: "span",
    id: "SPN-A2",
    data: {
      id: "SPN-A2",
      service: "payments-api",
      status_code: 503,
      duration_ns: 540_000_000,
      started_at: "2026-12-02T20:01:11.540Z",
      attributes: {
        operation: "POST /v1/payments/authorize",
        otel_status: "ERROR",
        retries: 2,
      },
    },
  },
  {
    kind: "metric",
    id: "MET-A1",
    data: {
      id: "MET-A1",
      name: "envoy_cluster_upstream_rq_pending_overflow",
      value: 4260,
      window_start: "2026-12-02T20:00:00Z",
      window_end: "2026-12-02T20:05:00Z",
      labels: {
        service: "ledger-service",
        caller: "payments-api",
      },
    },
  },
  {
    kind: "revision",
    id: "REV-A1",
    data: {
      id: "REV-A1",
      external_id: "a41f9c2",
      source_type: "gitops",
      object_kind: "DestinationRule",
      object_name: "ledger-service",
      field: "trafficPolicy.connectionPool.http.http1MaxPendingRequests",
      previous_value: "1024",
      current_value: "10",
      effective_time: "2026-12-02T19:58:40Z",
    },
  },
];

export const MOCK_REVISIONS: Array<Record<string, unknown>> = [
  {
    id: "REV-A1",
    external_id: "a41f9c2",
    source_type: "gitops",
    object_kind: "DestinationRule",
    object_name: "ledger-service",
    field: "trafficPolicy.connectionPool.http.http1MaxPendingRequests",
    previous_value: "1024",
    current_value: "10",
    effective_time: "2026-12-02T19:58:40Z",
  },
];

export const MOCK_OBSERVATIONS: ObservationsDto = {
  requests: [],
  metrics: [],
  logs: [],
  spans: [],
  query_records: [],
  gaps: [],
};

export const MOCK_HISTORY: HistoryEventDto[] = [
  {
    id: "EVT-001",
    entity_id: "INC-001",
    event_type: "incident_detected",
    stage: "observe",
    actor: "system",
    role: "sre",
    timestamp: "2026-12-02T20:01:00Z",
    note: "Detected 503 UO spike on payments-api (synthetic demo data)",
    before_value: null,
    after_value: { status: "DETECTED", severity: "SEV-1" },
    evidence_ids: ["MET-A1"],
  },
  {
    id: "EVT-002",
    entity_id: "INC-001",
    event_type: "cause_attributed",
    stage: "attribute",
    actor: "gemini-bounded-agent",
    role: "sre",
    timestamp: "2026-12-02T20:03:18Z",
    note: "Correlated 503 UO pending overflow logs and failed ledger-service spans to GitOps revision a41f9c2",
    before_value: { status: "ATTRIBUTING", attributed_cause: null },
    after_value: {
      status: "ATTRIBUTED",
      object: "DestinationRule/ledger-service",
      change_event: "a41f9c2",
    },
    evidence_ids: ["LOG-A1", "SPN-A1", "MET-A1"],
  },
];

export function mockIncidentDetail(id: string): IncidentDetailDto | null {
  const found = MOCK_INCIDENTS.find((i) => i.id === id);
  if (!found) {
    return null;
  }
  return {
    incident: found,
    indicator: MOCK_SLOS[0].current_evaluation,
    attribution: found.attributed_cause,
    evidence_links: MOCK_EVIDENCE.map((e) => ({
      incident_id: found.id,
      observation_kind: e.kind,
      observation_id: e.id,
    })),
    query_records: [
      {
        backend: "loki",
        query_text: '{service=~"payments-api|gateway-edge"} |= "503" |= "UO"',
        interval_start: "2026-12-02T20:00:00Z",
        interval_end: "2026-12-02T20:05:00Z",
        clickable_url: "",
        result_ids: ["LOG-A1", "LOG-A2"],
        error: null,
        duration_ms: 42,
      },
      {
        backend: "tempo",
        query_text: 'service.name="ledger-service" && status=error && http.status_code=503',
        interval_start: "2026-12-02T20:00:00Z",
        interval_end: "2026-12-02T20:05:00Z",
        clickable_url: "",
        result_ids: ["SPN-A1", "SPN-A2"],
        error: null,
        duration_ms: 68,
      },
      {
        backend: "prometheus",
        query_text: 'sum by (service) (increase(envoy_cluster_upstream_rq_pending_overflow[5m]))',
        interval_start: "2026-12-02T20:00:00Z",
        interval_end: "2026-12-02T20:05:00Z",
        clickable_url: "",
        result_ids: ["MET-A1"],
        error: null,
        duration_ms: 29,
      },
    ],
    blast_radius: found.blast_radius,
    plans: [],
    actions: [],
    approvals: [],
    verifications: [
      {
        id: "VER-DEMO-001",
        action_id: "ACT-DEMO-001",
        verification_status: "PENDING_EXECUTION",
        verified_by: "fixture-verifier",
        created_at: "2026-12-02T20:06:00Z",
        cause_removed: null,
        symptom_resolved: null,
        before_sli: "0.858",
        after_sli: null,
        hold_seconds: 300,
        coverage_pct: 100,
        evaluation_window_start: "2026-12-02T20:00:00Z",
        evaluation_window_end: "2026-12-02T20:05:00Z",
        metastable_storm: false,
        evidence_ids: ["MET-A1", "LOG-A1", "SPN-A1"],
      },
    ],
    trajectory: [
      {
        step_number: 1,
        decision: "tool",
        tool_name: "query_logs",
        tool_args: { service: "payments-api", categories: ["pending_overflow", "upstream_failure"], evidence_ids: ["LOG-A1", "LOG-A2"] },
        reasoning_summary: "Queried Loki error logs on payments-api and gateway-edge; found 503 UO pending_overflow pointing to downstream ledger-service.",
        guardrails_checked: ["strict JSON", "known IDs", "bounded"],
        latency_ms: 410,
        token_count: 620,
        model_version: "gemini-2.5-flash",
      },
      {
        step_number: 2,
        decision: "tool",
        tool_name: "get_trace",
        tool_args: { service: "ledger-service", evidence_ids: ["SPN-A1", "SPN-A2"] },
        reasoning_summary: "Inspected failing distributed trace spans; confirmed POST /v1/ledger/commit rejected with HTTP 503 UO in 482ms while payments-api retried 2×.",
        guardrails_checked: ["strict JSON", "known IDs", "bounded"],
        latency_ms: 520,
        token_count: 740,
        model_version: "gemini-2.5-flash",
      },
      {
        step_number: 3,
        decision: "hypothesis",
        tool_name: "",
        tool_args: { candidate_id: "REV-A1", evidence_ids: ["MET-A1", "LOG-A1", "SPN-A1"] },
        reasoning_summary:
          "Unconfirmed Gemini hypothesis: DestinationRule/ledger-service http1MaxPendingRequests tightened in GitOps change a41f9c2 immediately before 503 UO overflow and retry amplification.",
        guardrails_checked: ["strict JSON", "known IDs", "human review"],
        latency_ms: 685,
        token_count: 890,
        model_version: "gemini-2.5-flash",
      },
    ],
    history: MOCK_HISTORY,
  };
}
