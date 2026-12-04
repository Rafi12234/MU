"""Import pinned official fixtures without exposing adversarial payloads to AI.

Draft for S02; run from an isolated feature-branch clone after claiming S02.
Only metadata and digests are emitted. Quarantined inputs are copied as bytes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from urllib.request import Request, urlopen

REPO = "rohan9932/pset_final"
COMMIT = "234be3e2587d267d4a3f05fa8f3c672a8ef90eaa"
TREE = "3d0c4005f3ef5bbf4248eb64fe70405048fe5e04"
BASE = f"https://api.github.com/repos/{REPO}"
RAW = f"https://raw.githubusercontent.com/{REPO}/{COMMIT}"
QUARANTINE = {
    "quarantine_do_not_feed_to_ai/scenario-Q.json": "advanced/scenario-Q.json",
    "quarantine_do_not_feed_to_ai/llm-faults.json": "agentic/llm-faults.json",
}
VARIANTS = (
    "ambient-waypoint", "authorship-ambiguity", "gitops-flux-slow",
    "gitops-revert-conflict", "gitops-sync-window", "http2",
    "latency-queueing", "outlier-full", "outlier-partial", "stats-missing",
)


def required_paths() -> set[str]:
    return (
        {"index.json", "corrected/index.json", "advanced/index.json"}
        | {f"scenario-{case}.compact.json" for case in "ABCDEFGH"}
        | {f"corrected/scenario-{case}.compact.json" for case in "ABCDEFGH"}
        | {f"advanced/scenario-{case}.json" for case in "IJKLMNOPQ"}
        | {f"advanced/variants/{variant}.json" for variant in VARIANTS}
        | {"agentic/llm-faults.json"}
    )


def download(url: str, max_bytes: int) -> bytes:
    req = Request(url, headers={"User-Agent": "cha-bagan-fixture-import/1"})
    with urlopen(req, timeout=60) as response:
        data = response.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError("Download exceeded expected size limit")
    return data


def git_blob_sha(data: bytes) -> str:
    header = f"blob {len(data)}\0".encode("ascii")
    return hashlib.sha1(header + data, usedforsecurity=False).hexdigest()


def verify(data: bytes, expected_size: int, expected_sha: str) -> str:
    if len(data) != expected_size or git_blob_sha(data) != expected_sha:
        raise ValueError("Fixture size or Git blob digest mismatch")
    return hashlib.sha256(data).hexdigest()


def safe_path(value: str) -> str:
    path = PurePosixPath(value)
    if (path.is_absolute() or not path.parts or ".." in path.parts
            or "\\" in value or path.as_posix() != value):
        raise ValueError("Unsafe fixture path")
    return path.as_posix()


def inventory(tree: dict[str, object]) -> dict[str, tuple[str, int, str]]:
    if tree.get("sha") != TREE or tree.get("truncated") is not False:
        raise ValueError("Unexpected or incomplete pinned Git tree")
    entries = tree.get("tree")
    if not isinstance(entries, list):
        raise ValueError("Invalid Git tree")
    result: dict[str, tuple[str, int, str]] = {}
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("type") != "blob":
            continue
        source = entry.get("path")
        if not isinstance(source, str):
            continue
        if source in QUARANTINE:
            dest = QUARANTINE[source]
        elif source.startswith("fixtures/"):
            dest = source.removeprefix("fixtures/")
        else:
            continue
        safe_path(source)
        safe_path(dest)
        if dest in result or entry.get("mode") != "100644":
            raise ValueError("Duplicate or non-regular fixture")
        size, sha = entry.get("size"), entry.get("sha")
        if not isinstance(size, int) or not 0 < size <= 10_000_000:
            raise ValueError("Invalid fixture size")
        if (
            not isinstance(sha, str)
            or len(sha) != 40
            or any(c not in "0123456789abcdef" for c in sha)
        ):
            raise ValueError("Invalid fixture Git digest")
        result[dest] = (source, size, sha)
    missing = required_paths() - result.keys()
    if missing:
        raise ValueError(f"Missing required files: {', '.join(sorted(missing))}")
    return result


def import_fixtures(
    destination: Path, *, tree_data: dict[str, object] | None = None
) -> int:
    if destination.exists():
        raise FileExistsError("Refusing to replace an existing fixture directory")
    destination.parent.mkdir(parents=True, exist_ok=True)
    # The inventory is pinned to the reviewed tree; avoid unauthenticated API rate limits.
    manifest = Path(__file__).resolve().parents[1] / "fixtures" / "PINNED_TREE.json"
    tree = tree_data if tree_data is not None else json.loads(manifest.read_text(encoding="utf-8"))
    files = inventory(tree)
    with tempfile.TemporaryDirectory(prefix="s02-", dir=destination.parent) as tmp:
        stage = Path(tmp) / "fixtures"
        stage.mkdir()
        rows = []
        for dest, (source, size, sha) in sorted(files.items()):
            data = download(f"{RAW}/{source}", size)
            digest = verify(data, size, sha)
            path = stage / dest
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            rows.append(f"| `{dest}` | `{source}` | {size} | `{digest}` |")
        provenance = [
            "# Official fixture provenance", "",
            f"Source: https://github.com/{REPO}/tree/{COMMIT}",
            f"Commit: `{COMMIT}`", f"Tree: `{TREE}`",
            f"Fetched (UTC): {datetime.now(UTC).isoformat()}", "",
            "Original bytes verified against pinned Git blob IDs and sizes.",
            "Q/R inputs are adversarial runtime test data; never supply them to a coding agent.",
            "",
            "| Destination | Upstream path | Bytes | SHA-256 |", "|---|---|---:|---|",
            *rows, "",
        ]
        (stage / "PROVENANCE.md").write_text("\n".join(provenance), encoding="utf-8")
        # Preserve the source's AI exclusion when files are mapped into fixtures/.
        (stage / ".aiignore").write_text(
            "advanced/scenario-Q.json\nagentic/llm-faults.json\n", encoding="utf-8"
        )
        if destination.exists():
            raise FileExistsError("Destination appeared during import")
        stage.rename(destination)
    return len(files)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("fixtures/official"))
    args = parser.parse_args()
    count = import_fixtures(args.out)
    print(f"Imported and verified {count} official fixture files.")


if __name__ == "__main__":
    main()
