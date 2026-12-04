# ADR-005 — separate telemetry signals and degraded evidence

**Status:** Accepted.

**Context:** Metrics, logs and traces carry different evidence. Store outages, missing samples, partial traces and counters cannot safely be interpreted as zero failures.

**Decision:** Route OTLP metrics to Prometheus, logs to Loki and traces to Tempo. Normalize semantic labels and tail-sample traces. Grafana reads these stores. Bound live query windows, concurrency, counts and timeouts. Persist gaps and use run-scoped fixture evidence independently from live store availability. Observe platform health through self-metrics, worker heartbeat, queue state and alert rules. Retain advanced cumulative samples and their type without exporting them as gauges.

**Alternatives:** Single untyped log store, querying telemetry directly from Gemini, or assuming absent data means healthy. Rejected because they weaken correlation and failure isolation.

**Consequences:** More services to deploy and monitor. Collector spool remains memory-bounded and process-local; Collector restart tests do not establish durable replay after application restart. Remote replay of logs/traces and full cumulative counter evaluation remain incomplete. No inference of causal certainty from one signal alone.

**Evidence:** [Collector](../../infra/collector/otel-collector-config.yaml), [telemetry adapter](../../app/adapters/telemetry/), [observer](../../app/worker/observer.py), [T02](../implementation/T02.md), [T03](../implementation/T03.md).
