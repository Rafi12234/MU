"""Offline Telegram contract tests; no credentials or real network needed."""
from __future__ import annotations

import json

import httpx
import pytest
from app.adapters.notifications.message import build_message
from app.adapters.notifications.telegram import TelegramNotifier, chat_for_alias
from app.extension_flags import telegram_enabled

# Synthetic syntax-only credential, never valid on the actual Bot API.
FAKE_TOKEN = "123456789:" + "x" * 35


def incident() -> dict:
    return {"id": "INC-test", "service_id": "payments-api", "severity": "SEV-2",
            "status": "AWAITING_APPROVAL", "decision_state": "CONFIRMED",
            "error_budget_remaining": 0.1, "attributed_cause": {
                "object_kind": "DestinationRule", "object_name": "ledger",
                "field": "maxConnections", "previous_value": "200", "current_value": "20",
            }}


def action() -> dict:
    return {"id": "ACT-test", "action": "roll_back", "target": "DestinationRule/ledger",
            "args": {"field": "maxConnections", "previous_value": "200"},
            "execution_state": "PROPOSED", "dry_run_verdict": None, "requires_approval": True}


def test_typed_report_and_verified_hold() -> None:
    report = {"risk_result": "RISK", "assumptions": [],
              "baseline_metrics": {"per_seed": [{"error_rate": .2, "p99_seconds": 1.2}]},
              "candidate_metrics": {"per_seed": [{"error_rate": .3, "p99_seconds": 1.5}]}}
    message = build_message("twin_report_recorded", "event", incident(), action=action(),
                            report=report, counts=(100, 20), basis="fixture_replay")
    assert "20/100 (20.00%)" in message
    assert "Restore maxConnections to 200" in message
    assert "Digital Twin: RISK" in message and "30.00%" in message
    assert "Synthetic fixture data" in message and "Human approval required" in message
    assert "Verified action scope" not in message
    assert "Recovery NOT verified" in build_message("recovery_verified", "event", incident())
    verification = {"verification_status": "VERIFIED", "cause_removed": True,
                    "symptom_resolved": True, "hold_seconds": 120, "coverage_pct": 100}
    message = build_message("recovery_verified", "event", incident(), verification=verification)
    assert "Verified action scope" in message and "coverage 100.00%" in message


def test_dlp_and_untrusted_content() -> None:
    row = incident()
    row["summary"] = "<script>bad</script>"
    row["attributed_cause"]["previous_value"] = "secret phrase"
    result = build_message("cause_attributed", "event", row)
    assert "secret phrase" not in result and "<script>" not in result
    row["service_id"] = FAKE_TOKEN
    with pytest.raises(ValueError):
        build_message("cause_attributed", "event", row)
    row["service_id"] = "4111111111111111"
    with pytest.raises(ValueError):
        build_message("incident_detected", "event", row)


def test_transport_rate_limit_and_refusal() -> None:
    sent = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "api.telegram.org"
        assert request.url.path.endswith("/sendMessage")
        sent.append(json.loads(request.content))
        if len(sent) == 1:
            return httpx.Response(429, json={"parameters": {"retry_after": 37}})
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        bot = TelegramNotifier(FAKE_TOKEN, client)
        assert bot.send("123", FAKE_TOKEN).state == "BLOCKED"
        assert bot.send("bad-alias", "test").state == "BLOCKED"
        result = bot.send("123", "test")
        assert result.state == "RETRY" and result.retry_after == 37
        assert bot.send("123", "test", silent=True).state == "SENT"
        assert sent[-1]["disable_notification"] is True
        assert len(sent) == 2


def test_flag_and_team_routing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_ENABLED", "false")
    assert not telegram_enabled()
    monkeypatch.setenv("TELEGRAM_ENABLED", "true")
    assert telegram_enabled()
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "123")
    monkeypatch.setenv("TELEGRAM_CHAT_ID_LEDGER", "456")
    monkeypatch.setenv("TELEGRAM_CHAT_ID_PAYMENTS", "")
    assert chat_for_alias("TEAM-LEDGER") == "456"
    assert chat_for_alias("TEAM-PAYMENTS") == "123"
    assert chat_for_alias("unknown") == ""


def test_timeout_does_not_echo_credential() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("private URL " + str(request.url), request=request)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = TelegramNotifier(FAKE_TOKEN, client).send("123", "test")
    assert result.state == "RETRY"
    assert result.error == "delivery_unconfirmed"


def test_health_fire_clear_and_no_unverified_success() -> None:
    for state in ("FIRING", "CLEARED"):
        message = build_message(
            "guardrail_triggered", "event", None, self_alert=("MuWorkerStall", state),
        )
        assert f"MuWorkerStall - {state}" in message
    with pytest.raises(ValueError):
        build_message("guardrail_triggered", "event", None, self_alert=("untrusted", "FIRING"))
