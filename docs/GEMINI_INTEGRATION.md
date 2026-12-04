# Gemini API — initial AI reasoning provider (Lane B / B08)
Status: selected provider; implementation and account/model availability not tested.

## Design
Use Google's Gemini API via the official Python google-genai SDK behind the existing Reasoning port. Pin a tested SDK version and model ID after a real smoke test with the team's API account. Do not hard-code a model name that may be unavailable. Configure REASONING_ADAPTER=gemini, GEMINI_MODEL=<tested supported model>, GEMINI_API_KEY=<secret injected at runtime>. Never put credentials in Git, the browser, prompts or logs. Use a separate deterministic rules adapter and a fault-replay adapter for tests/outages. This is an operational agent, not a chatbot.

Gemini receives a bounded, sanitized incident context: scope, SLI and coverage, evidence references, selected metric/log/trace summaries, exact permitted configuration diffs, candidates, known IDs, prior validated corrections and allowed tool definitions. Raw private data and untrusted instruction text must not become system instructions. Deny unapproved egress, enforce TLS verification, and use an explicit destination allowlist.

## Agent cycle
1. Build context from Lane A measurements and Lane C evidence.
2. Request a typed tool proposal or structured attribution/plan from Gemini. Use SDK-supported structured output/function calls and application-controlled dispatch; no automatic unvalidated function execution.
3. Validate tool name and argument schema, scope, existing evidence and entity IDs, authorization, time/token/call budget, and repeat digest. Reject malformed or invented content. Execute only permitted read tools or approved commands through application ports.
4. Return sanitized result or gap to the next model step; record concise explanation, timing, usage, model version and guardrail decisions.
5. Stop on supported cause and plan, NEEDS_REVIEW, policy refusal, outage, repeated plan or exhausted budget. Never expose private chain-of-thought; store concise reasoning summaries and tool trace.

## Typed interface
Reasoning.step(context, allowed_tools, remaining_budget) -> ValidatedProposal. Model output is untrusted until application validation. Proposal includes kind (tool call, attribution, plan or review), exact identifiers, evidence_ids, ruled_out alternatives, missing_evidence, action/target/args where applicable, and explanation. No invented calibrated probability. Evidence links need real metric/log/trace sources; non-mesh dependency may be attributed explicitly with evidence and no fabricated Git diff.

Allowed tools include query_metrics, query_logs, get_trace, list_changes, propose_attribution, propose_plan and gated open_revert_pr. Only the application policy/state machine/worker can authorize side effects. Dry-run, idempotency, exact approval, version, safety and kill-switch checks remain outside the model. No shell, direct DB mutation, direct blockchain write or unrestricted Git credentials.

## Failure behavior and verification
Bound SDK timeouts, retries and circuit breaker within the overall R16 budget. On provider outage/rate limit, retain original incident, show degraded state, run deterministic fallback where supported or request review. Never report rules fallback as Gemini success. Test successful schema output, malformed JSON, unknown evidence, injection in logs and commits, forbidden tool, repeated plan, timeout, fallback and kill switch. Capture one real sanitized Gemini call and recorded trajectory before claiming integration works. E03/E04 use separate small learned models, not training or modifying Gemini weights.

Official SDK/API reference: https://ai.google.dev/gemini-api/docs and https://ai.google.dev/gemini-api/docs/get-started . Exact provider model, quota and SDK version remain deployment-time smoke-test decisions.

## B15/E01 — Q-011 bounded numeric fallback (revision 4)

Default off: `extensions.twin.enabled` and `extensions.twin.ai_parameter_synthesis` must both be true. Only use after evidence supports a non-Git/non-developer failure and the ordinary ladder has no applicable predefined remedy or supported rollback. Do not treat absent Git evidence alone as proof; ask for review if attribution is uncertain. B08 passes a sanitized exact scope, snapshot/revision, supported numeric knob IDs, type/unit/ranges and constraints, evidence IDs and remaining budget to Gemini. Output is a structured proposal (target, field, numeric candidate, rationale, evidence IDs, expected revision); application validation sets `ai_synthesized` origin, never trusts a model's PASS. B05 checks the existing R16 gates, knob allowlist and finite numeric bounds. Reject arbitrary code, free-form commands, unknown IDs and unsupported parameters. The read-only `simulate_plan(plan_id, snapshot_id)` tool is registered only when E01 is enabled; it runs the actual SimPy model via B15. A candidate PASS is routed to mandatory human approval even under L3, using exact args/version/report binding; a changed diff requires a new simulation and approval. RISK/INCONCLUSIVE stops this branch and escalates to a human developer. Invalid, unavailable or exhausted paths fail closed. No repeated speculative tuning after a failed report, no auto-execution, no new write tool. The existing safe command adapter handles any authorized change, then observed verification and human closure. No additional database tables; retain sanitized proposal/trajectory/event and twin report. See MASTER_PLAN.md E01-Q011 and ACCEPTANCE.md X01-Q011. This is not training Gemini or adding a sixth innovation.
