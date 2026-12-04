# B17 / Phase 34 — integrity foundation (partial acceptance)

Builds on merged default-off B15 and B16. G5, full X03/X04, and human model promotion
remain open. All blockchain flags remain false. PostgreSQL remains authoritative.

- Append-only Solidity 0.8.26 contracts: AuditAnchor, ApprovalReceipt, ModelRegistry.
  Writer-only, reject duplicate/zero records, contiguous audit sequence, registry
  requires a kind-5 promotion receipt and unique family/version. No business logic.
- Salted SHA-256 commitments of exact canonical off-chain audit records, with strict
  sequence validation, opaque batch identifiers and tamper/missing/unavailable distinction.
  The external payload is digest, opaque identifier and sequence only.
- PostgreSQL batch preparation in existing revision-3 tables: encrypted random salt,
  transactionally saved membership, lock-serialized range allocation, pending status.
  Stored records are recomputed before use, chain address and ID are trusted configuration.
- Optional Web3 client checks configured chain and writer, submits only anchor data,
  reconciles a matching existing receipt and checks readback.
- Tests cover canonical commitments, deletion/tampering, AES-GCM and DLP. No actual
  four-validator Besu deployment or compiled/verified contract receipt is claimed.
  Live asynchronous worker/outbox hookup, transactional decision receipts, role-controlled
  proof display and model promotion/registry integration remain outstanding.
- No hosted DB or chain mutation, no generated keys committed, no feature enabled.
  G5 and X05 remain open. This is not production security or distributed-chain proof.

An explicitly invoked independent batch worker commits pending state before RPC, serializes the signer with a separate session lock, and retains pending state on transport loss. The isolated PostgreSQL test uses a fake chain transport that loses a response after recording a receipt; it asserts core audit continues and retry reconciles one effect. No real network outage or chain receipt is claimed. The dedicated CI also compiles the three contracts with pinned solc 0.8.26; output is uploaded as a CI artifact, not a frozen deployed ABI.

The dedicated CI additionally attempts an ephemeral four-node Besu 24.12.0 QBFT smoke using generated validator keys and synthetic funded accounts; tests actual anchor readback, duplicate reconciliation, tamper refusal, unauthorized/zero/duplicate transactions, approval/closure and synthetic registry contract records. No real approved model is registered. Actual distributed receipt evidence is pending execution; no real-chain outage claim. Runtime worker is opt-in and not yet wired to an application scheduler.
