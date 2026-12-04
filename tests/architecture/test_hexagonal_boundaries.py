"""Enforce stdlib-only core, including relative imports escaping core."""

import ast
import sys
from pathlib import Path

CORE = Path(__file__).resolve().parents[2] / "app" / "core"


def allowed(module: str) -> bool:
    return (
        module == "app.core"
        or module.startswith("app.core.")
        or module.split(".")[0] in sys.stdlib_module_names
    )


def violations(source: str, package: str) -> list[str]:
    result: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            result.extend(alias.name for alias in node.names if not allowed(alias.name))
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level:
                parts = package.split(".")
                if node.level > len(parts):
                    result.append("invalid relative import")
                    continue
                base = parts[: len(parts) - node.level + 1]
                module = ".".join([*base, *([module] if module else [])])
            if not allowed(module):
                result.append(module)
    return result


def test_core_boundary() -> None:
    files = sorted(CORE.rglob("*.py"))
    assert files
    for path in files:
        package = ".".join(("app", "core", *path.relative_to(CORE).parts[:-1]))
        assert not violations(path.read_text(encoding="utf-8"), package), path


def test_boundary_detects_external_and_relative_imports() -> None:
    assert violations("import fastapi", "app.core")
    assert violations("from app.adapters import storage", "app.core")
    assert violations("from ...adapters import storage", "app.core.domain")
    assert not violations("from ..ports import something", "app.core.domain")
    assert not violations("from dataclasses import dataclass", "app.core")
