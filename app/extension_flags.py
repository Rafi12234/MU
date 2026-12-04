"""Strict optional feature flags; missing configuration leaves extensions disabled."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True, slots=True)
class B15Flags:
    twin: bool = False
    synthesis: bool = False
    checkpoints: bool = False


def load_b15_flags() -> B15Flags:
    path = Path(os.getenv("EXTENSIONS_CONFIG_PATH", "config/extensions.yaml"))
    if not path.is_file():
        return B15Flags()
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return B15Flags()
        extensions = raw.get("extensions")
        if not isinstance(extensions, dict):
            return B15Flags()
        twin = extensions.get("twin")
        enabled = twin is True or (isinstance(twin, dict) and twin.get("enabled") is True)
        synthesis = (
            enabled and isinstance(twin, dict) and twin.get("ai_parameter_synthesis") is True
        )
        return B15Flags(enabled, synthesis, extensions.get("checkpoints_progressive") is True)
    except (OSError, yaml.YAMLError):
        return B15Flags()


def offline_feature_flags() -> dict[str, bool]:
    """Configuration only, not a claim that an offline module is active."""
    values = {key: False for key in (
        "rl", "federation", "blockchain_anchors", "blockchain_approval_receipts",
        "blockchain_model_registry", "telegram",
    )}
    path = Path(os.getenv("EXTENSIONS_CONFIG_PATH", "config/extensions.yaml"))
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return values
        extensions = data.get("extensions")
        if isinstance(extensions, dict):
            for key in values:
                if key != "telegram":
                    values[key] = extensions.get(key) is True
        notifications = data.get("notifications")
        if isinstance(notifications, dict):
            values["telegram"] = notifications.get("telegram") is True
    except (OSError, yaml.YAMLError):
        pass
    return values


def telegram_enabled() -> bool:
    """Explicit deployment override; repository defaults remain off."""
    override = os.getenv("TELEGRAM_ENABLED")
    return (override == "true" if override is not None
            else offline_feature_flags()["telegram"])
