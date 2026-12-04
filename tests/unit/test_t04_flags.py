from pathlib import Path

import pytest
from app.adapters.storage.privacy_sanitizer import Denied, sanitize_for_purpose
from app.core.domain.enums import Role
from app.extension_flags import B15Flags, load_b15_flags, offline_feature_flags


def test_default_off_and_privacy_remains_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EXTENSIONS_CONFIG_PATH", "config/extensions.yaml")
    assert load_b15_flags() == B15Flags()
    assert not any(offline_feature_flags().values())
    denied = sanitize_for_purpose({"metrics": {"token": "synthetic"}}, Role.SRE,
                                  "hosted_llm", "disabled extension regression")
    assert isinstance(denied, Denied)


def test_malformed_flags_do_not_activate(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    path = tmp_path / "extensions.yaml"
    monkeypatch.setenv("EXTENSIONS_CONFIG_PATH", str(path))
    path.write_text('extensions: {rl: "true", federation: 1, blockchain_anchors: null}')
    assert not any(offline_feature_flags().values())
    path.write_text("extensions: {rl: true}")
    assert offline_feature_flags()["rl"] is True
    assert not offline_feature_flags()["federation"]
    path.write_text("extensions: [")
    assert not any(offline_feature_flags().values())
