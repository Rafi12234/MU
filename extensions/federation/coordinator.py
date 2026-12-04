"""Local subprocess demo. No live data, promotion, or infrastructure action."""
from __future__ import annotations

import json
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

from extensions.federation.model import CLASSES, TEAMS, Model, Update, aggregate, metrics


def call_client(team: str, model: Model, round_number: int, operation: str) -> dict[str, Any]:
    if team not in TEAMS:
        raise ValueError("Unknown team")
    root = Path(__file__).resolve().parents[2]
    request = json.dumps({"team": team, "model": asdict(model), "round_number": round_number,
                          "operation": operation}, allow_nan=False)
    result = subprocess.run(
        [sys.executable, "-m", "extensions.federation.client"], input=request,
        capture_output=True, text=True, timeout=45, check=True, cwd=root,
    )
    if len(result.stdout) > 100000:
        raise ValueError("Client response too large")
    response = json.loads(result.stdout)
    if not isinstance(response, dict) or response.get("team") != team:
        raise ValueError("Client identity mismatch")
    return dict(response)


def run_round(base: Model, number: int) -> tuple[Model, dict[str, Any]]:
    replies = [call_client(team, base, number, "train") for team in TEAMS]
    required = {"team", "round_number", "schema", "base_digest", "samples", "model",
                "initial_matrix", "local_matrix"}
    if any(set(reply) != required for reply in replies):
        raise ValueError("Unexpected client payload")
    updates = tuple(Update(r["team"], r["round_number"], r["schema"], r["base_digest"],
                           r["samples"], Model.parse(r["model"])) for r in replies)
    candidate = aggregate(base, number, updates)
    global_matrix = [[0 for _ in CLASSES] for _ in CLASSES]
    before_matrix = [[0 for _ in CLASSES] for _ in CLASSES]
    teams = []
    for reply in replies:
        team = reply["team"]
        evaluated = call_client(team, candidate, number, "evaluate")
        if set(evaluated) != {"team", "matrix"}:
            raise ValueError("Unexpected evaluation payload")
        matrix = evaluated["matrix"]
        before = metrics(reply["initial_matrix"])
        after = metrics(matrix)
        local = metrics(reply["local_matrix"])
        if before["samples"] != 60 or after["samples"] != 60 or local["samples"] != 60:
            raise ValueError("Holdout sample count mismatch")
        for i in range(len(CLASSES)):
            for j in range(len(CLASSES)):
                global_matrix[i][j] += matrix[i][j]
                before_matrix[i][j] += reply["initial_matrix"][i][j]
        teams.append({"team": team, "training_samples": reply["samples"],
                      "initial": before, "local": local, "federated": after})
    initial, final = metrics(before_matrix), metrics(global_matrix)
    return candidate, {"round": number, "base_digest": base.digest(),
                       "candidate_digest": candidate.digest(), "teams": teams,
                       "initial": initial, "federated": final,
                       "eligible_for_review": all(
                           t["federated"]["accuracy"] >= t["initial"]["accuracy"] for t in teams
                       ) and final["macro_f1"] >= initial["macro_f1"],
                       "promoted": False, "synthetic_only": True}
