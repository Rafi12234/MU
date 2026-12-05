"""Default-off scheduler and configuration contract."""
import json
from pathlib import Path
from unittest.mock import patch

import pytest
from app.worker.anchor import configured_client, main


def test_anchor_default_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BLOCKCHAIN_ANCHOR_ENABLED", raising=False)
    with patch("app.worker.anchor.Database.from_env") as database:
        assert configured_client() is None
        main()
        database.assert_not_called()


def test_anchor_explicit_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    abi = tmp_path / "abi.json"
    key = tmp_path / "key"
    abi.write_text(json.dumps([{"type": "function", "name": "anchor"}]))
    key.write_text("test-only-placeholder")
    for name, value in {
        "BLOCKCHAIN_ANCHOR_ENABLED": "true", "BLOCKCHAIN_CHAIN_ID": "1337",
        "BLOCKCHAIN_RPC_URL": "https://example.invalid",
        "BLOCKCHAIN_ANCHOR_ADDRESS": "test-address",
        "BLOCKCHAIN_ANCHOR_ABI_FILE": str(abi), "BLOCKCHAIN_SIGNING_KEY_FILE": str(key),
    }.items():
        monkeypatch.setenv(name, value)
    with patch("app.worker.anchor.AnchorClient") as factory:
        assert configured_client() is factory.return_value
        factory.assert_called_once_with(
            "https://example.invalid", 1337, "test-address",
            [{"type": "function", "name": "anchor"}], "test-only-placeholder",
        )
