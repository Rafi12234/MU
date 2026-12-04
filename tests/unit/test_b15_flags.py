from pathlib import Path

import pytest
from app.extension_flags import B15Flags, load_b15_flags


@pytest.mark.parametrize(("content", "expected"), [
    ("extensions: {twin: true}", B15Flags(True, False, False)),
    ("extensions: {twin: {enabled: false, ai_parameter_synthesis: true}}", B15Flags()),
    ("extensions: {twin: {enabled: true, ai_parameter_synthesis: true}}",
     B15Flags(True, True, False)),
    ('extensions: {checkpoints_progressive: "true"}', B15Flags()),
    ("extensions: {checkpoints_progressive: true}", B15Flags(False, False, True)),
    ("extensions: [", B15Flags()),
])
def test_feature_flags(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                       content: str, expected: B15Flags) -> None:
    path = tmp_path / "extensions.yaml"
    monkeypatch.setenv("EXTENSIONS_CONFIG_PATH", str(path))
    assert load_b15_flags() == B15Flags()
    path.write_text(content, encoding="utf-8")
    assert load_b15_flags() == expected
