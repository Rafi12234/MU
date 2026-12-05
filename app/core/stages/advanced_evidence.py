"""Reset/gap-aware advanced fixture evidence; never treat counters as edge SLI."""
from __future__ import annotations

import itertools
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

from app.core.domain.models import MetricSeries


def deltas(series: MetricSeries) -> tuple[dict[datetime, int], int, int]:
    values: dict[datetime, int] = {}
    gaps = resets = 0
    for a, b in itertools.pairwise(sorted(series.samples, key=lambda x: x.timestamp)):
        if b.timestamp - a.timestamp != timedelta(minutes=1):
            gaps += 1
            continue
        if b.value < a.value:
            resets += 1
            gaps += 1
            continue
        if a.value < 0 or not float(a.value).is_integer() or not float(b.value).is_integer():
            gaps += 1
            continue
        values[b.timestamp] = int(b.value - a.value)
    return values, gaps, resets


def diagnostics(metrics: Sequence[MetricSeries], now: datetime) -> dict[str, Any]:
    """Final-hour source/destination correlation and final 5-minute latency bounds."""
    source: dict[tuple[str, str, str], dict[datetime, int]] = {}
    dest: dict[str, dict[datetime, int]] = {}
    hist: dict[tuple[str, str, str], dict[datetime, int]] = {}
    edge: dict[tuple[str, str, str], dict[datetime, int]] = {}
    duplicates: set[tuple[str, ...]] = set()
    gaps = resets = 0
    for series in metrics:
        labels = series.raw_labels
        name = series.metric_name
        if series.labels.get("mu_sample_type") != "counter" or name not in {
            "istio_requests_total", "istio_request_duration_milliseconds_bucket",
        }:
            continue
        reporter, dst = labels.get("reporter"), labels.get("destination_service")
        if not dst:
            continue
        values, missing, reset = deltas(series)
        gaps += missing
        resets += reset
        if name == "istio_request_duration_milliseconds_bucket":
            if reporter == "destination" and labels.get("route") and labels.get("le"):
                hkey = (dst, labels["route"], labels["le"])
                if hkey in hist:
                    duplicates.add(("hist", *hkey))
                else:
                    hist[hkey] = values
            continue
        if any(k in labels for k in ("pod", "route", "merchant", "merchant_id")):
            continue
        code, flag = labels.get("response_code", ""), labels.get("response_flags", "-")
        if reporter == "destination" and code.isdecimal():
            ekey = (dst, code, flag)
            if ekey in edge:
                duplicates.add(("edge", *ekey))
            else:
                edge[ekey] = values
        if reporter == "source" and code == "503" and labels.get("source_workload"):
            skey = (labels["source_workload"], dst, flag)
            if skey in source:
                duplicates.add(("source", *skey))
            else:
                source[skey] = values
        if reporter == "destination" and code == "503" and flag == "-":
            if dst in dest:
                duplicates.add(("dest", dst))
            else:
                dest[dst] = values
    start = now - timedelta(hours=1)
    signals: list[dict[str, Any]] = []
    for src, dst in sorted({(s, d) for s, d, _ in source}):
        if any(("source", src, dst, f) in duplicates for f in ("UO", "-")) or (
            "dest", dst,
        ) in duplicates:
            continue
        uo = source.get((src, dst, "UO"), {})
        src503 = source.get((src, dst, "-"), {})
        dst503 = dest.get(dst, {})
        overflow = sum(v for t, v in uo.items() if start < t <= now)
        common = {t for t in src503.keys() & dst503.keys() if start < t <= now}
        genuine = sum(min(src503[t], dst503[t]) for t in common)
        comparable = {t for t in uo.keys() & dst503.keys() if start < t <= now}
        source_only = sum(uo[t] for t in comparable if dst503[t] == 0)
        signals.append({"source": src, "destination": dst,
                        "source_overflow_503": overflow, "source_only_overflow_503": source_only,
                        "matched_genuine_503": genuine, "paired_minutes": len(common)})
    availability: list[dict[str, Any]] = []
    for service in sorted({key[0] for key in edge}):
        keys = [key for key in edge if key[0] == service]
        if any(("edge", *key) in duplicates for key in keys):
            continue
        if not any(key[1].startswith("2") for key in keys):
            continue
        aligned = set(edge[keys[0]])
        for key in keys[1:]:
            aligned.intersection_update(edge[key])
        for minutes in (5, 30, 60, 120, 360, 1440, 4320):
            window = {t for t in aligned if now-timedelta(minutes=minutes) < t <= now}
            total = sum(edge[key][t] for key in keys for t in window)
            failures = sum(edge[key][t] for key in keys if key[1].startswith("5")
                           for t in window)
            availability.append({"service": service, "minutes": minutes,
                                 "observed_total": total, "observed_5xx": failures,
                                 "covered_minutes": len(window),
                                 "ratio": failures / total if total else None,
                                 "eligibility_proven": False})
    latency: list[dict[str, Any]] = []
    for service, route in sorted({(s, r) for s, r, _ in hist}):
        for bound in ("300", "1000"):
            finite, infinite = (service, route, bound), (service, route, "+Inf")
            if (finite not in hist or infinite not in hist
                    or ("hist", *finite) in duplicates or ("hist", *infinite) in duplicates):
                continue
            common = {t for t in hist[finite].keys() & hist[infinite].keys()
                      if now-timedelta(minutes=5) < t <= now}
            valid = [t for t in common if 0 <= hist[finite][t] <= hist[infinite][t]]
            total = sum(hist[infinite][t] for t in valid)
            slow = sum(hist[infinite][t] - hist[finite][t] for t in valid)
            latency.append({"service": service, "route": route, "bound_ms": int(bound),
                            "total": total, "above_bound": slow, "covered_minutes": len(valid),
                            "slow_fraction": slow / total if total else None})
    return {"time_basis": "fixture_72h_counter_deltas", "signals": signals,
            "availability_observed": availability, "latency_observed": latency,
            "gap_intervals": gaps, "counter_resets": resets,
            "ambiguous_series": len(duplicates),
            "limitations": ["Reporter evidence is not causal proof.",
                            "Aggregate availability is not an eligible edge SLI.",
                            "Gaps and resets omitted, not treated as zero."]}


def advisory_signals(report: dict[str, Any], services: set[str]) -> dict[str, list[str]]:
    """Detect observed symptoms without assigning an eligible edge SLI or a cause."""
    result: dict[str, list[str]] = {}
    for signal in report["signals"]:
        service = signal["source"]
        if service not in services or signal["destination"] not in services:
            continue
        if signal["source_overflow_503"] > 0:
            result.setdefault(service, []).append("Observed source proxy overflow")
        if signal["matched_genuine_503"] > 0:
            result.setdefault(service, []).append("Matched source and destination 503 responses")
    for observation in report["latency_observed"]:
        service = observation["service"]
        if (service in services and observation["covered_minutes"] == 5
                and observation["total"] >= 100 and observation["slow_fraction"] is not None
                and observation["slow_fraction"] > 0.01):
            result.setdefault(service, []).append("Observed route latency tail above bound")
    return {service: sorted(set(reasons)) for service, reasons in result.items()}
