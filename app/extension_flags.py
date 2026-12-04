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
