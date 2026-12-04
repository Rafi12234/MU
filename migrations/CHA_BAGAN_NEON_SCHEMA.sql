-- CHA-BAGAN OPS AI | Neon PostgreSQL bootstrap | schema revision 3
-- Source: https://github.com/Rafi12234/MU/blob/main/docs/DB_SCHEMA.md
-- Run once on a NEW empty database/branch in Neon's SQL Editor as its owner.
-- No DROP statements. Existing table names cause an error and transaction rollback.
-- Includes P0, E01-E05, and optional notification storage; flags are application config.
-- SQL does not implement Gemini, AES encryption, FL, RL or blockchain clients.
-- SQL design choices: public schema; one generated public-ID sequence; global control
-- singleton; app-managed canonical hashing, event allocation, approval/lease checks.
-- Coordinate Alembic baseline with B02; do not run duplicate initial migrations.
BEGIN;
SET LOCAL search_path = public, pg_catalog;
SET LOCAL TIME ZONE 'UTC';

-- Durable allocator for generated public IDs. Do not reset on replay. Gaps allowed.
CREATE SEQUENCE public.mu_public_id_seq AS BIGINT START WITH 1;
CREATE FUNCTION public.mu_next_public_id(prefix TEXT) RETURNS TEXT
LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
DECLARE n TEXT;
BEGIN
    IF prefix IS NULL OR prefix !~ '^[A-Z][A-Z0-9_-]{0,15}$' THEN
        RAISE EXCEPTION 'Invalid public ID prefix';
    END IF;
    n := nextval('public.mu_public_id_seq'::regclass)::TEXT;
    RETURN prefix || '-' || lpad(n, greatest(3, length(n)), '0');
END;
$$;

CREATE TABLE services (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    owning_team TEXT NOT NULL,
    on_edge_path BOOLEAN NOT NULL DEFAULT false,
    control_plane_objects JSONB NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(control_plane_objects) = 'array'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE service_dependencies (
    id BIGSERIAL PRIMARY KEY,
    run_scope TEXT NOT NULL DEFAULT 'default',
    caller_service_id TEXT NOT NULL REFERENCES services(id),
    callee_service_id TEXT NOT NULL REFERENCES services(id),
    route_pattern TEXT,
    is_edge_critical BOOLEAN NOT NULL DEFAULT true
);

CREATE TABLE demo_actors (
    actor_id TEXT PRIMARY KEY,
    role TEXT NOT NULL,
    display_name TEXT NOT NULL,
    owned_teams JSONB NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(owned_teams) = 'array'),
    CHECK (role IN ('sre','platform_engineer','service_owner','engineering_manager','viewer','security_reviewer'))
);

CREATE TABLE slo_configs (
    id TEXT PRIMARY KEY,
    service TEXT UNIQUE NOT NULL REFERENCES services(id),
    objective NUMERIC(8,6) NOT NULL DEFAULT 0.999000,
    window_days INTEGER NOT NULL DEFAULT 30,
    exclusions JSONB NOT NULL,
    page_burn_rate NUMERIC(10,4) NOT NULL DEFAULT 14.4,
    page_windows JSONB NOT NULL,
    latency_target_ms INTEGER NOT NULL DEFAULT 500,
    low_traffic_min_requests INTEGER NOT NULL DEFAULT 100,
    strategy TEXT NOT NULL DEFAULT 'occurrences',
    config_version INTEGER NOT NULL DEFAULT 1,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (objective > 0 AND objective < 1),
    CHECK (window_days > 0),
    CHECK (page_burn_rate > 0),
    CHECK (latency_target_ms >= 0),
    CHECK (low_traffic_min_requests >= 0),
    CHECK (config_version > 0),
    CHECK (strategy IN ('occurrences','timeslices'))
);

CREATE TABLE fixture_runs (
    run_id TEXT PRIMARY KEY,
    scenario_code TEXT NOT NULL,
    adapter_mode TEXT NOT NULL,
    window_start TIMESTAMPTZ NOT NULL,
    window_end TIMESTAMPTZ NOT NULL,
    source_digest TEXT NOT NULL CHECK (source_digest ~ '^[0-9a-fA-F]{64}$'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (adapter_mode IN ('fixture','live')),
    CHECK (window_end >= window_start)
);

CREATE TABLE request_observations (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES fixture_runs(run_id),
    raw_req_id TEXT NOT NULL,
    request_identity TEXT,
    timestamp TIMESTAMPTZ NOT NULL,
    route TEXT NOT NULL,
    service TEXT NOT NULL,
    is_known_service BOOLEAN NOT NULL DEFAULT true,
    outcome TEXT NOT NULL,
    attempt_number INTEGER NOT NULL,
    is_canary BOOLEAN NOT NULL DEFAULT false,
    mesh_rejected BOOLEAN NOT NULL DEFAULT false,
    latency_ms INTEGER NOT NULL,
    merchant_id TEXT,
    CHECK (outcome IN ('success','error')),
    CHECK (attempt_number >= 1),
    CHECK (latency_ms >= 0),
    UNIQUE (run_id, raw_req_id)
);

CREATE TABLE metric_series (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES fixture_runs(run_id),
    name TEXT NOT NULL,
    labels JSONB NOT NULL DEFAULT '{}',
    window_start TIMESTAMPTZ NOT NULL,
    window_end TIMESTAMPTZ NOT NULL,
    value NUMERIC(20,6) NOT NULL,
    source_adapter TEXT NOT NULL DEFAULT 'fixture',
    CHECK (window_end >= window_start),
    CHECK (source_adapter IN ('fixture','prometheus')),
    CHECK (value NOT IN ('NaN'::numeric,'Infinity'::numeric,'-Infinity'::numeric))
);

CREATE TABLE log_lines (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES fixture_runs(run_id),
    timestamp TIMESTAMPTZ NOT NULL,
    service TEXT NOT NULL,
    level TEXT NOT NULL,
    message TEXT NOT NULL,
    restricted_cipher BYTEA,
    restricted_nonce BYTEA,
    restricted_key_id TEXT,
    trace_id TEXT,
    request_id TEXT,
    injection_flagged BOOLEAN NOT NULL DEFAULT false,
    CHECK ((restricted_cipher IS NULL AND restricted_nonce IS NULL AND restricted_key_id IS NULL) OR (restricted_cipher IS NOT NULL AND restricted_nonce IS NOT NULL AND restricted_key_id IS NOT NULL AND octet_length(restricted_nonce)=12 AND octet_length(restricted_cipher)>=16))
);

CREATE TABLE trace_spans (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES fixture_runs(run_id),
    trace_id TEXT NOT NULL,
    span_id TEXT NOT NULL,
    parent_span_id TEXT,
    service TEXT NOT NULL,
    span_kind TEXT NOT NULL,
    status_code INTEGER NOT NULL,
    response_flags TEXT,
    attributes JSONB NOT NULL DEFAULT '{}',
    started_at TIMESTAMPTZ,
    ended_at TIMESTAMPTZ,
    duration_ns BIGINT,
    CHECK (span_kind IN ('CLIENT','SERVER','INTERNAL')),
    CHECK (ended_at >= started_at),
    CHECK (duration_ns >= 0),
    UNIQUE (run_id, trace_id, span_id)
);

CREATE TABLE config_revisions (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES fixture_runs(run_id),
    external_id TEXT NOT NULL,
    source_type TEXT NOT NULL DEFAULT 'git',
    repository TEXT,
    path TEXT,
    object_kind TEXT NOT NULL,
    object_name TEXT NOT NULL,
    field TEXT NOT NULL,
    previous_value TEXT,
    current_value TEXT NOT NULL,
    commit_sha TEXT,
    author TEXT,
    merger TEXT,
    service_account TEXT,
    committed_at TIMESTAMPTZ,
    merged_at TIMESTAMPTZ,
    synced_at TIMESTAMPTZ,
    message TEXT NOT NULL,
    is_emergency BOOLEAN NOT NULL DEFAULT false,
    emergency_change_id TEXT,
    self_heal_enabled BOOLEAN NOT NULL DEFAULT false,
    controller_type TEXT,
    source_event_at TIMESTAMPTZ,
    effective_at TIMESTAMPTZ,
    source_actor TEXT,
    provenance JSONB NOT NULL DEFAULT '{}',
    CHECK (source_type IN ('git','gitops','k8s_audit','feature_flag')),
    CHECK (controller_type IN ('argocd','flux','none')),
    CHECK (source_type <> 'git' OR (repository IS NOT NULL AND path IS NOT NULL AND commit_sha IS NOT NULL AND author IS NOT NULL AND committed_at IS NOT NULL)),
    UNIQUE (run_id, source_type, external_id, object_kind, object_name, field)
);

CREATE TABLE incidents (
    id TEXT PRIMARY KEY,
    source_incident_id TEXT,
    run_id TEXT NULL REFERENCES fixture_runs(run_id),
    service_id TEXT NOT NULL,
    summary TEXT NOT NULL,
    severity TEXT NOT NULL,
    severity_reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'DETECTED',
    decision_state TEXT NOT NULL DEFAULT 'UNCONFIRMED',
    autonomy_level TEXT NOT NULL DEFAULT 'L1',
    kill_switch_active BOOLEAN NOT NULL DEFAULT false,
    attributed_cause JSONB,
    blast_radius JSONB NOT NULL DEFAULT '{}',
    error_budget_consumed NUMERIC(18,6) NOT NULL DEFAULT 0,
    error_budget_remaining NUMERIC(18,6) NOT NULL,
    parent_incident_id TEXT NULL REFERENCES incidents(id),
    version INTEGER NOT NULL DEFAULT 1,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (status IN ('DETECTED','ATTRIBUTING','ATTRIBUTED','NEEDS_REVIEW','PLANNING','AWAITING_APPROVAL','EXECUTING','VERIFYING','RESOLVED','ESCALATED')),
    CHECK (severity IN ('SEV-1','SEV-2','SEV-3','UNATTRIBUTED')),
    CHECK (decision_state IN ('UNCONFIRMED','CONFIRMED','OVERRIDDEN','DECLINED')),
    CHECK (autonomy_level IN ('L0','L1','L2','L3')),
    CHECK (version > 0),
    CHECK (error_budget_consumed >= 0),
    CHECK (parent_incident_id IS DISTINCT FROM id)
);

CREATE TABLE query_records (
    id TEXT PRIMARY KEY,
    incident_id TEXT NULL REFERENCES incidents(id),
    backend TEXT NOT NULL,
    query_text TEXT NOT NULL,
    scope JSONB NOT NULL,
    result_count INTEGER NOT NULL DEFAULT 0,
    result_ids JSONB NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(result_ids) = 'array'),
    gap_reason TEXT,
    executed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (backend IN ('prometheus','loki','tempo','fixture')),
    CHECK (result_count >= 0)
);

CREATE TABLE incident_observations (
    incident_id TEXT NOT NULL REFERENCES incidents(id),
    observation_kind TEXT NOT NULL,
    observation_id TEXT NOT NULL,
    linked_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (observation_kind IN ('request','metric','log','span','revision')),
    PRIMARY KEY (incident_id, observation_kind, observation_id)
);

CREATE TABLE attributions (
    id TEXT PRIMARY KEY,
    incident_id TEXT NOT NULL REFERENCES incidents(id),
    object_kind TEXT,
    object_name TEXT,
    field TEXT,
    previous_value TEXT,
    current_value TEXT,
    change_event TEXT,
    evidence_ids JSONB NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(evidence_ids) = 'array'),
    ruled_out JSONB NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(ruled_out) = 'array'),
    candidates JSONB NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(candidates) = 'array'),
    sources_searched JSONB NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(sources_searched) = 'array'),
    missing_evidence JSONB NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(missing_evidence) = 'array'),
    operator_question TEXT,
    actor TEXT NOT NULL,
    is_confirmed BOOLEAN NOT NULL DEFAULT false,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE remediation_plans (
    id TEXT PRIMARY KEY,
    incident_id TEXT NOT NULL REFERENCES incidents(id),
    ladder_level TEXT NOT NULL,
    approval_state TEXT NOT NULL DEFAULT 'PENDING',
    safety_verdict JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    proposal_version TEXT,
    policy_version TEXT,
    plan_digest TEXT CHECK (plan_digest ~ '^[0-9a-fA-F]{64}$'),
    CHECK (approval_state IN ('PENDING','APPROVED','EDITED','REJECTED','NOT_REQUIRED','ESCALATED')),
    UNIQUE (id, incident_id)
);

CREATE TABLE remediation_actions (
    id TEXT PRIMARY KEY,
    plan_id TEXT NOT NULL REFERENCES remediation_plans(id),
    incident_id TEXT NOT NULL REFERENCES incidents(id),
    ladder_level TEXT NOT NULL,
    action TEXT NOT NULL,
    target TEXT NOT NULL,
    args JSONB NOT NULL DEFAULT '{}',
    args_digest TEXT NOT NULL CHECK (args_digest ~ '^[0-9a-fA-F]{64}$'),
    idempotency_key TEXT UNIQUE NOT NULL,
    idempotency_class TEXT NOT NULL,
    reversibility TEXT NOT NULL,
    blast_radius JSONB NOT NULL,
    requires_approval BOOLEAN NOT NULL,
    precondition_version TEXT,
    execution_state TEXT NOT NULL DEFAULT 'PROPOSED',
    outcome_payload JSONB,
    external_op_ref TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    action_number INTEGER NOT NULL,
    dry_run_verdict TEXT,
    dry_run_ref TEXT,
    proposal_version TEXT,
    policy_version TEXT,
    CHECK (idempotency_class IN ('idempotent','non_idempotent','irreversible')),
    CHECK (execution_state IN ('PROPOSED','QUEUED','EXECUTED','REFUSED','FAILED','COMPENSATED')),
    CHECK (action_number > 0),
    UNIQUE (id, plan_id),
    UNIQUE (id, incident_id),
    UNIQUE (plan_id, action_number),
    FOREIGN KEY (plan_id, incident_id) REFERENCES remediation_plans(id, incident_id)
);

CREATE TABLE approvals (
    id TEXT PRIMARY KEY,
    plan_id TEXT NOT NULL REFERENCES remediation_plans(id),
    action_id TEXT NULL REFERENCES remediation_actions(id),
    args_digest TEXT NOT NULL CHECK (args_digest ~ '^[0-9a-fA-F]{64}$'),
    target_version TEXT,
    decision TEXT NOT NULL,
    approver_actor TEXT NOT NULL,
    approver_role TEXT NOT NULL,
    rationale TEXT NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    decided_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (decision IN ('approved','edited','rejected','escalated')),
    FOREIGN KEY (action_id, plan_id) REFERENCES remediation_actions(id, plan_id)
);

CREATE TABLE verifications (
    id TEXT PRIMARY KEY,
    incident_id TEXT NOT NULL REFERENCES incidents(id),
    cause_removed BOOLEAN,
    symptom_resolved BOOLEAN,
    hold_seconds INTEGER NOT NULL,
    coverage_pct NUMERIC(6,2) NOT NULL,
    before_sli NUMERIC(10,6),
    after_sli NUMERIC(10,6),
    metastable_storm BOOLEAN NOT NULL DEFAULT false,
    verified_by TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    action_id TEXT,
    evidence_ids JSONB NOT NULL DEFAULT '[]',
    evaluation_window_start TIMESTAMPTZ,
    evaluation_window_end TIMESTAMPTZ,
    hold_started_at TIMESTAMPTZ,
    hold_completed_at TIMESTAMPTZ,
    verification_status TEXT NOT NULL DEFAULT 'PENDING',
    CHECK (hold_seconds >= 0),
    CHECK (coverage_pct BETWEEN 0 AND 100),
    CHECK (before_sli BETWEEN 0 AND 1),
    CHECK (after_sli BETWEEN 0 AND 1),
    CHECK (evaluation_window_end >= evaluation_window_start),
    CHECK (hold_completed_at >= hold_started_at),
    CHECK (verification_status IN ('PENDING','VERIFIED','FAILED','INCONCLUSIVE')),
    CHECK (verification_status <> 'VERIFIED' OR (cause_removed IS TRUE AND symptom_resolved IS TRUE AND hold_started_at IS NOT NULL AND hold_completed_at IS NOT NULL AND hold_completed_at >= hold_started_at + hold_seconds * interval '1 second' AND coverage_pct > 0 AND jsonb_array_length(evidence_ids) > 0)),
    FOREIGN KEY (action_id, incident_id) REFERENCES remediation_actions(id, incident_id)
);

CREATE TABLE domain_events (
    audit_seq BIGINT UNIQUE NOT NULL,
    id TEXT PRIMARY KEY,
    stream_id TEXT NOT NULL,
    stream_seq INTEGER NOT NULL,
    entity_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    stage TEXT NOT NULL,
    actor TEXT NOT NULL,
    role TEXT NOT NULL,
    timestamp TIMESTAMPTZ NOT NULL DEFAULT now(),
    note TEXT NOT NULL,
    before_value JSONB,
    after_value JSONB,
    evidence_ids JSONB NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(evidence_ids) = 'array'),
    CHECK (audit_seq > 0),
    CHECK (stream_seq > 0),
    UNIQUE (stream_id, stream_seq),
    UNIQUE (id, audit_seq)
);

CREATE TABLE agent_trajectories (
    id BIGSERIAL PRIMARY KEY,
    incident_id TEXT NOT NULL REFERENCES incidents(id),
    step_number INTEGER NOT NULL,
    input_digest TEXT NOT NULL CHECK (input_digest ~ '^[0-9a-fA-F]{64}$'),
    reasoning_summary TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    tool_args JSONB NOT NULL,
    tool_result JSONB NOT NULL,
    guardrail_decisions JSONB NOT NULL,
    duration_ms INTEGER NOT NULL,
    token_count INTEGER NOT NULL DEFAULT 0,
    model_version TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    agent_run_id TEXT,
    tool_call_count INTEGER NOT NULL DEFAULT 0 CHECK (tool_call_count >= 0),
    CHECK (step_number > 0),
    CHECK (duration_ms >= 0),
    CHECK (token_count >= 0)
);

CREATE TABLE outbox_jobs (
    id TEXT PRIMARY KEY,
    dispatch_key TEXT UNIQUE NOT NULL,
    job_type TEXT NOT NULL,
    event_id TEXT NOT NULL REFERENCES domain_events(id),
    payload JSONB NOT NULL,
    state TEXT NOT NULL DEFAULT 'PENDING',
    lease_owner TEXT,
    lease_expires_at TIMESTAMPTZ,
    lease_token BIGINT NOT NULL DEFAULT 0,
    last_error TEXT,
    completed_at TIMESTAMPTZ,
    attempts INTEGER NOT NULL DEFAULT 0,
    available_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK (job_type IN ('execute_action','replay_otel','send_notification','anchor_batch','approval_receipt','register_model')),
    CHECK (state IN ('PENDING','LEASED','DONE','FAILED')),
    CHECK (lease_token >= 0),
    CHECK (attempts >= 0),
    CHECK ((state = 'LEASED' AND lease_owner IS NOT NULL AND lease_expires_at IS NOT NULL) OR (state <> 'LEASED' AND lease_owner IS NULL AND lease_expires_at IS NULL)),
    CHECK (state <> 'DONE' OR completed_at IS NOT NULL)
);

CREATE TABLE operator_corrections (
    id TEXT PRIMARY KEY,
    incident_id TEXT NOT NULL REFERENCES incidents(id),
    service_id TEXT NOT NULL,
    failure_mechanism TEXT NOT NULL,
    previous_claim JSONB NOT NULL,
    corrected_claim JSONB NOT NULL,
    rationale TEXT NOT NULL,
    actor TEXT NOT NULL,
    policy_version TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Remaining P0 tables and shared state.
CREATE TABLE slo_config_history (
    slo_id TEXT NOT NULL REFERENCES slo_configs(id),
    config_version INTEGER NOT NULL CHECK (config_version > 0),
    config_snapshot JSONB NOT NULL,
    changed_by TEXT NOT NULL,
    effective_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (slo_id, config_version)
);
CREATE TABLE audit_sequence_state (
    singleton_id SMALLINT PRIMARY KEY CHECK (singleton_id = 1),
    last_seq BIGINT NOT NULL CHECK (last_seq >= 0)
);
-- Allocate within the same transaction as events/projections/outbox; rollback rolls
-- back the counter. Caller locks its aggregate first, then this singleton, consistently.
CREATE FUNCTION mu_allocate_audit_range(event_count INTEGER) RETURNS BIGINT
LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
DECLARE first_seq BIGINT;
BEGIN
    IF event_count IS NULL OR event_count <= 0 THEN RAISE EXCEPTION 'Invalid event count'; END IF;
    UPDATE public.audit_sequence_state SET last_seq = last_seq + event_count
      WHERE singleton_id = 1 RETURNING last_seq - event_count + 1 INTO first_seq;
    IF NOT FOUND THEN RAISE EXCEPTION 'Audit sequence singleton missing'; END IF;
    RETURN first_seq;
END;
$$;
CREATE TABLE worker_heartbeats (
    worker_id TEXT PRIMARY KEY, last_seen_at TIMESTAMPTZ NOT NULL,
    queue_depth INTEGER NOT NULL CHECK (queue_depth >= 0),
    oldest_job_age_sec INTEGER NOT NULL CHECK (oldest_job_age_sec >= 0)
);
CREATE TABLE self_alerts (
    id TEXT PRIMARY KEY, alert_name TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('FIRING','CLEARED')),
    condition_detail TEXT NOT NULL, fired_at TIMESTAMPTZ NOT NULL, cleared_at TIMESTAMPTZ,
    CHECK (cleared_at >= fired_at),
    CHECK ((state = 'FIRING' AND cleared_at IS NULL) OR (state = 'CLEARED' AND cleared_at IS NOT NULL))
);
CREATE TABLE notifications (
    id TEXT PRIMARY KEY, event_id TEXT REFERENCES domain_events(id), kind TEXT NOT NULL,
    recipient_alias TEXT NOT NULL, dispatch_key TEXT UNIQUE NOT NULL, channel TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('PENDING','SENT','FAILED','BLOCKED')),
    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    payload_digest TEXT NOT NULL CHECK (payload_digest ~ '^[0-9a-fA-F]{64}$'),
    last_error TEXT, time_basis TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE security_events (
    id TEXT PRIMARY KEY, rule_id TEXT NOT NULL, actor TEXT NOT NULL, stage TEXT NOT NULL,
    destination_category TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK (outcome IN ('ALLOWED','DENIED','KEY_ERROR')),
    masked_detail TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE restricted_payloads (
    id TEXT PRIMARY KEY, entity_type TEXT NOT NULL, entity_id TEXT NOT NULL,
    field_name TEXT NOT NULL, schema_version INTEGER NOT NULL CHECK (schema_version > 0),
    ciphertext BYTEA NOT NULL CHECK (octet_length(ciphertext) >= 16),
    nonce BYTEA NOT NULL CHECK (octet_length(nonce)=12), key_id TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE(entity_type, entity_id, field_name, schema_version)
);
-- Revision 3 chooses the dedicated singleton projection option. Human command must
-- update this and append an event in one transaction; worker rechecks before writes.
CREATE TABLE global_agent_control (
    singleton_id SMALLINT PRIMARY KEY CHECK (singleton_id = 1),
    kill_switch_active BOOLEAN NOT NULL DEFAULT false,
    default_autonomy_level TEXT NOT NULL DEFAULT 'L1' CHECK (default_autonomy_level IN ('L0','L1','L2','L3')),
    version INTEGER NOT NULL DEFAULT 1 CHECK (version > 0),
    changed_by TEXT NOT NULL, reason TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- P1 E01 and E02
CREATE TABLE twin_runs (
    id TEXT PRIMARY KEY, incident_id TEXT NOT NULL REFERENCES incidents(id),
    plan_id TEXT NOT NULL, action_id TEXT,
    snapshot_id TEXT NOT NULL, target_revision TEXT NOT NULL,
    input_digest TEXT NOT NULL CHECK (input_digest ~ '^[0-9a-fA-F]{64}$'),
    candidate_args_digest TEXT NOT NULL CHECK (candidate_args_digest ~ '^[0-9a-fA-F]{64}$'),
    simulator_version TEXT NOT NULL, baseline_metrics JSONB NOT NULL, candidate_metrics JSONB NOT NULL,
    risk_result TEXT NOT NULL CHECK (risk_result IN ('PASS','RISK','INCONCLUSIVE')),
    assumptions JSONB NOT NULL, seeds JSONB NOT NULL, result_reason TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(), completed_at TIMESTAMPTZ NOT NULL,
    CHECK (completed_at >= created_at),
    FOREIGN KEY (plan_id, incident_id) REFERENCES remediation_plans(id, incident_id),
    FOREIGN KEY (action_id, plan_id) REFERENCES remediation_actions(id, plan_id)
);
CREATE TABLE checkpoints (
    id TEXT PRIMARY KEY, action_id TEXT NOT NULL REFERENCES remediation_actions(id),
    target_id TEXT NOT NULL, previous_revision TEXT NOT NULL, expected_after_revision TEXT NOT NULL,
    before_cipher BYTEA NOT NULL CHECK (octet_length(before_cipher)>=16),
    before_nonce BYTEA NOT NULL CHECK (octet_length(before_nonce)=12), key_id TEXT NOT NULL,
    diff_digest TEXT NOT NULL CHECK (diff_digest ~ '^[0-9a-fA-F]{64}$'), expires_at TIMESTAMPTZ NOT NULL
);
CREATE TABLE progress_steps (
    id TEXT PRIMARY KEY, checkpoint_id TEXT NOT NULL REFERENCES checkpoints(id),
    step_number INTEGER NOT NULL CHECK (step_number > 0), scope TEXT NOT NULL,
    args_digest TEXT NOT NULL CHECK (args_digest ~ '^[0-9a-fA-F]{64}$'), status TEXT NOT NULL,
    hold_seconds INTEGER NOT NULL DEFAULT 0 CHECK (hold_seconds >= 0),
    outcome JSONB, compensation_ref TEXT, UNIQUE(checkpoint_id, step_number)
);

-- E03/E04 learning metadata; actual model artifacts stay outside the DB.
CREATE TABLE model_versions (
    id TEXT PRIMARY KEY, family TEXT NOT NULL CHECK (family IN ('RL','FL')),
    version INTEGER NOT NULL CHECK (version > 0),
    sha256 TEXT NOT NULL CHECK (sha256 ~ '^[0-9a-fA-F]{64}$'),
    metrics_digest TEXT CHECK (metrics_digest ~ '^[0-9a-fA-F]{64}$'),
    artifact_path TEXT NOT NULL,
    feature_schema_digest TEXT NOT NULL CHECK (feature_schema_digest ~ '^[0-9a-fA-F]{64}$'),
    status TEXT NOT NULL CHECK (status IN ('CANDIDATE','APPROVED','FROZEN','RETIRED')),
    promotion_event_id TEXT UNIQUE REFERENCES domain_events(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE(family, version),
    CHECK (status NOT IN ('APPROVED','FROZEN') OR (promotion_event_id IS NOT NULL AND metrics_digest IS NOT NULL))
);
CREATE TABLE rl_transitions (
    id TEXT PRIMARY KEY, model_version_id TEXT REFERENCES model_versions(id),
    state_key TEXT NOT NULL, action_id TEXT NOT NULL REFERENCES remediation_actions(id),
    reward_components JSONB NOT NULL, next_state_key TEXT NOT NULL, terminal BOOLEAN NOT NULL,
    policy_version TEXT NOT NULL, verification_id TEXT NOT NULL REFERENCES verifications(id),
    ranking_before JSONB, ranking_after JSONB, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE(action_id, verification_id, policy_version)
);
CREATE TABLE model_evaluations (
    id TEXT PRIMARY KEY, model_version_id TEXT NOT NULL REFERENCES model_versions(id),
    evaluation_scope TEXT NOT NULL, client_alias TEXT, evaluation_kind TEXT NOT NULL,
    sample_count INTEGER NOT NULL CHECK (sample_count >= 0), metrics JSONB NOT NULL,
    evaluation_digest TEXT NOT NULL CHECK (evaluation_digest ~ '^[0-9a-fA-F]{64}$'),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE fl_training_runs (
    id TEXT PRIMARY KEY, initial_model_version_id TEXT REFERENCES model_versions(id),
    feature_schema_digest TEXT NOT NULL CHECK (feature_schema_digest ~ '^[0-9a-fA-F]{64}$'),
    expected_clients INTEGER NOT NULL DEFAULT 3 CHECK (expected_clients > 0),
    min_quorum INTEGER NOT NULL DEFAULT 3 CHECK (min_quorum > 0 AND min_quorum <= expected_clients),
    status TEXT NOT NULL CHECK (status IN ('PENDING','RUNNING','COMPLETED','FAILED')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(), completed_at TIMESTAMPTZ,
    CHECK (completed_at >= created_at)
);
CREATE TABLE fl_clients (
    id TEXT PRIMARY KEY, client_name TEXT UNIQUE NOT NULL, enabled BOOLEAN NOT NULL DEFAULT true,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE fl_rounds (
    round_id INTEGER GENERATED BY DEFAULT AS IDENTITY PRIMARY KEY,
    training_run_id TEXT NOT NULL REFERENCES fl_training_runs(id),
    round_number INTEGER NOT NULL CHECK (round_number > 0),
    status TEXT NOT NULL CHECK (status IN ('PENDING','COLLECTING','AGGREGATED','FAILED')),
    input_model_digest TEXT NOT NULL CHECK (input_model_digest ~ '^[0-9a-fA-F]{64}$'),
    global_accuracy NUMERIC CHECK (global_accuracy BETWEEN 0 AND 1),
    global_f1 NUMERIC CHECK (global_f1 BETWEEN 0 AND 1),
    participant_count INTEGER NOT NULL DEFAULT 0 CHECK (participant_count >= 0),
    artifact_sha256 TEXT CHECK (artifact_sha256 ~ '^[0-9a-fA-F]{64}$'),
    model_version_id TEXT REFERENCES model_versions(id), created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE(training_run_id, round_number),
    CHECK (status <> 'AGGREGATED' OR (artifact_sha256 IS NOT NULL AND participant_count > 0))
);
CREATE TABLE fl_client_metrics (
    id TEXT PRIMARY KEY, round_id INTEGER NOT NULL REFERENCES fl_rounds(round_id),
    client_id TEXT NOT NULL REFERENCES fl_clients(id), client_name TEXT NOT NULL,
    sample_count INTEGER NOT NULL CHECK (sample_count >= 0),
    evaluation_sample_count INTEGER NOT NULL CHECK (evaluation_sample_count >= 0),
    local_accuracy NUMERIC CHECK (local_accuracy BETWEEN 0 AND 1),
    local_f1 NUMERIC CHECK (local_f1 BETWEEN 0 AND 1), confusion_counts JSONB,
    evaluation_metrics JSONB NOT NULL, UNIQUE(round_id, client_id)
);
CREATE TABLE fl_client_updates (
    id TEXT PRIMARY KEY, round_id INTEGER NOT NULL REFERENCES fl_rounds(round_id),
    client_id TEXT NOT NULL REFERENCES fl_clients(id),
    update_digest TEXT NOT NULL CHECK (update_digest ~ '^[0-9a-fA-F]{64}$'),
    input_model_digest TEXT NOT NULL CHECK (input_model_digest ~ '^[0-9a-fA-F]{64}$'),
    schema_digest TEXT NOT NULL CHECK (schema_digest ~ '^[0-9a-fA-F]{64}$'),
    sample_count INTEGER NOT NULL CHECK (sample_count > 0),
    validation_status TEXT NOT NULL CHECK (validation_status IN ('ACCEPTED','REJECTED')),
    rejection_code TEXT, received_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE(round_id, client_id, update_digest)
);

-- E05 blockchain: no fabricated transaction receipts. Confirmed fields populated by worker.

CREATE TABLE audit_batches (
    batch_id TEXT PRIMARY KEY, schema_version INTEGER NOT NULL CHECK (schema_version > 0),
    first_seq BIGINT NOT NULL UNIQUE CHECK (first_seq > 0),
    last_seq BIGINT NOT NULL UNIQUE CHECK (last_seq >= first_seq),
    previous_batch_digest TEXT CHECK (previous_batch_digest ~ '^[0-9a-fA-F]{64}$'),
    batch_digest TEXT NOT NULL UNIQUE CHECK (batch_digest ~ '^[0-9a-fA-F]{64}$'),
    salt_cipher BYTEA NOT NULL CHECK (octet_length(salt_cipher)>=16),
    salt_nonce BYTEA NOT NULL CHECK (octet_length(salt_nonce)=12), key_id TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','ANCHORED','FAILED','MISMATCH')),
    tx_hash TEXT, block_number BIGINT CHECK (block_number >= 0),
    chain_id BIGINT NOT NULL CHECK (chain_id > 0), contract_address TEXT NOT NULL,
    confirmed_at TIMESTAMPTZ,
    verification_status TEXT CHECK (verification_status IN ('MATCH','MISMATCH','NOT_ANCHORED','UNAVAILABLE')),
    verified_at TIMESTAMPTZ, last_error TEXT,
    CHECK (status <> 'ANCHORED' OR (tx_hash IS NOT NULL AND block_number IS NOT NULL AND confirmed_at IS NOT NULL)),
    CHECK ((first_seq=1 AND previous_batch_digest IS NULL) OR (first_seq>1 AND previous_batch_digest IS NOT NULL)),
    EXCLUDE USING gist (int8range(first_seq, last_seq, '[]') WITH &&)
);
CREATE TABLE audit_batch_events (
    batch_id TEXT NOT NULL REFERENCES audit_batches(batch_id),
    event_id TEXT NOT NULL UNIQUE, audit_seq BIGINT NOT NULL UNIQUE,
    event_digest TEXT NOT NULL CHECK (event_digest ~ '^[0-9a-fA-F]{64}$'),
    PRIMARY KEY(batch_id, event_id),
    FOREIGN KEY(event_id, audit_seq) REFERENCES domain_events(id, audit_seq)
);
CREATE TABLE approval_receipts (
    receipt_id TEXT PRIMARY KEY, decision_event_id TEXT UNIQUE NOT NULL REFERENCES domain_events(id),
    approval_id TEXT UNIQUE REFERENCES approvals(id), kind_code SMALLINT NOT NULL CHECK (kind_code BETWEEN 1 AND 5),
    digest TEXT NOT NULL CHECK (digest ~ '^[0-9a-fA-F]{64}$'),
    salt_cipher BYTEA NOT NULL CHECK (octet_length(salt_cipher)>=16),
    salt_nonce BYTEA NOT NULL CHECK (octet_length(salt_nonce)=12), key_id TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','ANCHORED','FAILED','MISMATCH')),
    tx_hash TEXT, block_number BIGINT CHECK (block_number >= 0),
    chain_id BIGINT NOT NULL CHECK (chain_id > 0), contract_address TEXT NOT NULL,
    confirmed_at TIMESTAMPTZ,
    verification_status TEXT CHECK (verification_status IN ('MATCH','MISMATCH','NOT_ANCHORED','UNAVAILABLE')),
    verified_at TIMESTAMPTZ, last_error TEXT,
    CHECK (status <> 'ANCHORED' OR (tx_hash IS NOT NULL AND block_number IS NOT NULL AND confirmed_at IS NOT NULL)),
    CHECK ((kind_code BETWEEN 1 AND 3 AND approval_id IS NOT NULL) OR (kind_code IN (4,5) AND approval_id IS NULL))
);
CREATE TABLE model_registry_entries (
    model_id TEXT PRIMARY KEY, model_version_id TEXT UNIQUE NOT NULL REFERENCES model_versions(id),
    family_code SMALLINT NOT NULL CHECK (family_code IN (1,2)), version INTEGER NOT NULL CHECK (version > 0),
    artifact_digest TEXT NOT NULL CHECK (artifact_digest ~ '^[0-9a-fA-F]{64}$'),
    metrics_digest TEXT NOT NULL CHECK (metrics_digest ~ '^[0-9a-fA-F]{64}$'),
    promotion_receipt_id TEXT UNIQUE NOT NULL REFERENCES approval_receipts(receipt_id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING','ANCHORED','FAILED','MISMATCH')),
    tx_hash TEXT, block_number BIGINT CHECK (block_number >= 0),
    chain_id BIGINT NOT NULL CHECK (chain_id > 0), contract_address TEXT NOT NULL,
    confirmed_at TIMESTAMPTZ,
    verification_status TEXT CHECK (verification_status IN ('MATCH','MISMATCH','NOT_ANCHORED','UNAVAILABLE')),
    verified_at TIMESTAMPTZ, last_error TEXT,
    CHECK (status <> 'ANCHORED' OR (tx_hash IS NOT NULL AND block_number IS NOT NULL AND confirmed_at IS NOT NULL))
);

-- Query and integrity indexes (no duplicate PK/unique indexes).
CREATE UNIQUE INDEX service_dependencies_scope_uq ON service_dependencies (run_scope, caller_service_id, callee_service_id, COALESCE(route_pattern, ''));
CREATE UNIQUE INDEX incidents_source_run_uq ON incidents (run_id, source_incident_id) WHERE run_id IS NOT NULL AND source_incident_id IS NOT NULL;
CREATE UNIQUE INDEX fl_accepted_client_uq ON fl_client_updates (round_id, client_id) WHERE validation_status='ACCEPTED';
CREATE INDEX request_observations_scope_idx ON request_observations(run_id, service, timestamp);
CREATE INDEX metric_series_scope_idx ON metric_series(run_id, name, window_start);
CREATE INDEX metric_series_labels_idx ON metric_series USING gin(labels);
CREATE INDEX log_lines_trace_idx ON log_lines(trace_id);
CREATE INDEX log_lines_scope_idx ON log_lines(run_id, service, timestamp);
CREATE INDEX trace_spans_trace_idx ON trace_spans(trace_id);
CREATE INDEX config_revisions_scope_idx ON config_revisions(run_id, object_kind, object_name, synced_at);
CREATE INDEX incidents_run_idx ON incidents(run_id, created_at);
CREATE INDEX incidents_status_idx ON incidents(status, updated_at);
CREATE INDEX incidents_service_idx ON incidents(service_id, created_at);
CREATE INDEX query_records_incident_idx ON query_records(incident_id, executed_at);
CREATE INDEX attributions_incident_idx ON attributions(incident_id, created_at);
CREATE INDEX remediation_plans_incident_idx ON remediation_plans(incident_id, created_at);
CREATE INDEX remediation_actions_incident_idx ON remediation_actions(incident_id, execution_state);
CREATE INDEX approvals_plan_idx ON approvals(plan_id, decided_at);
CREATE INDEX approvals_action_idx ON approvals(action_id, decided_at);
CREATE INDEX verifications_incident_idx ON verifications(incident_id, created_at);
CREATE INDEX domain_events_entity_idx ON domain_events(entity_id, audit_seq);
CREATE INDEX agent_trajectories_incident_idx ON agent_trajectories(incident_id, step_number);
CREATE INDEX operator_corrections_lookup_idx ON operator_corrections(service_id, failure_mechanism, created_at);
CREATE INDEX notifications_state_idx ON notifications(state, created_at);
CREATE INDEX outbox_pending_idx ON outbox_jobs(available_at, id) WHERE state='PENDING';
CREATE INDEX outbox_lease_idx ON outbox_jobs(lease_expires_at, id) WHERE state='LEASED';
CREATE INDEX audit_batches_status_idx ON audit_batches(status, first_seq);
CREATE INDEX approval_receipts_status_idx ON approval_receipts(status, created_at);
CREATE INDEX model_registry_status_idx ON model_registry_entries(status, created_at);
CREATE INDEX outbox_event_idx ON outbox_jobs(event_id);
CREATE INDEX notifications_event_idx ON notifications(event_id);
CREATE INDEX twin_runs_incident_idx ON twin_runs(incident_id);
CREATE INDEX checkpoints_action_idx ON checkpoints(action_id);
CREATE INDEX rl_transitions_verification_idx ON rl_transitions(verification_id);
CREATE INDEX model_evaluations_model_idx ON model_evaluations(model_version_id);
CREATE INDEX fl_client_metrics_client_idx ON fl_client_metrics(client_id);
CREATE INDEX fl_client_updates_client_idx ON fl_client_updates(client_id);

-- Immutable audit content. A privileged DB owner can change DDL; configure a
-- separate least-privilege runtime role before deploying. These triggers are
-- defense in depth, not a replacement for separate ownership and chain verification.
CREATE FUNCTION mu_reject_history_mutation() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
BEGIN
    RAISE EXCEPTION 'Append-only table %: % is not allowed', TG_TABLE_NAME, TG_OP;
END;
$$;
CREATE TRIGGER domain_events_append_only BEFORE UPDATE OR DELETE OR TRUNCATE ON domain_events FOR EACH STATEMENT EXECUTE FUNCTION mu_reject_history_mutation();
CREATE TRIGGER approvals_append_only BEFORE UPDATE OR DELETE OR TRUNCATE ON approvals FOR EACH STATEMENT EXECUTE FUNCTION mu_reject_history_mutation();
CREATE TRIGGER slo_history_append_only BEFORE UPDATE OR DELETE OR TRUNCATE ON slo_config_history FOR EACH STATEMENT EXECUTE FUNCTION mu_reject_history_mutation();
CREATE TRIGGER audit_membership_append_only BEFORE UPDATE OR DELETE OR TRUNCATE ON audit_batch_events FOR EACH STATEMENT EXECUTE FUNCTION mu_reject_history_mutation();
CREATE FUNCTION mu_guard_receipt_content() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, public AS $$
BEGIN
    IF (to_jsonb(NEW) - ARRAY['status','tx_hash','block_number','confirmed_at','verification_status','verified_at','last_error'])
       IS DISTINCT FROM
       (to_jsonb(OLD) - ARRAY['status','tx_hash','block_number','confirmed_at','verification_status','verified_at','last_error']) THEN
        RAISE EXCEPTION 'Immutable receipt content: %', TG_TABLE_NAME;
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER audit_batches_content BEFORE UPDATE ON audit_batches FOR EACH ROW EXECUTE FUNCTION mu_guard_receipt_content();
CREATE TRIGGER approval_receipts_content BEFORE UPDATE ON approval_receipts FOR EACH ROW EXECUTE FUNCTION mu_guard_receipt_content();
CREATE TRIGGER model_registry_content BEFORE UPDATE ON model_registry_entries FOR EACH ROW EXECUTE FUNCTION mu_guard_receipt_content();
CREATE TRIGGER audit_batches_no_delete BEFORE DELETE OR TRUNCATE ON audit_batches FOR EACH STATEMENT EXECUTE FUNCTION mu_reject_history_mutation();
CREATE TRIGGER approval_receipts_no_delete BEFORE DELETE OR TRUNCATE ON approval_receipts FOR EACH STATEMENT EXECUTE FUNCTION mu_reject_history_mutation();
CREATE TRIGGER model_registry_no_delete BEFORE DELETE OR TRUNCATE ON model_registry_entries FOR EACH STATEMENT EXECUTE FUNCTION mu_reject_history_mutation();

-- Seed only documented synthetic reference data. No incident, approval, chain,
-- model, or telemetry result is fabricated. Re-running these INSERTs is safe.
INSERT INTO audit_sequence_state(singleton_id,last_seq) VALUES (1,0) ON CONFLICT DO NOTHING;
INSERT INTO global_agent_control(singleton_id,changed_by,reason) VALUES (1,'bootstrap','Initial L1 default') ON CONFLICT DO NOTHING;
INSERT INTO services(id,name,owning_team,on_edge_path,control_plane_objects) VALUES
 ('gateway-edge','Edge gateway','TEAM-PLATFORM',true,'[]'),
 ('payments-api','Payments API','TEAM-PAYMENTS',true,'["Deployment/payments-api","Rollout/payments-api","VirtualService/payments-to-ledger"]'),
 ('ledger-service','Ledger core','TEAM-LEDGER',true,'["DestinationRule/ledger-service","DestinationRule/ledger-service-canary","Service/ledger-service"]'),
 ('kyc-service','Identity and KYC','TEAM-RISK',true,'[]'),
 ('fx-rates-service','FX rates','TEAM-PLATFORM',true,'["DestinationRule/fx-rates-service"]'),
 ('fx-rates-cache','FX rates cache','TEAM-PLATFORM',false,'["DestinationRule/fx-rates-cache"]'),
 ('settlement-service','Settlement','TEAM-SETTLEMENT',false,'[]'),
 ('notification-service','Notifications','TEAM-PLATFORM',false,'[]')
ON CONFLICT (id) DO NOTHING;
INSERT INTO service_dependencies(caller_service_id,callee_service_id,is_edge_critical) VALUES
 ('gateway-edge','payments-api',true), ('payments-api','ledger-service',true),
 ('payments-api','kyc-service',true), ('payments-api','fx-rates-service',true)
ON CONFLICT DO NOTHING;
INSERT INTO demo_actors(actor_id,role,display_name,owned_teams) VALUES
 ('sre-demo','sre','On-call SRE','[]'),
 ('platform-demo','platform_engineer','Platform engineer','["TEAM-PLATFORM"]'),
 ('service-owner-demo','service_owner','Service owner','["TEAM-PAYMENTS"]'),
 ('manager-demo','engineering_manager','Engineering manager','[]'),
 ('viewer-demo','viewer','Viewer','[]'),
 ('security-demo','security_reviewer','Security reviewer','[]')
ON CONFLICT (actor_id) DO NOTHING;
-- JSON page_windows shape is an explicit implementation choice; match API DTO.
INSERT INTO slo_configs(id,service,exclusions,page_windows)
SELECT 'SLO-'||id,id,
 '{"exclude_canary":true,"exclude_mesh_rejected":true,"exclude_retries":true}'::jsonb,
 '[{"tier":1,"long_minutes":60,"short_minutes":5,"threshold":14.4},{"tier":2,"long_minutes":360,"short_minutes":30,"threshold":6},{"tier":3,"long_minutes":1440,"short_minutes":120,"threshold":3},{"tier":4,"long_minutes":4320,"short_minutes":360,"threshold":1}]'::jsonb
FROM services WHERE on_edge_path ON CONFLICT (service) DO NOTHING;
INSERT INTO slo_config_history(slo_id,config_version,config_snapshot,changed_by)
SELECT id,config_version,to_jsonb(s),'bootstrap' FROM slo_configs s
ON CONFLICT DO NOTHING;
-- FL client aliases are proposed seed identities, not trained models.
INSERT INTO fl_clients(id,client_name) VALUES
 ('FL-PAYMENTS','Payments'), ('FL-LEDGER','Ledger'), ('FL-RISK','Risk')
ON CONFLICT DO NOTHING;

-- Example allocation workflow: BEGIN; lock aggregate; SELECT mu_allocate_audit_range(1);
-- INSERT domain_events using that sequence; update projection and insert outbox; COMMIT.
-- Never reserve audit range in a separate transaction. Application verifies all IDs,
-- exact approval/digest/expiry, scoped evidence, SLO version, global controls,
-- FL quorum/accepted update set, model promotion receipt and chain readback.
-- Use AES-256-GCM in the application before insertion; no keys stored in this SQL.
COMMIT;

-- Read-only post-install verification: expected 45 tables in a fresh public schema.
SELECT count(*) AS public_table_count FROM information_schema.tables
 WHERE table_schema='public' AND table_type='BASE TABLE';
SELECT 'services' AS seed_table,count(*) AS rows FROM public.services
UNION ALL SELECT 'service_dependencies',count(*) FROM public.service_dependencies
UNION ALL SELECT 'demo_actors',count(*) FROM public.demo_actors
UNION ALL SELECT 'slo_configs',count(*) FROM public.slo_configs
UNION ALL SELECT 'slo_config_history',count(*) FROM public.slo_config_history
UNION ALL SELECT 'fl_clients',count(*) FROM public.fl_clients;
