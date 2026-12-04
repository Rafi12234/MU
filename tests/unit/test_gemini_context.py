import pytest

from app.adapters.reasoning.context import diff_value, safe_item
from app.adapters.reasoning.gemini import configured_keys


def test_key_list_order_dedup_and_legacy(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_API_KEYS", " test-a, test-b,test-a, ,test-c ")
    monkeypatch.setenv("GEMINI_API_KEY", "legacy")
    assert configured_keys() == ("test-a", "test-b", "test-c")
    monkeypatch.delenv("GEMINI_API_KEYS")
    assert configured_keys() == ("legacy",)


def test_projection_withholds_sensitive_values() -> None:
    assert diff_value("20") == "20"
    assert diff_value("private secret") == "[non-numeric value withheld]"
    assert not safe_item({"message": "person@example.com"})
    assert not safe_item({"message": "AQ." + "x" * 32})
