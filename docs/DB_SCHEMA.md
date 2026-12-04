# Database Schema (`docs/DB_SCHEMA.md`)

**Status:** `DRAFT` — awaiting human review (`H01` / `Q-008`). Persistence chunks (`B02`, `B06`, `B09`, `B10`, `B14`) MUST NOT start until marked `Status: APPROVED <time>`.

**Revision:** 3 — preserves revision 2 and adds workflow integration constraints for H01 review. Not an approval or evidence of implemented migrations.

> **Purpose:** Single source of truth for the PostgreSQL `16` relational schema shared by API replicas (`api-1`, `api-2`) and the standalone worker.
> **Who may edit:** Lead planner (or owning agent in the same commit as an approved schema change).
> **When to read:** Before writing Alembic migrations, SQLAlchemy models, or `AuditStore`/repository code.

**Conventions:**
- All timestamps use `TIMESTAMPTZ` stored normalized to UTC (displayed as BST `UTC+06:00` in UI).
- Error budgets, numerators, denominators, and ratios use exact `BIGINT` or `NUMERIC(18, 6)` (never IEEE floats).
- Sensitive/restricted fields (`E05-B`) are stored ONLY as AES-256-GCM `(ciphertext BYTEA, nonce BYTEA, key_id TEXT)` — never alongside plaintext.
- Identifiers exposed by the existing API remain unchanged in format; internal references always use globally unique persisted IDs. Fixture-local IDs are retained separately.
- All constraints and indexes below are migration requirements, not assertions that migrations already exist. Use explicit `NOT NULL` alongside `CHECK` where null is invalid. Default FK deletion behavior is `RESTRICT`/`NO ACTION`; never cascade-delete audit history.
- Every table belongs to its owning backend chunk; `B02` owns initial Alembic migrations for all P0 tables, and `B15–B18` add/enable P1/P2 migrations.

---

## 1. Entity Relationship Diagram

```mermaid
erDiagram
  services ||--o{ service_dependencies : "caller"
  services ||--o{ service_dependencies : "callee"
  services ||--o{ slo_configs : "configures"
  slo_configs ||--o{ slo_config_history : "versions"
  fixture_runs o|--o{ incidents : "replays"
  fixture_runs ||--o{ request_observations : "contains"
  fixture_runs ||--o{ metric_series : "contains"
  fixture_runs ||--o{ log_lines : "contains"
  fixture_runs ||--o{ trace_spans : "contains"
  fixture_runs ||--o{ config_revisions : "contains"
  incidents ||--o{ incident_observations : "links"
  incidents ||--o{ query_records : "executes"
  incidents ||--o{ attributions : "claims"
  incidents ||--o{ remediation_plans : "proposes"
  remediation_plans ||--o{ remediation_actions : "contains"
  remediation_plans ||--o{ approvals : "receives"
  remediation_actions o|--o{ approvals : "exact_args"
  incidents ||--o{ verifications : "checks"
  incidents ||--o{ domain_events : "stream"
  incidents ||--o{ agent_trajectories : "traces"
  incidents ||--o{ operator_corrections : "teaches"
  domain_events ||--o{ outbox_jobs : "dispatches"
  domain_events ||--o{ notifications : "notifies"
  incidents ||--o{ twin_runs : "simulates_E01"
  remediation_actions ||--o{ checkpoints : "guards_E02"
  checkpoints ||--o{ progress_steps : "expands_E02"
  model_versions o|--o{ rl_transitions : "updates_E03"
  fl_training_runs ||--o{ fl_rounds : "contains"
  fl_rounds ||--o{ fl_client_metrics : "evaluates_E04"
  fl_clients ||--o{ fl_client_metrics : "reports"
  fl_rounds ||--o{ fl_client_updates : "validates"
  fl_clients ||--o{ fl_client_updates : "submits"
  model_versions ||--o{ model_evaluations : "evaluates"
  model_versions o|--o{ fl_rounds : "produces"
  audit_batches ||--o{ audit_batch_events : "contains"
  domain_events ||--o| audit_batch_events : "anchored_in"
  domain_events ||--o| approval_receipts : "decision_receipt"
  approvals o|--o| approval_receipts : "optional_approval"
  model_versions ||--o| model_registry_entries : "registers_E05"
  approval_receipts ||--o| model_registry_entries : "promotion_proof"
```

---

## 2. Core Reference, Auth & Telemetry Tables (P0)

### `services`
| Column | Type | Nullable / Default | Constraints / Notes |
| --- | --- | --- | --- |
| `id` | `TEXT` | PK | Exact service ID (`payments-api`, `ledger-service`, `fx-rates-service`, `fx-rates-cache`, etc.) |
| `name` | `TEXT` | `NOT NULL` | Display name |
| `owning_team` | `TEXT` | `NOT NULL` | `TEAM-PAYMENTS`, `TEAM-LEDGER`, `TEAM-PLATFORM`, `TEAM-RISK`, `TEAM-SETTLEMENT` |
| `on_edge_path` | `BOOLEAN` | `NOT NULL DEFAULT false` | True for `gateway-edge`, `payments-api`, `ledger-service`, `kyc-service`, `fx-rates-service` |
| `control_plane_objects` | `JSONB` | `NOT NULL DEFAULT '[]'` | e.g., `["DestinationRule/ledger-service"]` |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | UTC |

### `service_dependencies`
| Column | Type | Nullable / Default | Constraints / Notes |
| --- | --- | --- | --- |
| `id` | `BIGSERIAL` | PK | — |
| `run_scope` | `TEXT` | `NOT NULL DEFAULT 'default'` | Allows Scenario O 22-service topology without mutating baseline |
| `caller_service_id` | `TEXT` | `NOT NULL REFERENCES services(id)` | — |
| `callee_service_id` | `TEXT` | `NOT NULL REFERENCES services(id)` | — |
| `route_pattern` | `TEXT` | `NULL` | e.g., `/v1/payments/charge` |
| `is_edge_critical` | `BOOLEAN` | `NOT NULL DEFAULT true` | — |
| **Unique index:** `(run_scope, caller_service_id, callee_service_id, COALESCE(route_pattern, ''))` | | | PostgreSQL expression index, not a table-level UNIQUE constraint |

### `demo_actors`
| Column | Type | Nullable / Default | Constraints / Notes |
| --- | --- | --- | --- |
| `actor_id` | `TEXT` | PK | `sre-demo`, `platform-demo`, `service-owner-demo`, `manager-demo`, `viewer-demo`, `security-demo` |
| `role` | `TEXT` | `NOT NULL` | `CHECK (role IN ('sre','platform_engineer','service_owner','engineering_manager','viewer','security_reviewer'))` |
| `display_name` | `TEXT` | `NOT NULL` | Synthetic role label |
| `owned_teams` | `JSONB` | `NOT NULL DEFAULT '[]'` | Scopes `service_owner` edits |

### `slo_configs`
| Column | Type | Nullable / Default | Constraints / Notes |
| --- | --- | --- | --- |
| `id` | `TEXT` | PK | `SLO-{service}` |
| `service` | `TEXT` | `UNIQUE NOT NULL REFERENCES services(id)` | — |
| `objective` | `NUMERIC(8,6)` | `NOT NULL DEFAULT 0.999000` | `CHECK (objective > 0 AND objective < 1)` |
| `window_days` | `INTEGER` | `NOT NULL DEFAULT 30` | `CHECK (window_days > 0)` |
| `exclusions` | `JSONB` | `NOT NULL` | `{"exclude_canary": true, "exclude_mesh_rejected": true, "exclude_retries": true}` |
| `page_burn_rate` | `NUMERIC(10,4)` | `NOT NULL DEFAULT 14.4` | Tier 1 threshold |
| `page_windows` | `JSONB` | `NOT NULL` | 4-tier ladder (`1h+5m@14.4`, `6h+30m@6`, `24h+2h@3`, `72h+6h@1`) |
| `latency_target_ms` | `INTEGER` | `NOT NULL DEFAULT 500` | For R8 latency SLI (Case N) |
| `low_traffic_min_requests` | `INTEGER` | `NOT NULL DEFAULT 100` | R8 low-traffic guard |
| `strategy` | `TEXT` | `NOT NULL DEFAULT 'occurrences'` | `CHECK (strategy IN ('occurrences','timeslices'))` |
| `config_version` | `INTEGER` | `NOT NULL DEFAULT 1` | Incremented on `PUT /slo/{service}` |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | UTC |

### `slo_config_history` (B02/B06)
Immutable snapshots for reproducible historical SLI calculations: `(slo_id TEXT NOT NULL REFERENCES slo_configs(id), config_version INTEGER NOT NULL CHECK (config_version > 0), config_snapshot JSONB NOT NULL, changed_by TEXT NOT NULL, effective_at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY (slo_id, config_version))`. Snapshot all SLO settings including exclusions, windows and strategy. Seed version 1; write each new snapshot and update the current row in one transaction with a version check. Record the applicable version(s) in evaluation/audit events, not just the current SLO value. Preserve existing API fields and exact numeric serialization.

### `fixture_runs`
| Column | Type | Nullable / Default | Constraints / Notes |
| --- | --- | --- | --- |
| `run_id` | `TEXT` | PK | e.g. `RUN-20261204-A-001` |
| `scenario_code` | `TEXT` | `NOT NULL` | Metadata only; core logic never branches on this |
| `adapter_mode` | `TEXT` | `NOT NULL` | `fixture` or `live` |
| `window_start` | `TIMESTAMPTZ` | `NOT NULL` | UTC |
| `window_end` | `TIMESTAMPTZ` | `NOT NULL` | UTC |
| `source_digest` | `TEXT` | `NOT NULL` | SHA-256 of input bundle |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | UTC |

### `request_observations`
| Column | Type | Nullable / Default | Constraints / Notes |
| --- | --- | --- | --- |
| `id` | `TEXT` | PK | Namespaced `f"{run_id}:REQ-{n:05d}"` |
| `run_id` | `TEXT` | `NOT NULL REFERENCES fixture_runs(run_id)` | Index `(run_id, service, timestamp)` |
| `raw_req_id` | `TEXT` | `NOT NULL` | `REQ-00001` |
| `request_identity` | `TEXT` | `NULL` | Groups retries of the same customer request |
| `timestamp` | `TIMESTAMPTZ` | `NOT NULL` | Reconstructed UTC |
| `route` | `TEXT` | `NOT NULL` | — |
| `service` | `TEXT` | `NOT NULL` | Preserves unknown service strings without FK crash |
| `is_known_service` | `BOOLEAN` | `NOT NULL DEFAULT true` | False flags `NEEDS_REVIEW` per §8 |
| `outcome` | `TEXT` | `NOT NULL` | `success` \| `error` |
| `attempt_number` | `INTEGER` | `NOT NULL` | `>= 1` |
| `is_canary` | `BOOLEAN` | `NOT NULL DEFAULT false` | — |
| `mesh_rejected` | `BOOLEAN` | `NOT NULL DEFAULT false` | — |
| `latency_ms` | `INTEGER` | `NOT NULL` | `>= 0` |
| `merchant_id` | `TEXT` | `NULL` | Synthetic ID or scoped pseudonymous alias (R8 per-merchant SLI); never a raw restricted identifier |
| **Unique:** `(run_id, raw_req_id)` | | | |

### `metric_series`
| Column | Type | Nullable / Default | Constraints / Notes |
| --- | --- | --- | --- |
| `id` | `TEXT` | PK | Namespaced `{run_id}:{metric_id}` |
| `run_id` | `TEXT` | `NOT NULL REFERENCES fixture_runs(run_id)` | — |
| `name` | `TEXT` | `NOT NULL` | e.g., `http_requests_total`, `upstream_cx_overflow` |
| `labels` | `JSONB` | `NOT NULL DEFAULT '{}'` | Exact labels (`service`, `rollout`, `status`, `reporter`, `response_flags`) |
| `window_start` | `TIMESTAMPTZ` | `NOT NULL` | UTC |
| `window_end` | `TIMESTAMPTZ` | `NOT NULL` | UTC |
| `value` | `NUMERIC(20,6)` | `NOT NULL` | Exact decimal value |
| `source_adapter` | `TEXT` | `NOT NULL DEFAULT 'fixture'` | `fixture` \| `prometheus` |
| **Index:** `(run_id, name, window_start)` and GIN on `labels` | | | |

### `log_lines`
| Column | Type | Nullable / Default | Constraints / Notes |
| --- | --- | --- | --- |
| `id` | `TEXT` | PK | Namespaced `{run_id}:{log_id}` |
| `run_id` | `TEXT` | `NOT NULL REFERENCES fixture_runs(run_id)` | — |
| `timestamp` | `TIMESTAMPTZ` | `NOT NULL` | UTC |
| `service` | `TEXT` | `NOT NULL` | — |
| `level` | `TEXT` | `NOT NULL` | — |
| `message` | `TEXT` | `NOT NULL` | Untrusted text, sanitized/redacted before storage; restricted original only in encrypted columns if retention is necessary |
| `restricted_cipher` | `BYTEA` | `NULL` | `E05-B` AES-256-GCM ciphertext when field is classified restricted |
| `restricted_nonce` | `BYTEA` | `NULL` | 12-byte GCM nonce |
| `restricted_key_id` | `TEXT` | `NULL` | Active encryption key ID |
| `trace_id` | `TEXT` | `NULL` | Index `(trace_id)` |
| `request_id` | `TEXT` | `NULL` | `x-request-id` correlation |
| `injection_flagged` | `BOOLEAN` | `NOT NULL DEFAULT false` | Set by `R16` `InputGuardrail` |

### `trace_spans`
| Column | Type | Nullable / Default | Constraints / Notes |
| --- | --- | --- | --- |
| `id` | `TEXT` | PK | Namespaced `{run_id}:{span_pk}` |
| `run_id` | `TEXT` | `NOT NULL REFERENCES fixture_runs(run_id)` | — |
| `trace_id` | `TEXT` | `NOT NULL` | Index `(trace_id)` |
| `span_id` | `TEXT` | `NOT NULL` | — |
| `parent_span_id` | `TEXT` | `NULL` | — |
| `service` | `TEXT` | `NOT NULL` | — |
| `span_kind` | `TEXT` | `NOT NULL` | `CLIENT`, `SERVER`, `INTERNAL` |
| `status_code` | `INTEGER` | `NOT NULL` | e.g., `503`, `504`, `429`, `200` |
| `response_flags` | `TEXT` | `NULL` | `UO`, `UH`, `UT`, `UC`, `URX`, `RL` |
| `attributes` | `JSONB` | `NOT NULL DEFAULT '{}'` | — |

### `config_revisions`
| Column | Type | Nullable / Default | Constraints / Notes |
| --- | --- | --- | --- |
| `id` | `TEXT` | PK | Namespaced `{run_id}:{rev_id}` (raw `CFG-014` preserved in `external_id`) |
| `run_id` | `TEXT` | `NOT NULL REFERENCES fixture_runs(run_id)` | — |
| `external_id` | `TEXT` | `NOT NULL` | e.g. `CFG-014` |
| `source_type` | `TEXT` | `NOT NULL DEFAULT 'git'` | `CHECK (source_type IN ('git','gitops','k8s_audit','feature_flag'))` |
| `repository` | `TEXT` | `NOT NULL` | e.g. `infra/mesh` |
| `path` | `TEXT` | `NOT NULL` | e.g. `destinationrules/ledger-service.yaml` |
| `object_kind` | `TEXT` | `NOT NULL` | e.g. `DestinationRule` |
| `object_name` | `TEXT` | `NOT NULL` | e.g. `ledger-service` |
| `field` | `TEXT` | `NOT NULL` | e.g. `trafficPolicy.connectionPool.tcp.maxConnections` |
| `previous_value` | `TEXT` | `NULL` | — |
| `current_value` | `TEXT` | `NOT NULL` | — |
| `commit_sha` | `TEXT` | `NOT NULL` | e.g. `a41f9c2` |
| `author` | `TEXT` | `NOT NULL` | — |
| `merger` | `TEXT` | `NULL` | Separated from author (`R10`) |
| `service_account` | `TEXT` | `NULL` | Separated from human author (`R10`) |
| `committed_at` | `TIMESTAMPTZ` | `NOT NULL` | UTC |
| `merged_at` | `TIMESTAMPTZ` | `NULL` | UTC (Errata #10) |
| `synced_at` | `TIMESTAMPTZ` | `NULL` | UTC effective controller sync time |
| `message` | `TEXT` | `NOT NULL` | Untrusted raw text |
| `is_emergency` | `BOOLEAN` | `NOT NULL DEFAULT false` | — |
| `emergency_change_id` | `TEXT` | `NULL` | Explicit change-record ID (`R10`) |
| `self_heal_enabled` | `BOOLEAN` | `NOT NULL DEFAULT false` | GitOps controller ownership state |
| `controller_type` | `TEXT` | `NULL` | `argocd` \| `flux` \| `none` |

### `query_records`
| Column | Type | Nullable / Default | Constraints / Notes |
| --- | --- | --- | --- |
| `id` | `TEXT` | PK | `QRY-...` |
| `incident_id` | `TEXT` | `NULL REFERENCES incidents(id)` | — |
| `backend` | `TEXT` | `NOT NULL` | `prometheus` \| `loki` \| `tempo` \| `fixture` |
| `query_text` | `TEXT` | `NOT NULL` | Exact `PromQL`/`LogQL`/`TraceQL` query |
| `scope` | `JSONB` | `NOT NULL` | Service, window_start, window_end |
| `result_count` | `INTEGER` | `NOT NULL DEFAULT 0` | — |
| `result_ids` | `JSONB` | `NOT NULL DEFAULT '[]'` | — |
| `gap_reason` | `TEXT` | `NULL` | Non-null when join failed or backend unavailable |
| `executed_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | UTC |

---

## 3. Incident Lifecycle, Remediation, Events & Learning Tables (P0)

### `incidents`
- **Allowed `status` values (§9):** `'DETECTED'`, `'ATTRIBUTING'`, `'ATTRIBUTED'`, `'NEEDS_REVIEW'`, `'PLANNING'`, `'AWAITING_APPROVAL'`, `'EXECUTING'`, `'VERIFYING'`, `'RESOLVED'`, `'ESCALATED'`.
- **Allowed `decision_state` values (§9 separate from processing):** `'UNCONFIRMED'`, `'CONFIRMED'`, `'OVERRIDDEN'`, `'DECLINED'`.
- **Allowed `severity` values (§3/§8):** `'SEV-1'`, `'SEV-2'`, `'SEV-3'`, `'UNATTRIBUTED'`.

| Column | Type | Nullable / Default | Constraints / Notes |
| --- | --- | --- | --- |
| `id` | `TEXT` | PK | Globally allocated `INC-...` identifier; preserve API format (e.g. `INC-004`) |
| `source_incident_id` | `TEXT` | `NULL` | Original fixture-local ID when supplied; not globally unique |
| `run_id` | `TEXT` | `NULL REFERENCES fixture_runs(run_id)` | — |
| `service_id` | `TEXT` | `NOT NULL` | Primary impacted/monitored service |
| `summary` | `TEXT` | `NOT NULL` | — |
| `severity` | `TEXT` | `NOT NULL` | `CHECK` 4 values |
| `severity_reason` | `TEXT` | `NOT NULL` | — |
| `status` | `TEXT` | `NOT NULL DEFAULT 'DETECTED'` | `CHECK` 10 §9 statuses |
| `decision_state` | `TEXT` | `NOT NULL DEFAULT 'UNCONFIRMED'` | Kept separate from `status`; CHECK allowed decision states listed above |
| `autonomy_level` | `TEXT` | `NOT NULL DEFAULT 'L1'` | `CHECK (autonomy_level IN ('L0','L1','L2','L3'))` |
| `kill_switch_active` | `BOOLEAN` | `NOT NULL DEFAULT false` | Forces `L0` within 1 step |
| `attributed_cause` | `JSONB` | `NULL` | Confirmed or proposed cause snapshot |
| `blast_radius` | `JSONB` | `NOT NULL DEFAULT '{}'` | Affected routes/services/replicas + retry amplification |
| `error_budget_consumed` | `NUMERIC(18,6)` | `NOT NULL DEFAULT 0` | Exact fractional budget consumed |
| `error_budget_remaining` | `NUMERIC(18,6)` | `NOT NULL` | Persists across restarts |
| `parent_incident_id` | `TEXT` | `NULL REFERENCES incidents(id)` | Recurrence link preserving prior closure (§8) |
| `version` | `INTEGER` | `NOT NULL DEFAULT 1` | Optimistic concurrency check |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | UTC |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | UTC |

**Replay identity:** Allocate incident and other generated public IDs from durable DB-backed allocators (gaps allowed for identifiers, not audit ordering). Never reset an allocator on replay. Preserve any fixture-local incident ID separately and use a partial unique index on `(run_id, source_incident_id)` where both are non-null. All API lookups and child FKs use the persisted globally unique ID. Preserve exact worked example IDs in isolated seeded test/demo databases; do not hard-code them into production logic. Scope request/evidence joins to the incident's run and keep unknown identifiers flagged rather than silently coercing them.

### `incident_observations`
| Column | Type | Nullable / Default | Constraints / Notes |
| --- | --- | --- | --- |
| `incident_id` | `TEXT` | `NOT NULL REFERENCES incidents(id)` | — |
| `observation_kind` | `TEXT` | `NOT NULL` | `request` \| `metric` \| `log` \| `span` \| `revision` |
| `observation_id` | `TEXT` | `NOT NULL` | Preserves original record ID without rewriting (§8) |
| `linked_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | UTC |
| **PK:** `(incident_id, observation_kind, observation_id)` | | | |

### `attributions`
| Column | Type | Nullable / Default | Constraints / Notes |
| --- | --- | --- | --- |
| `id` | `TEXT` | PK | `ATTR-...` |
| `incident_id` | `TEXT` | `NOT NULL REFERENCES incidents(id)` | — |
| `object_kind` | `TEXT` | `NULL` | `NULL` when abstained (`NEEDS_REVIEW`) |
| `object_name` | `TEXT` | `NULL` | — |
| `field` | `TEXT` | `NULL` | — |
| `previous_value` | `TEXT` | `NULL` | — |
| `current_value` | `TEXT` | `NULL` | — |
| `change_event` | `TEXT` | `NULL` | Commit SHA / change-record ID |
| `evidence_ids` | `JSONB` | `NOT NULL DEFAULT '[]'` | Validated existing metric/log/span IDs |
| `ruled_out` | `JSONB` | `NOT NULL DEFAULT '[]'` | >=1 ruled-out alternative |
| `candidates` | `JSONB` | `NOT NULL DEFAULT '[]'` | Ranked candidates (`R10`) |
| `sources_searched` | `JSONB` | `NOT NULL DEFAULT '[]'` | All 4 sources listed (`R10`) |
| `missing_evidence` | `JSONB` | `NOT NULL DEFAULT '[]'` | Populated on abstention (`Case P`) |
| `operator_question` | `TEXT` | `NULL` | Specific question when `NEEDS_REVIEW` |
| `actor` | `TEXT` | `NOT NULL` | AI or human actor |
| `is_confirmed` | `BOOLEAN` | `NOT NULL DEFAULT false` | — |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | UTC |

### `remediation_plans`
| Column | Type | Nullable / Default | Constraints / Notes |
| --- | --- | --- | --- |
| `id` | `TEXT` | PK | e.g. `PLAN-009` |
| `incident_id` | `TEXT` | `NOT NULL REFERENCES incidents(id)` | — |
| `ladder_level` | `TEXT` | `NOT NULL` | Highest ladder level in plan |
| `approval_state` | `TEXT` | `NOT NULL DEFAULT 'PENDING'` | `PENDING` \| `APPROVED` \| `EDITED` \| `REJECTED` \| `NOT_REQUIRED` \| `ESCALATED` |
| `safety_verdict` | `JSONB` | `NOT NULL` | Guard-by-guard evaluation results |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | UTC |

### `remediation_actions`
| Column | Type | Nullable / Default | Constraints / Notes |
| --- | --- | --- | --- |
| `id` | `TEXT` | PK | e.g. `ACT-003` |
| `plan_id` | `TEXT` | `NOT NULL REFERENCES remediation_plans(id)` | — |
| `incident_id` | `TEXT` | `NOT NULL REFERENCES incidents(id)` | — |
| `ladder_level` | `TEXT` | `NOT NULL` | `retry_with_backoff`..`escalate` |
| `action` | `TEXT` | `NOT NULL` | Action verb (`roll_back`, `open_revert_pr`, etc.) |
| `target` | `TEXT` | `NOT NULL` | e.g., `DestinationRule/ledger-service` |
| `args` | `JSONB` | `NOT NULL DEFAULT '{}'` | Exact arguments |
| `args_digest` | `TEXT` | `NOT NULL` | Canonical SHA-256 of `(action, target, args)` |
| `idempotency_key` | `TEXT` | `UNIQUE NOT NULL` | Enforces single execution (`R5`) |
| `idempotency_class` | `TEXT` | `NOT NULL` | `idempotent` \| `non_idempotent` \| `irreversible` |
| `reversibility` | `TEXT` | `NOT NULL` | Assessment string |
| `blast_radius` | `JSONB` | `NOT NULL` | Action blast radius |
| `requires_approval` | `BOOLEAN` | `NOT NULL` | — |
| `precondition_version` | `TEXT` | `NULL` | Expected target revision/commit |
| `execution_state` | `TEXT` | `NOT NULL DEFAULT 'PROPOSED'` | `PROPOSED` \| `QUEUED` \| `EXECUTED` \| `REFUSED` \| `FAILED` \| `COMPENSATED` |
| `outcome_payload` | `JSONB` | `NULL` | Returned verbatim on HTTP `200` idempotent replay |
| `external_op_ref` | `TEXT` | `NULL` | PR URL/ID or simulated op ID for crash reconciliation |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | UTC |

### `approvals`
| Column | Type | Nullable / Default | Constraints / Notes |
| --- | --- | --- | --- |
| `id` | `TEXT` | PK | `APR-...` |
| `plan_id` | `TEXT` | `NOT NULL REFERENCES remediation_plans(id)` | — |
| `action_id` | `TEXT` | `NULL REFERENCES remediation_actions(id)` | — |
| `args_digest` | `TEXT` | `NOT NULL` | Must match current action `args_digest` |
| `target_version` | `TEXT` | `NULL` | — |
| `decision` | `TEXT` | `NOT NULL` | `approved` \| `edited` \| `rejected` \| `escalated` |
| `approver_actor` | `TEXT` | `NOT NULL` | — |
| `approver_role` | `TEXT` | `NOT NULL` | — |
| `rationale` | `TEXT` | `NOT NULL` | — |
| `expires_at` | `TIMESTAMPTZ` | `NOT NULL` | Timeout moves to `ESCALATED`, never auto-approves |
| `decided_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | UTC |

### `verifications`
| Column | Type | Nullable / Default | Constraints / Notes |
| --- | --- | --- | --- |
| `id` | `TEXT` | PK | `VER-...` |
| `incident_id` | `TEXT` | `NOT NULL REFERENCES incidents(id)` | — |
| `cause_removed` | `BOOLEAN` | `NOT NULL` | Independent boolean (`R12`) |
| `symptom_resolved` | `BOOLEAN` | `NOT NULL` | Independent boolean (`R12`) |
| `hold_seconds` | `INTEGER` | `NOT NULL` | — |
| `coverage_pct` | `NUMERIC(6,2)` | `NOT NULL` | — |
| `before_sli` | `NUMERIC(10,6)` | `NOT NULL` | — |
| `after_sli` | `NUMERIC(10,6)` | `NOT NULL` | — |
| `metastable_storm` | `BOOLEAN` | `NOT NULL DEFAULT false` | True for Case M |
| `verified_by` | `TEXT` | `NOT NULL` | — |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | UTC |

### `domain_events` (Immutable Append-Only Event Store — §9 & §19)
| Column | Type | Nullable / Default | Constraints / Notes |
| --- | --- | --- | --- |
| `audit_seq` | `BIGINT` | `UNIQUE NOT NULL` | Positive, gap-free committed order allocated transactionally via `audit_sequence_state`; no sequence/default |
| `id` | `TEXT` | PK | `EVT-...` |
| `stream_id` | `TEXT` | `NOT NULL` | Incident / Plan / Action / Model stream ID |
| `stream_seq` | `INTEGER` | `NOT NULL` | Per-stream optimistic version |
| `entity_id` | `TEXT` | `NOT NULL` | Queried by `GET /history/{entity_id}` |
| `event_type` | `TEXT` | `NOT NULL` | All 13 PS §9 types + Saga/guardrail/correction events |
| `stage` | `TEXT` | `NOT NULL` | `collect`..`learn` or `human` |
| `actor` | `TEXT` | `NOT NULL` | — |
| `role` | `TEXT` | `NOT NULL` | — |
| `timestamp` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | UTC |
| `note` | `TEXT` | `NOT NULL` | — |
| `before_value` | `JSONB` | `NULL` | — |
| `after_value` | `JSONB` | `NULL` | — |
| `evidence_ids` | `JSONB` | `NOT NULL DEFAULT '[]'` | — |
| **Unique:** `(stream_id, stream_seq)` | **Invariant:** Application DB role performs `INSERT`/`SELECT` only (no `UPDATE`/`DELETE`). | | |

### `audit_sequence_state` (B02; P0)
`(singleton_id SMALLINT PRIMARY KEY CHECK (singleton_id = 1), last_seq BIGINT NOT NULL CHECK (last_seq >= 0))`; seed `(1, 0)` once. In the same short transaction as the event, aggregate update and outbox insert, lock the singleton row, increment `last_seq` by the number of events, assign the returned contiguous range, and commit. The lock is held until commit, so rollbacks do not leave gaps and another event transaction cannot publish a later sequence first. Never use `nextval()` or `MAX(audit_seq)+1` for this ordering. Use one documented lock acquisition order for all writers; do not hold locks across external calls. Per-stream sequence allocation must also be protected by the relevant aggregate/stream lock or compare-and-swap and the existing uniqueness constraint. `GET /events?after=sequence` returns committed events sorted by `audit_seq ASC` with a cursor based on the last returned row. A single global allocator is a deliberate small-demo throughput tradeoff; retain append-only privileges (including no TRUNCATE) for the non-owner application role.

### `agent_trajectories`
| Column | Type | Nullable / Default | Constraints / Notes |
| --- | --- | --- | --- |
| `id` | `BIGSERIAL` | PK | — |
| `incident_id` | `TEXT` | `NOT NULL REFERENCES incidents(id)` | — |
| `step_number` | `INTEGER` | `NOT NULL` | — |
| `input_digest` | `TEXT` | `NOT NULL` | SHA-256 of sanitized input |
| `reasoning_summary` | `TEXT` | `NOT NULL` | Concise sanitized summary |
| `tool_name` | `TEXT` | `NOT NULL` | — |
| `tool_args` | `JSONB` | `NOT NULL` | — |
| `tool_result` | `JSONB` | `NOT NULL` | — |
| `guardrail_decisions` | `JSONB` | `NOT NULL` | — |
| `duration_ms` | `INTEGER` | `NOT NULL` | — |
| `token_count` | `INTEGER` | `NOT NULL DEFAULT 0` | — |
| `model_version` | `TEXT` | `NOT NULL` | — |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | UTC |

### `outbox_jobs` (Transactional Outbox + Durable Worker Leases — R5, R17)
| Column | Type | Nullable / Default | Constraints / Notes |
| --- | --- | --- | --- |
| `id` | `TEXT` | PK | `JOB-...` |
| `dispatch_key` | `TEXT` | `UNIQUE NOT NULL` | Prevents duplicate dispatch across API replicas |
| `job_type` | `TEXT` | `NOT NULL` | `execute_action` \| `replay_otel` \| `send_notification` \| `anchor_batch` \| `approval_receipt` \| `register_model` |
| `event_id` | `TEXT` | `NOT NULL REFERENCES domain_events(id)` | Written in same DB transaction |
| `payload` | `JSONB` | `NOT NULL` | — |
| `state` | `TEXT` | `NOT NULL DEFAULT 'PENDING'` | `PENDING` \| `LEASED` \| `DONE` \| `FAILED` |
| `lease_owner` | `TEXT` | `NULL` | Worker instance ID |
| `lease_expires_at` | `TIMESTAMPTZ` | `NULL` | Enables crash recovery when worker restarts |
| `lease_token` | `BIGINT` | `NOT NULL DEFAULT 0` | Increment on every claim/reclaim; fences stale worker completions |
| `last_error` | `TEXT` | `NULL` | Sanitized failure code/detail only |
| `completed_at` | `TIMESTAMPTZ` | `NULL` | Set when successfully completed |
| `attempts` | `INTEGER` | `NOT NULL DEFAULT 0` | — |
| `available_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | UTC |

**Worker invariants (B02/B09/B10/B14):** Claim eligible pending/expired leased jobs atomically in a short transaction using `FOR UPDATE SKIP LOCKED`, setting owner, expiry, incremented token and attempts. Renew or complete only with the matching owner/token and a still-valid lease; clear lease fields when leaving `LEASED`. Use bounded retries with backoff; terminal failure is visible. Write state transition, audit event, and dispatch row atomically. Atomically reserve the action's idempotency key before dispatch; bind the key to its incident, action, target and arguments, reject conflicting reuse, and return the saved response for a completed identical replay before checking current state preconditions. A lease alone does not guarantee exactly-once external effects: use a stable downstream idempotency key and durable external operation reference, reconcile uncertain outcomes before retrying, and never blindly repeat a non-idempotent or irreversible action. Recheck exact approval digest, target version, expiry, safety guards and current state immediately before dispatch; on ambiguity fail closed or escalate. No external network call while a DB transaction holds locks.

### `operator_corrections` (R14)
| Column | Type | Nullable / Default | Constraints / Notes |
| --- | --- | --- | --- |
| `id` | `TEXT` | PK | `COR-...` |
| `incident_id` | `TEXT` | `NOT NULL REFERENCES incidents(id)` | — |
| `service_id` | `TEXT` | `NOT NULL` | Exact entity key for retrieval |
| `failure_mechanism` | `TEXT` | `NOT NULL` | e.g., `connection_pool_overflow` |
| `previous_claim` | `JSONB` | `NOT NULL` | — |
| `corrected_claim` | `JSONB` | `NOT NULL` | — |
| `rationale` | `TEXT` | `NOT NULL` | — |
| `actor` | `TEXT` | `NOT NULL` | — |
| `policy_version` | `TEXT` | `NOT NULL` | — |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | UTC |

### `self_alerts` & `worker_heartbeats` (R13)
- `worker_heartbeats`: `(worker_id TEXT PK, last_seen_at TIMESTAMPTZ NOT NULL, queue_depth INTEGER NOT NULL, oldest_job_age_sec INTEGER NOT NULL)`
- `self_alerts`: `(id TEXT PK, alert_name TEXT NOT NULL, state TEXT NOT NULL CHECK (state IN ('FIRING','CLEARED')), condition_detail TEXT NOT NULL, fired_at TIMESTAMPTZ NOT NULL, cleared_at TIMESTAMPTZ NULL)`

### `notifications` (P0 In-App Outbox + P2 Telegram) & `security_events` (P0 privacy baseline; P1 E05 integration)
- `notifications`: `(id TEXT PK, event_id TEXT REFERENCES domain_events(id), kind TEXT NOT NULL, recipient_alias TEXT NOT NULL, dispatch_key TEXT UNIQUE NOT NULL, channel TEXT NOT NULL, state TEXT NOT NULL CHECK (state IN ('PENDING','SENT','FAILED','BLOCKED')), attempts INTEGER NOT NULL DEFAULT 0, payload_digest TEXT NOT NULL, last_error TEXT NULL, time_basis TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now())`
- `security_events`: `(id TEXT PK, rule_id TEXT NOT NULL, actor TEXT NOT NULL, stage TEXT NOT NULL, destination_category TEXT NOT NULL, outcome TEXT NOT NULL CHECK (outcome IN ('ALLOWED','DENIED','KEY_ERROR')), masked_detail TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now())`

---

## 4. P1 Extension Tables (`E01–E05`, `B15–B17`)

These tables are additive migrations; core operations and privacy controls remain functional with all extension flags off. In the compact declarations below, fields are NOT NULL unless explicitly optional; receipt metadata is nullable until confirmed. All timestamps are UTC. Digests are canonical SHA-256 hex strings, validated as 64 hexadecimal characters.

### E01 — Digital Twin (B15)
- `twin_runs`: `(id TEXT PK, incident_id TEXT REFERENCES incidents(id), snapshot_id TEXT, target_revision TEXT, input_digest TEXT, baseline_metrics JSONB, candidate_metrics JSONB, risk_result TEXT CHECK (risk_result IN ('PASS','RISK','INCONCLUSIVE')), assumptions JSONB, seeds JSONB, created_at TIMESTAMPTZ DEFAULT now())`. Store actual simulation outputs and snapshot references, never hard-coded results.

### E02 — Checkpoints and progressive remediation (B15)
- `checkpoints`: `(id TEXT PK, action_id TEXT REFERENCES remediation_actions(id), target_id TEXT, previous_revision TEXT, expected_after_revision TEXT, before_cipher BYTEA, before_nonce BYTEA, key_id TEXT, diff_digest TEXT, expires_at TIMESTAMPTZ)`; validate nonce length and ciphertext authentication; retain only encrypted restricted snapshots.
- `progress_steps`: `(id TEXT PK, checkpoint_id TEXT REFERENCES checkpoints(id), step_number INTEGER CHECK (step_number > 0), scope TEXT, args_digest TEXT, status TEXT, hold_seconds INTEGER DEFAULT 0 CHECK (hold_seconds >= 0), outcome JSONB NULL, compensation_ref TEXT NULL, UNIQUE(checkpoint_id, step_number))`. Scope, hold and compensation results must be recoverable after worker restart; validate status against E02 domain contract.

### E03/E04 — Shared model history and RL (B16)
- `model_versions`: `(id TEXT PK, family TEXT CHECK (family IN ('RL','FL')), version INTEGER CHECK (version > 0), sha256 TEXT, metrics_digest TEXT NULL, artifact_path TEXT, feature_schema_digest TEXT, status TEXT CHECK (status IN ('CANDIDATE','APPROVED','FROZEN','RETIRED')), promotion_event_id TEXT NULL UNIQUE REFERENCES domain_events(id), created_at TIMESTAMPTZ DEFAULT now(), UNIQUE(family, version))`. Artifact path is a controlled local reference, not an arbitrary external URL. Approved/frozen rows require promotion event and metrics digest; freeze the artifact and version metadata, not merely a label. Persist RL Q-table/action mask or FL parameters, feature schema, class order and round history in the versioned artifact; no autonomous promotion.
- `rl_transitions`: `(id TEXT PK, model_version_id TEXT NULL REFERENCES model_versions(id), state_key TEXT, action_id TEXT REFERENCES remediation_actions(id), reward_components JSONB, next_state_key TEXT, terminal BOOLEAN, policy_version TEXT, verification_id TEXT REFERENCES verifications(id), ranking_before JSONB NULL, ranking_after JSONB NULL, created_at TIMESTAMPTZ DEFAULT now())`. Record rewards from verified outcomes and deduplicate training consumption (e.g. unique `(action_id, verification_id, policy_version)` when one transition per verified action); maintain eligibility masks. `model_version_id` may be absent before a trained artifact is saved.
- `model_evaluations`: `(id TEXT PK, model_version_id TEXT REFERENCES model_versions(id), evaluation_scope TEXT, client_alias TEXT NULL, evaluation_kind TEXT, sample_count INTEGER CHECK (sample_count >= 0), metrics JSONB, evaluation_digest TEXT, created_at TIMESTAMPTZ DEFAULT now())`. Store held-out baseline/local/global or RL ranking comparisons, aggregate counts and measured results. Null/unavailable metrics must be explicit; do not fabricate improvements.

### E04 — Federated Learning (B16)
- `fl_training_runs`: `(id TEXT PK, initial_model_version_id TEXT NULL REFERENCES model_versions(id), feature_schema_digest TEXT, expected_clients INTEGER DEFAULT 3 CHECK (expected_clients > 0), min_quorum INTEGER DEFAULT 3 CHECK (min_quorum > 0 AND min_quorum <= expected_clients), status TEXT CHECK (status IN ('PENDING','RUNNING','COMPLETED','FAILED')), created_at TIMESTAMPTZ DEFAULT now(), completed_at TIMESTAMPTZ NULL)`.
- `fl_clients`: `(id TEXT PK, client_name TEXT UNIQUE, enabled BOOLEAN DEFAULT true, created_at TIMESTAMPTZ DEFAULT now())`; use synthetic aliases, no credentials or raw private data.
- `fl_rounds`: retain globally unique `round_id INTEGER PK` (DB-generated); add `(training_run_id TEXT REFERENCES fl_training_runs(id), round_number INTEGER CHECK (round_number > 0), status TEXT CHECK (status IN ('PENDING','COLLECTING','AGGREGATED','FAILED')), input_model_digest TEXT, global_accuracy NUMERIC NULL CHECK (global_accuracy BETWEEN 0 AND 1), global_f1 NUMERIC NULL CHECK (global_f1 BETWEEN 0 AND 1), participant_count INTEGER DEFAULT 0 CHECK (participant_count >= 0), artifact_sha256 TEXT NULL, model_version_id TEXT NULL REFERENCES model_versions(id), created_at TIMESTAMPTZ DEFAULT now(), UNIQUE(training_run_id, round_number))`.
- `fl_client_metrics`: `(id TEXT PK, round_id INTEGER REFERENCES fl_rounds(round_id), client_id TEXT REFERENCES fl_clients(id), client_name TEXT, sample_count INTEGER CHECK (sample_count >= 0), evaluation_sample_count INTEGER CHECK (evaluation_sample_count >= 0), local_accuracy NUMERIC NULL CHECK (local_accuracy BETWEEN 0 AND 1), local_f1 NUMERIC NULL CHECK (local_f1 BETWEEN 0 AND 1), confusion_counts JSONB NULL, evaluation_metrics JSONB, UNIQUE(round_id, client_id))`; `client_name` is the display alias snapshot. Store only aggregate evaluation results.
- `fl_client_updates`: `(id TEXT PK, round_id INTEGER REFERENCES fl_rounds(round_id), client_id TEXT REFERENCES fl_clients(id), update_digest TEXT, input_model_digest TEXT, schema_digest TEXT, sample_count INTEGER CHECK (sample_count > 0), validation_status TEXT CHECK (validation_status IN ('ACCEPTED','REJECTED')), rejection_code TEXT NULL, received_at TIMESTAMPTZ DEFAULT now(), UNIQUE(round_id, client_id, update_digest))`. Partial unique index on `(round_id, client_id)` WHERE `validation_status = 'ACCEPTED'`. Reject duplicate/stale/invalid updates before aggregation; count only distinct accepted clients. No quorum means no new model. Rejected malformed envelopes that cannot meet typed constraints are logged as sanitized security/audit events instead of invented valid updates. Freeze the accepted client set and persist the round output atomically; no late updates after aggregation.
- Client training data stays in isolated local stores; the central database contains permitted digests, aliases, counts and metrics, not raw training rows. Persist model parameters only in controlled artifacts; FedAvg alone does not guarantee differential privacy or secure aggregation.

### E05 — Blockchain, smart contracts and privacy (B17)

PostgreSQL remains authoritative. Only sanitized opaque IDs and digests (plus permitted sequence ranges/kind/family/version codes) go on-chain. Core decisions are valid on DB commit, not on chain confirmation. Reuse the transactional `outbox_jobs` table as the anchor outbox (`anchor_batch`, `approval_receipt`, `register_model`) rather than introducing a second competing queue.

**Shared receipt fields** (include in each of the three tables): `status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','ANCHORED','FAILED','MISMATCH'))`, `tx_hash TEXT NULL`, `block_number BIGINT NULL CHECK (block_number >= 0)`, `chain_id BIGINT NOT NULL CHECK (chain_id > 0)`, `contract_address TEXT NOT NULL`, `confirmed_at TIMESTAMPTZ NULL`, `verification_status TEXT NULL CHECK (verification_status IN ('MATCH','MISMATCH','NOT_ANCHORED','UNAVAILABLE'))`, `verified_at TIMESTAMPTZ NULL`, `last_error TEXT NULL` (sanitized). `ANCHORED` requires actual receipt metadata; use trusted configured chain/contract for verification, not DB-provided replacement addresses. Receipt metadata and verification status may change; committed content fields are immutable. Use an event for each verification/failure with a sanitized detail; prevent recursive anchor-only bookkeeping events from generating endless anchor jobs (batch only the defined auditable event stream; document the rule and include all core/security events).

**`audit_batches` — AuditAnchor:** `(batch_id TEXT PK, schema_version INTEGER, first_seq BIGINT CHECK (first_seq > 0), last_seq BIGINT CHECK (last_seq >= first_seq), previous_batch_digest TEXT NULL, batch_digest TEXT UNIQUE, salt_cipher BYTEA, salt_nonce BYTEA, key_id TEXT, created_at TIMESTAMPTZ DEFAULT now(), UNIQUE(first_seq), UNIQUE(last_seq))` plus shared receipt fields. Persist encrypted batch salt and canonical digest inputs via membership; the first batch alone has null previous digest. Use serialized batch construction to prevent overlapping ranges (lock a singleton cursor or take a transaction-scoped advisory lock); ensure every committed auditable event in the covered range is included exactly once and ranges follow the previous batch. For simplicity, cover all `domain_events` in global order; anchor-job internal transport/confirmation bookkeeping updates receipt/outbox tables rather than emitting recursive domain events. Core/security events, including user-triggered verification and actual mismatch/security alerts, remain auditable. Generate batches only for new eligible committed events, not for receipt state changes.

**`audit_batch_events`:** `(batch_id TEXT REFERENCES audit_batches(batch_id), event_id TEXT UNIQUE REFERENCES domain_events(id), audit_seq BIGINT UNIQUE REFERENCES domain_events(audit_seq), event_digest TEXT, PRIMARY KEY(batch_id, event_id))`. Enforce the event ID and sequence refer to the same row with a composite FK to `domain_events(id, audit_seq)` (add matching UNIQUE there). Persist stable canonical envelope inputs (schema version, range, ordered digest list, previous digest and salt); recompute membership/digests from actual source events when verifying, not just stored hashes. Detect missing or altered events and broken continuity. Keep the P0 event store append-only; membership belongs in this separate table, not an UPDATE to `domain_events`.

**`approval_receipts` — ApprovalReceipt:** `(receipt_id TEXT PK, decision_event_id TEXT UNIQUE REFERENCES domain_events(id), approval_id TEXT NULL UNIQUE REFERENCES approvals(id), kind_code SMALLINT CHECK (kind_code BETWEEN 1 AND 5), digest TEXT, salt_cipher BYTEA, salt_nonce BYTEA, key_id TEXT, created_at TIMESTAMPTZ DEFAULT now())` plus shared receipt fields. Kinds: 1 approval, 2 rejection, 3 edit-and-approve, 4 incident closure, 5 model promotion. Action approval/rejection/edit receipts link to the associated immutable decision event and approval row; closure/promotion use the decision event with null approval ID. Validate event kind, actor role and decision scope; hash canonical sanitized decision data with off-chain random salt. Never put names, rationale text or action arguments on-chain.

**`model_registry_entries` — ModelRegistry:** `(model_id TEXT PK, model_version_id TEXT UNIQUE REFERENCES model_versions(id), family_code SMALLINT CHECK (family_code IN (1,2)), version INTEGER CHECK (version > 0), artifact_digest TEXT, metrics_digest TEXT, promotion_receipt_id TEXT UNIQUE REFERENCES approval_receipts(receipt_id), created_at TIMESTAMPTZ DEFAULT now())` plus shared receipt fields. Family 1 = FL, 2 = RL. Validate that family/version/digests match the frozen approved model, and the referenced receipt is kind 5 for the same promotion event and is confirmed on the trusted chain before submission. Do not register or promote models after freeze. At model load compare local artifact digest with release manifest; chain verification is asynchronous. Mismatch disables the advisory model; unavailable chain only labels the registry unverified.

**Dispatch and integrity:** Event/receipt intent and outbox job creation must be atomic. An audit-batch job is created in the transaction persisting its batch/membership and references an existing covered event. Use deterministic per-object dispatch keys; reconcile contract readback and tx receipt before retry, serialize signer nonce use, and stop on conflicting existing digest. Confirm via real successful receipt and readback. Chain outage leaves pending work durable and never blocks core remediation; unavailable authoritative audit DB blocks unsafe writes. Test X05/X07 before enabling. No sensitive payload, raw secrets or private training records go on-chain. The four local Besu validators share one administrative trust boundary.

---

## 5. Seed Data (`B02` Idempotent Seeder)
- All 8 baseline Kolapata Pay services + directed dependencies (`gateway-edge -> payments-api -> {ledger-service, kyc-service, fx-rates-service}`; off-path `settlement-service`, `notification-service`, `fx-rates-cache`).
- 6 `demo_actors` (`sre-demo`, `platform-demo`, `service-owner-demo`, `manager-demo`, `viewer-demo`, `security-demo`).
- Default `slo_configs` (`0.999000`, `30` days, `14.4x/6x/3x/1x`, all 3 exclusions enabled) for edge-path services.

---

## 6. Assumptions and Questions for Review (`Q-008`)

1. **Ordering:** retain global `audit_seq` and per-stream `(stream_id, stream_seq)`; approve the transactional counter instead of `BIGSERIAL` for committed order and contiguous blockchain batches.
2. **Replay:** preserve namespaced request/telemetry IDs and allocate globally unique generated incident/plan/action IDs while keeping existing API formats and isolated worked-example IDs. Confirm source-ID lookup behavior with API/fixture owners.
3. **Optimistic locking:** retain `incidents.version`; use atomic compare-and-swap updates (`WHERE id = ... AND version = expected`), check affected rows and apply state/audit/outbox changes in a single transaction.
4. **Unknown entities:** intentionally retain no FK from `request_observations.service` to `services.id`; persist unknown identifiers with `is_known_service=false` and route to `NEEDS_REVIEW`.
5. **Privacy:** approve sanitized normal columns and encrypted restricted originals, as defined below. Privacy is baseline even with blockchain disabled.
6. **Extensions:** approve the additional learning metadata and separate immutable batch membership; confirm artifact location, canonical serialization and promotion event contract with B16/B17 owners. Keep optional migrations separate from core B02.

## 7. Mandatory Migration and Repository Rules (H01/B02)

### 7.1 Integrity and indexes
- Create referenced tables before FK constraints (e.g. `incidents` before `query_records`); create unique indexes as actual PostgreSQL constraints/indexes. Validate FK columns and index common join paths. Use positive-version/sequence/count checks, nonnegative latency/attempt/hold/token fields, `window_end >= window_start`, `coverage_pct BETWEEN 0 AND 100`, and valid enumerated values wherever listed. Validate finite numeric metrics, JSON shapes and allowed fields at domain boundaries. Do not constrain legitimately negative remaining budget to zero.
- Enforce action/plan incident consistency with composite FK `(plan_id, incident_id)` to a matching unique pair on `remediation_plans`. For non-null approval action ID, use composite FK `(action_id, plan_id)` to a matching unique pair on `remediation_actions`. Plan-level approvals remain nullable-action records; bind approval to exact canonical action/plan digest and target versions; immutable decisions are never overwritten. Validate role and expiry in the core. Verification and correction links must belong to the same incident.
- Polymorphic `incident_observations` and evidence IDs intentionally lack ordinary single-table FKs. Resolve each kind/ID through the matching evidence repository; require existence and correct run/scope before confirming attribution or executing an action. Preserve unknown raw IDs as review evidence without treating them as verified links. Enforce validation inside the same transaction when linking persisted evidence; never delete referenced audit evidence during replay.
- Recommended B-tree indexes: `incidents(run_id, created_at)`, `incidents(status, updated_at)`, `incidents(service_id, created_at)`, `query_records(incident_id, executed_at)`, `log_lines(run_id, service, timestamp)`, `trace_spans(run_id, trace_id)`, `config_revisions(run_id, object_kind, object_name, synced_at)`, `attributions(incident_id, created_at)`, `remediation_plans(incident_id, created_at)`, `remediation_actions(incident_id, execution_state)`, `approvals(plan_id, decided_at)`, `approvals(action_id, decided_at)`, `verifications(incident_id, created_at)`, `domain_events(entity_id, audit_seq)`, `agent_trajectories(incident_id, step_number)`, `operator_corrections(service_id, failure_mechanism, created_at)` and `notifications(state, created_at)`.
- Outbox partial indexes: `(available_at, id) WHERE state='PENDING'` and `(lease_expires_at, id) WHERE state='LEASED'`. Lease fields must be non-null exactly while leased (owner and expiry); token and attempts nonnegative. Extension indexes: `audit_batches(status, first_seq)`, `approval_receipts(status, created_at)`, `model_registry_entries(status, created_at)` and other non-indexed child FK columns as needed. Avoid duplicate indexes already supplied by PK/UNIQUE constraints.
- `domain_events`, SLO history, approval decisions and anchored content are append-only under ordinary application roles; migrations use a separate privileged owner. Keep security/verification outcomes as new records or mutable receipt metadata, not edits to original audit data. No unrestricted delete, update or truncate access to immutable tables.

### 7.2 Privacy and encryption (P0 boundary; E05-B proof in B17)
- `log_lines.message`, `trace_spans.attributes`, `config_revisions` text/values, `query_records` queries, incident summaries/attributions, action args/results, approval rationales, event before/after/note, trajectory args/results, corrections, outbox payloads and notifications may contain untrusted or restricted data. Persist only schema-validated safe/redacted representations in ordinary text/JSON columns. If preserving an original is necessary and permitted, encrypt it before insertion; otherwise discard it. Do not alter the meaning of authorized remediation arguments: retain an exact authorized encrypted representation where needed, use opaque references in safe views, and compute exact-action binding digests from the canonical authorized values (do not expose low-entropy secret hashes externally). Unknown or ambiguous data fails closed. Keep source text inert and preserve injection flags.
- Add `restricted_payloads` (B02): `(id TEXT PRIMARY KEY, entity_type TEXT NOT NULL, entity_id TEXT NOT NULL, field_name TEXT NOT NULL, schema_version INTEGER NOT NULL CHECK (schema_version > 0), ciphertext BYTEA NOT NULL, nonce BYTEA NOT NULL CHECK (octet_length(nonce)=12), key_id TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE(entity_type, entity_id, field_name, schema_version))`. Entity/field references validated by the owning repository in the same transaction; use unique immutable entity/record versions for changing originals. No raw original in normal columns or logs. Retain existing inline encrypted log/checkpoint/salt fields (do not store duplicate originals); enforce all-or-none cipher/nonce/key triples and 12-byte nonce on each. AES-256-GCM with a fresh random nonce per encryption under a key, authenticated associated data binding record/field/schema/key, and authorized decrypt only. Keys outside Git/database, separate blockchain signing key. Authentication failure or missing key must fail closed. Encrypt only where restricted, not every synthetic metric.
- Invoke `sanitize_for_purpose` at ingestion/persistence as appropriate and again before model calls, exports, notifications, FL and chain writes. Use destination-specific allowlists; private originals never reach hosted model, public logs, chat or chain. Store security events even when E05 anchoring is disabled. No raw data in error messages. RBAC and privacy do not depend on availability of optional extensions.

### 7.3 Acceptance checklist before H01 sign-off / implementation completion
- [ ] Lead planner approves revised schema and confirms migration ownership, exact API/domain compatibility and extension flag boundaries; set `Status: APPROVED <time>` only after actual review.
- [ ] Run clean PostgreSQL 16 upgrade, downgrade (where safe), upgrade and repeat seeding; test fixtures with isolated DBs; verify required indexes and constraints.
- [ ] Replay overlapping scenarios twice; preserve prior incidents/evidence and IDs; unknown services remain `NEEDS_REVIEW`.
- [ ] Concurrent API writers and rolled-back event transaction: no lost event in cursor polling, no gaps in committed audit order, stale versions rejected.
- [ ] Concurrent workers and crash/lease-expiry test: no duplicate logical action; stale completion rejected and uncertain external outcomes reconciled. Replay returns original completed response before state preconditions.
- [ ] Exact approval binding, expiry and cross-incident/plan FK tests; verify historical SLO version survives subsequent edits.
- [ ] Synthetic secret injection/storage/egress tests: no plaintext in normal columns, exports, prompts, notifications, model artifacts or chain; authorized decrypt succeeds, altered ciphertext and unauthorized access fail.
- [ ] B16/X04: multiple FL runs, duplicate/stale update rejection, missing-client/quorum failure, independently verified weighted aggregation and held-out evaluation; no raw local datasets in central DB.
- [ ] B17/X05: actual chain transactions; full audit range/membership verification; changed/deleted records mismatch; approval, closure and model-promotion receipt verification; chain outage/recovery without duplicate anchoring; frozen artifact tamper detection; unauthorized writes denied.
- [ ] X07: core remains functional with all optional extension flags disabled, with audit and privacy protections still active.

**Review note:** This revision proposes schema and repository requirements only. No migrations, tests, blockchain transactions or repository pushes have been performed by preparing this document. Confirm names/enum mappings and API compatibility with chunk owners before approval.

## 8. Revision 3 — workflow integration and remaining schema review gates

These are normative design additions to the draft above; where a prior compact declaration conflicts, apply this section. No new migration is claimed.

- **Simulation binding (B15):** add `plan_id` FK, optional `action_id` FK, canonical `candidate_args_digest`, `simulator_version`, `completed_at`, and sanitized `result_reason` to `twin_runs`. Bind the snapshot and exact candidate revision/digest to the plan. Check the incident/plan/action relationship. A changed argument or target invalidates the applicable PASS; a PASS is advisory only. Store actual baseline/candidate metrics, assumptions and seed; record skipped/disabled simulation explicitly in domain events.
- **Evidence time and source (B02/B07/B09):** add optional `started_at`, `ended_at` and `duration_ns` to `trace_spans`, validating ordered timestamps and nonnegative duration when known; preserve missing values as unknown. Use unique `(run_id, trace_id, span_id)` for stable span identity when source IDs are available. In `config_revisions`, Git-specific fields (`commit_sha`, `repository`, `path`, `committed_at`, `author`) may be null when a non-Git source genuinely lacks them; keep stable source type/external ID, source event/effective timestamps, actor identity if known and provenance. Require Git fields when source type is Git, do not invent Git metadata for feature flags or audit changes. Unique `(run_id, source_type, external_id)` only if a source event is one field per record; otherwise include exact object and field in the key.
- **Verification (B10):** make `cause_removed`, `symptom_resolved`, `before_sli`, `after_sli` nullable when unknown/no data/not applicable. Record `action_id` when applicable, evidence IDs, evaluation window, `hold_started_at`, `hold_completed_at`, coverage and `verification_status` (`PENDING`, `VERIFIED`, `FAILED`, `INCONCLUSIVE`); missing evidence cannot produce VERIFIED. Explicitly distinguish cause removal and symptom recovery. A human closure command references the successful verification, budget consumption and immutable decision event.
- **Plan and Saga (B04/B09/B10):** store ordered action number (unique per plan), dry-run verdict/reference, expected target version, proposal/policy version and exact digest. Persist per-step prepare/PR/approval/CI/merge/sync/verify/compensation results as immutable typed events with stable step keys and external refs; project current state from those events and outbox. Require successful CI, valid exact approval, current ownership and expected version before merge; do not reset unrelated Git history. For uncertain execution reconcile before retry. Preserve failed and compensated steps.
- **Global controls (B04/B08/B14):** persist a singleton global kill-switch/control state (either a dedicated projection or a well-defined immutable control stream plus transactional projection), with version, actor/time and reason. Every write boundary checks it and incident autonomy in the same authorization path. Default L1, L0 on kill switch. Track per-incident/agent-run budget and consumed steps/calls/tokens/action count via durable trajectories and events; do not reset the budget merely on worker restart. No fixed four simulation attempts.
- **Learning (B11/B16):** correction retrieval, calibration and post-incident review remain P0; use durable events/projections and preserve evidence and model/policy versions. Federated client weights stay in controlled artifacts only if retention is necessary; persist update digest and aggregation inputs/reproducibility metadata; evaluate local/global models before human promotion. Do not attempt to train Gemini itself.
- **Schema approval:** review these choices with lane owners, especially nullable non-Git metadata, verification unknown states, global control projection, API compatibility, and actual SQLAlchemy/Alembic migrations. Execute PostgreSQL 16 constraints, concurrency, replay, encryption and migration tests in section 7.3. H01 remains DRAFT until the authorized lead explicitly approves. No schema can be called perfect solely from Markdown.

## 9. Q-011 compatibility note (documentation revision 4; relational schema revision 3 unchanged)

The B15/E01 optional numeric parameter-synthesis fallback does not require a migration, new column, table or enum. Persist sanitized `ai_synthesized` origin and exact numeric candidate in existing `remediation_actions.args`/canonical digest and plan `safety_verdict`; the latter contains the required-approval reason. Bind to existing `twin_runs` plan/action/snapshot/revision/digest, outcome, assumptions and timestamps (section 8). Record tool and policy results in `agent_trajectories` and immutable `domain_events`; record the human decision in `approvals`, and execution/verification in existing actions and verifications. A PASS is invalidated by stale snapshot/version/args, and requires human approval even at L3. RISK/INCONCLUSIVE escalates without mutation. Persist no raw private inputs or arbitrary generated code. Use existing sanitized JSON fields and validation contracts, not untracked new schema objects. No change to the previously generated Neon DDL is required specifically for Q-011; SQL execution, Alembic compatibility and H01 review remain separate. The user considers the schema finalized; formal approval of this exact repository revision and runtime migration tests have not been independently verified here. The uploaded board's H01 check is for its own repository.
