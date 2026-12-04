# B16 / Phase 33: offline learning foundation (partial acceptance)

Parent: merged B15 default-off foundation. Mandatory G5 and full B15 acceptance remain open.
This branch must not be labeled full X03/X04 acceptance. Both learning flags remain false;
no real data, production mutations, model promotion or active agent integration.

- E03: actual tabular Q update, legal action mask, verified-only rewards, independent
  human-adjudication requirement for observed transitions, bounded synthetic E01 environment
  with training/holdout seeds and fixed-ladder comparison. Training is offline and advisory.
- E04: three independently spawned scikit-learn SGDClassifier(log_loss) processes, each
  generating its own synthetic rows, receiving common arrays and returning only weights,
  sample counts and aggregate confusion matrices. Validated sample-weighted FedAvg,
  rejection of duplicate/missing/stale updates, bounds and shape checks, local holdouts and
  global confusion-derived accuracy/macro-F1. Candidate SHA-256 artifact helpers with
  tampering refusal; no automatic promotion.
- Local focused tests: 4 passed, 1 skipped (SimPy missing); Python compilation passed.
  The local sklearn version was 1.8.0, NumPy 2.3.5. Dedicated locked-dependency CI is added.
  Its results must be checked before merge.
- Limitations: subprocess protocol is not Flower networking or an OS security boundary;
  no claims of differential privacy or secure aggregation. Separate authenticated Flower
  deployments, private mounts, independently verified holdout and aggregation proof across
  actual rounds, authorized promotion/rollback, frozen agent adapter and UI evidence remain
  outstanding. The single synthetic RL mechanism is not full X03 coverage. No benchmark
  performance claim beyond recorded synthetic test outputs.
