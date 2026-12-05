"""Platform telemetry has bounded operation names and no sensitive dynamic fields."""
import json
from pathlib import Path

import pytest
from app.adapters.telemetry.durable_spool import DurableSpool
from app.adapters.telemetry.self_trace import stage


def test_nested_span_log_and_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "otel.db"
    monkeypatch.setenv("OTEL_REPLAY_SPOOL_PATH", str(path))
    monkeypatch.setenv("OTEL_SELF_ENABLED", "true")
    with stage("api.request"), pytest.raises(ValueError), stage("reasoning.llm"):
        raise ValueError("private test prompt")
    with stage("private-route-id"):
        pass
    spool = DurableSpool(path)
    records = []
    while (record := spool.claim()) is not None:
        records.append(record)
        assert spool.finish(record[0], record[3], True)
    assert len(records) == 4
    assert "private" not in json.dumps(records)
    spans = [r[2]["resourceSpans"][0]["scopeSpans"][0]["spans"][0]
             for r in records if r[1] == "traces"]
    by_name = {s["name"]: s for s in spans}
    parent, child = by_name["api.request"], by_name["reasoning.llm"]
    assert child["traceId"] == parent["traceId"]
    assert child["parentSpanId"] == parent["spanId"]
    assert child["status"]["code"] == "STATUS_CODE_ERROR"
