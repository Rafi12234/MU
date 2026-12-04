# CHA-BAGAN OPS AI — documentation
Status: design sources plus tested implementation foundations; full acceptance remains open. Target: fictional Kolapata Pay, AI Builders Hackathon 2026.

Start with [Full Implementation Pipeline](IMPLEMENTATION_PIPELINE.md) for the 39-step build order and parallel waves, and [Workflow](WORKFLOW.md) for the incident runtime sequence. The complete [Master Plan](MASTER_PLAN.md) preserves the official R1–R17 interpretation, scenario matrix A–R, design patterns, API boundaries and all five selected extensions. [Implementation Plan](IMPLEMENTATION_PLAN.md) maps ownership, dependencies and deliverables. [Gemini Integration](GEMINI_INTEGRATION.md) defines the selected initial AI provider. [Database Schema](DB_SCHEMA.md) is the detailed PostgreSQL design (H01 draft). [Acceptance](ACCEPTANCE.md) is the implementation and demo checklist.

Scope: exactly E01 Digital Twin (including default-off Q-011 bounded AI parameter synthesis), E02 Checkpoint/progressive remediation, E03 RL, E04 FL, E05 Blockchain/privacy. Telegram is an optional notify-only delivery adapter, not another innovation. No standalone multi-agent critic or GraphRAG. Mandatory core must work with every extension disabled. Use synthetic fixture data only; do not commit keys.

Source provenance: user-supplied 45-page CHA-BAGAN_OPS_AI_Clean.pdf and revision 2 five-innovation Master Plan and updated DB schema, consolidated with the user's Gemini selection. The official problem statement and rulebook remain authoritative; no claim of organizer approval. This repository initially contained only README.md; current evidence and known gaps are tracked in the release report.

**Revision 4:** Q-011 is incorporated from the supplied task board, under B15/E01 only. When an evidence-supported non-Git failure has no applicable predefined action, Gemini may propose bounded numeric values only for modeled and allowlisted knobs. Twin PASS requires exact human approval even L3; RISK/INCONCLUSIVE escalates to a developer. The schema stays revision 3 (no Q-011 DDL change), all 39 chunks and five innovations are retained. Source progress is a reference, not verified implementation in this repository.

## Implemented core architecture (R01)

See [actual C4 context/container diagrams and five ADRs](implementation/R01.md), [acceptance matrix scope](implementation/T02.md), and [chaos test scope](implementation/T03.md). These documents distinguish the current deployment from future design and outstanding acceptance gaps.

## R02 — technical and security assessment

See [technical documentation](TECHNICAL_DOCUMENTATION.md) and [security self-assessment](SECURITY_SELF_ASSESSMENT.md) for the verified R01 baseline, CI evidence, and outstanding core acceptance gate. The five extensions remain disabled. Later B15–T04 foundations and actual CI evidence are listed in the release report.

## Final wave (R03/H05)

[Release candidate and CI evidence](RELEASE_CANDIDATE.md), [clean-machine and demo runbook](DEMO_RUNBOOK.md), [human approval and freeze checklist](RELEASE_FREEZE.md). Telegram was initially excluded; the owner reopened notification scope. See [B18](implementation/B18_WIP.md). Final human approval remains pending.
