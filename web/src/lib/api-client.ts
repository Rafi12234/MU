import type {
  ApiErrorBody,
  CorrectionInputDto,
  AuthSwitchRoleResponseDto,
  CloseIncidentRequestDto,
  CloseIncidentResponseDto,
  CreatePlanRequestDto,
  CreatePlanResponseDto,
  ExecuteActionRequestDto,
  ExecuteActionResponseDto,
  HistoryEventDto,
  IncidentDetailDto,
  IncidentsQueryParams,
  IncidentSummaryDto,
  OfflineStatus,
  ObservationsDto,
  ObservationsQueryParams,
  PatchIncidentRequestDto,
  RevisionsQueryParams,
  Role,
  ServiceDto,
  SloDto,
  SloEditDto,
  SubmitApprovalRequestDto,
  SubmitApprovalResponseDto,
  SubmitAttributionRequestDto,
  SubmitAttributionResponseDto,
  SubmitVerificationRequestDto,
  SubmitVerificationResponseDto,
} from "./contracts";
import {
  MOCK_EVIDENCE,
  MOCK_HISTORY,
  MOCK_INCIDENTS,
  MOCK_OBSERVATIONS,
  MOCK_REVISIONS,
  MOCK_SERVICES,
  MOCK_SLOS,
  mockIncidentDetail,
  mockSwitchRole,
} from "./mock-data";

export class ApiError extends Error {
  public readonly status: number;
  public readonly body: ApiErrorBody;

  constructor(status: number, body: ApiErrorBody) {
    super(body.message);
    this.status = status;
    this.body = body;
  }
}

const metaEnv = (import.meta as unknown as { env?: Record<string, string | undefined> }).env ?? {};
export const USE_MOCKS = (metaEnv.VITE_USE_MOCKS ?? (metaEnv.MODE === "test" ? "true" : "false")) === "true";
const BASE_URL = (metaEnv.VITE_API_BASE_URL ?? "http://localhost:8000").replace(/\/$/, "");

let activeToken: string | null = null;

export function setAuthToken(token: string | null): void {
  activeToken = token;
}

export function getAuthToken(): string | null {
  return activeToken;
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(init?.headers as Record<string, string> | undefined),
  };
  if (activeToken) {
    headers.Authorization = `Bearer ${activeToken}`;
  }
  const res = await fetch(`${BASE_URL}${path}`, { ...init, headers });
  if (!res.ok) {
    let parsed: ApiErrorBody = {
      error: res.status === 503 ? "DEPENDENCY_UNAVAILABLE" : "INVALID_INPUT",
      message: `HTTP ${res.status}`,
      detail: res.statusText || "Request failed",
    };
    try {
      const json = (await res.json()) as Partial<ApiErrorBody>;
      if (json.error && json.message && json.detail) {
        parsed = json as ApiErrorBody;
      }
    } catch {
      // Keep fallback ApiErrorBody
    }
    throw new ApiError(res.status, parsed);
  }
  return (await res.json()) as T;
}

function buildQueryString(params?: object): string {
  if (!params) return "";
  const search = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") {
      search.set(k, String(v));
    }
  }
  const qs = search.toString();
  return qs ? `?${qs}` : "";
}

export const apiClient = {
  async switchRole(role: Role): Promise<AuthSwitchRoleResponseDto> {
    if (USE_MOCKS) {
      const res = mockSwitchRole(role);
      setAuthToken(res.token);
      return res;
    }
    const res = await requestJson<AuthSwitchRoleResponseDto>("/auth/switch-role", {
      method: "POST",
      body: JSON.stringify({ role }),
    });
    setAuthToken(res.token);
    return res;
  },

  async getServices(): Promise<ServiceDto[]> {
    if (USE_MOCKS) return MOCK_SERVICES;
    return requestJson<ServiceDto[]>("/services");
  },

  async getSlo(): Promise<SloDto[]> {
    if (USE_MOCKS) return MOCK_SLOS;
    return requestJson<SloDto[]>("/slo");
  },

  async updateSlo(service: string, payload: SloEditDto): Promise<SloDto> {
    if (USE_MOCKS) throw new Error("Configuration changes require a connected API");
    return requestJson<SloDto>(`/slo/${encodeURIComponent(service)}`, {
      method: "PUT", body: JSON.stringify(payload),
    });
  },

  async getObservations(params?: ObservationsQueryParams): Promise<ObservationsDto> {
    if (USE_MOCKS) return MOCK_OBSERVATIONS;
    return requestJson<ObservationsDto>(`/observations${buildQueryString(params)}`);
  },

  async getIncidents(params?: IncidentsQueryParams): Promise<IncidentSummaryDto[]> {
    if (USE_MOCKS) return MOCK_INCIDENTS.filter(i =>
      (!params?.severity || i.severity === params.severity) &&
      (!params?.status || i.status === params.status) &&
      (!params?.service || i.service === params.service));
    return requestJson<IncidentSummaryDto[]>(`/incidents${buildQueryString(params)}`);
  },

  async getIncident(id: string): Promise<IncidentDetailDto> {
    if (USE_MOCKS) {
      const detail = mockIncidentDetail(id);
      if (!detail) {
        throw new ApiError(404, {
          error: "NOT_FOUND",
          message: `Incident ${id} not found`,
          detail: "Verify incident ID",
        });
      }
      return detail;
    }
    return requestJson<IncidentDetailDto>(`/incidents/${encodeURIComponent(id)}`);
  },

  async analyzeIncident(id: string, actor: string, telemetry: "fixture" | "live"): Promise<Record<string, unknown>> {
    if (USE_MOCKS) throw new Error("Analysis requires connected API");
    return requestJson(`/incidents/${encodeURIComponent(id)}/analyze`, {
      method: "POST", body: JSON.stringify({ actor, telemetry }),
    });
  },
  async correctIncident(id: string, payload: CorrectionInputDto): Promise<Record<string, unknown>> {
    if (USE_MOCKS) throw new Error("Corrections require connected API");
    return requestJson(`/incidents/${encodeURIComponent(id)}/corrections`, {
      method: "POST", body: JSON.stringify(payload),
    });
  },
  async getEvidence(id: string): Promise<Array<Record<string, unknown>>> {
    if (USE_MOCKS) return id === "INC-001" ? MOCK_EVIDENCE : [];
    return requestJson(`/incidents/${encodeURIComponent(id)}/evidence`);
  },

  async submitAttribution(
    incidentId: string,
    payload: SubmitAttributionRequestDto,
  ): Promise<SubmitAttributionResponseDto> {
    if (USE_MOCKS) {
      return {
        incident_id: incidentId,
        status: payload.action === "decline" ? "NEEDS_REVIEW" : "ATTRIBUTED",
        decision_state: payload.action === "decline" ? "DECLINED" : "CONFIRMED",
        attribution: null,
        event_id: "EVT-MOCK-ATTR",
      };
    }
    return requestJson<SubmitAttributionResponseDto>(
      `/incidents/${encodeURIComponent(incidentId)}/attribution`,
      { method: "POST", body: JSON.stringify(payload) },
    );
  },

  async patchIncident(
    incidentId: string,
    payload: PatchIncidentRequestDto,
  ): Promise<IncidentSummaryDto> {
    if (USE_MOCKS) {
      const found = MOCK_INCIDENTS.find((i) => i.id === incidentId);
      if (!found) throw new ApiError(404, { error: "NOT_FOUND", message: "Unknown incident", detail: incidentId });
      return {
        ...found,
        severity: payload.severity ?? found.severity,
        severity_reason: payload.severity_reason ?? found.severity_reason,
        status: payload.status ?? found.status,
      };
    }
    return requestJson<IncidentSummaryDto>(`/incidents/${encodeURIComponent(incidentId)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
  },

  async getScenarios(): Promise<{scenarios:string[];quarantined:string[]}> {
    if(USE_MOCKS) throw new Error("Scenarios require connected API");
    return requestJson("/scenarios");
  },
  async replayScenario(payload:{actor:string;scenario:string;run_id:string;telemetry:"fixture"|"live"}): Promise<{run_id:string;created:boolean;incident_ids:string[];mode:string;telemetry_replay:unknown;unknown_ids:string[];evaluation_gap?:string|null;metric_evidence?:Record<string,unknown>|null;observation_counts?:Record<string,number>}> {
    if(USE_MOCKS) throw new Error("Replay requires connected API");
    return requestJson("/replay",{method:"POST",body:JSON.stringify(payload)});
  },
  async testNotification():Promise<Record<string,unknown>> {
    if(USE_MOCKS) throw new Error("Notification test requires connected API");
    return requestJson("/notifications/test", {method:"POST"});
  },
  async getNotifications():Promise<Array<Record<string,unknown>>> {
    if(USE_MOCKS) throw new Error("Notifications require connected API");
    return requestJson("/notifications");
  },
  async getRuns(): Promise<Array<Record<string, unknown>>> {
    if (USE_MOCKS) return [];
    return requestJson("/runs");
  },

  async setAgentControl(payload: {actor:string; version:number; default_autonomy_level:string; kill_switch_active:boolean; reason:string}): Promise<Record<string, unknown>> {
    if (USE_MOCKS) throw new Error("Agent control requires connected API");
    return requestJson("/agent/control", {method:"PUT",body:JSON.stringify(payload)});
  },
  async getPlatformHealth(): Promise<Record<string, unknown>> {
    if (USE_MOCKS) throw new Error("Health requires connected API");
    return requestJson("/platform/health");
  },
  async getCalibration(): Promise<Record<string, unknown>> {
    if (USE_MOCKS) throw new Error("Calibration requires connected API");
    return requestJson("/learning/calibration");
  },
  async simulatePlan(id: string, payload: {actor:string; plan_id:string; action_id:string; args_digest:string}): Promise<Record<string, unknown>> {
    if (USE_MOCKS) throw new Error("Simulation requires connected API");
    return requestJson("/incidents/"+encodeURIComponent(id)+"/simulate-plan", {method:"POST",body:JSON.stringify(payload)});
  },
  async getExtensionEvidence(id: string): Promise<{
    twin_enabled: boolean; synthesis_enabled: boolean; checkpoints_enabled: boolean;
    advisory_only: boolean; truncated: boolean; withheld_reports: number;
    twin_reports: Array<Record<string, unknown>>;
    checkpoint_steps: Array<Record<string, unknown>>;
    progressive_candidates: Array<{revision_id:string;route:string;target:string}>;
    offline_status: OfflineStatus;
  }> {
    if (USE_MOCKS) throw new Error("Extension evidence requires connected API");
    return requestJson("/incidents/"+encodeURIComponent(id)+"/extension-evidence");
  },
  async getAuditReport(id:string): Promise<Record<string, unknown>> {
    if (USE_MOCKS) throw new Error("Audit export requires connected API");
    return requestJson("/incidents/"+encodeURIComponent(id)+"/audit-report");
  },
  async getAgentControl(): Promise<Record<string, unknown>> {
    if (USE_MOCKS) {
      return {
        singleton_id: 1,
        version: 1,
        default_autonomy_level: "L1",
        kill_switch_active: false,
        changed_by: "sre-demo",
        reason: "Demo baseline — advisory reasoning only",
        updated_at: "2026-12-02T20:00:00Z",
      };
    }
    return requestJson("/agent/control");
  },

  async getHealthLive(): Promise<{ status: string; instance_id: string }> {
    if (USE_MOCKS) return { status: "alive", instance_id: "demo-local" };
    return requestJson("/health/live");
  },

  async getHealthReady(): Promise<{
    status: string;
    instance_id: string;
    postgres: boolean;
    worker: boolean;
    worker_required: boolean;
  }> {
    if (USE_MOCKS) {
      return {
        status: "ready",
        instance_id: "demo-local",
        postgres: true,
        worker: true,
        worker_required: false,
      };
    }
    return requestJson("/health/ready");
  },

  async createPlan(
    incidentId: string,
    payload: CreatePlanRequestDto,
  ): Promise<CreatePlanResponseDto> {
    if (USE_MOCKS) throw new Error("Plans require a connected API");
    return requestJson<CreatePlanResponseDto>(
      `/incidents/${encodeURIComponent(incidentId)}/plans`,
      { method: "POST", body: JSON.stringify(payload) },
    );
  },

  async submitApproval(
    incidentId: string,
    payload: SubmitApprovalRequestDto,
  ): Promise<SubmitApprovalResponseDto> {
    if (USE_MOCKS) throw new Error("Approval requires a connected API");
    return requestJson<SubmitApprovalResponseDto>(
      `/incidents/${encodeURIComponent(incidentId)}/approvals`,
      { method: "POST", body: JSON.stringify(payload) },
    );
  },

  async submitVerification(
    incidentId: string,
    payload: SubmitVerificationRequestDto,
  ): Promise<SubmitVerificationResponseDto> {
    if (USE_MOCKS) throw new Error("Verification requires a connected API");
    return requestJson<SubmitVerificationResponseDto>(
      `/incidents/${encodeURIComponent(incidentId)}/verification`,
      { method: "POST", body: JSON.stringify(payload) },
    );
  },

  async closeIncident(
    incidentId: string,
    payload: CloseIncidentRequestDto,
  ): Promise<CloseIncidentResponseDto> {
    if (USE_MOCKS) throw new Error("Closure requires a connected API");
    return requestJson<CloseIncidentResponseDto>(
      `/incidents/${encodeURIComponent(incidentId)}/closure`,
      { method: "POST", body: JSON.stringify(payload) },
    );
  },

  async getRevisions(
    params?: RevisionsQueryParams,
  ): Promise<{ revisions: Array<Record<string, unknown>>; sources_searched: string[] }> {
    if (USE_MOCKS) {
      return {
        revisions: params?.source ? MOCK_REVISIONS.filter(r=>r.source_type===params.source) : MOCK_REVISIONS,
        sources_searched: ["git", "gitops", "k8s_audit", "feature_flag"],
      };
    }
    return requestJson<{ revisions: Array<Record<string, unknown>>; sources_searched: string[] }>(
      `/revisions${buildQueryString(params)}`,
    );
  },

  async getHistory(entityId: string): Promise<HistoryEventDto[]> {
    if (USE_MOCKS) return MOCK_HISTORY;
    return requestJson<HistoryEventDto[]>(`/history/${encodeURIComponent(entityId)}`);
  },

  async executeAction(
    incidentId: string,
    payload: ExecuteActionRequestDto,
  ): Promise<ExecuteActionResponseDto> {
    if (USE_MOCKS) throw new Error("Execution requires a connected API");
    return requestJson<ExecuteActionResponseDto>(
      `/incidents/${encodeURIComponent(incidentId)}/actions`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
    );
  },
};
