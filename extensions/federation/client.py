"""Independent synthetic team client, with parameter-only stdin/stdout protocol."""
from __future__ import annotations

import json
import sys
from dataclasses import asdict
from importlib import import_module
from typing import Any

from extensions.federation.model import CLASSES, FEATURES, SCHEMA, TEAMS, Model


def local_round(team: str, base: Model, round_number: int, *,
                evaluation_only: bool = False) -> dict[str, Any]:
    """Raw rows are created and consumed in this client only, never returned."""
    if team not in TEAMS or not 1 <= round_number <= 100:
        raise ValueError("Invalid client or round")
    base.validate()
    np = import_module("numpy")
    sklearn = import_module("sklearn.linear_model")
    scoring = import_module("sklearn.metrics")
    index = TEAMS.index(team)

    def dataset(seed: int, n: int) -> tuple[Any, Any]:
        rng = np.random.default_rng(seed)
        p = np.ones(len(CLASSES))
        p[index * 2:index * 2 + 2] = 3
        y = rng.choice(len(CLASSES), n, p=p / p.sum())
        x = rng.uniform(0, 0.35, (n, len(FEATURES)))
        for i, label in enumerate(y):
            x[i, int(label)] += rng.uniform(0.35, 0.7)
        return np.clip(x, 0, 1), y

    x, y = dataset(1101 + index, 300)
    test_x, test_y = dataset(9101 + index, 60)
    classifier = sklearn.SGDClassifier(loss="log_loss", random_state=300 + index,
                                       learning_rate="constant", eta0=0.02, shuffle=False)
    # Initialize sklearn's public attributes via partial_fit, then replace the arrays.
    classifier.partial_fit(np.zeros((len(CLASSES), len(FEATURES))),
                           np.arange(len(CLASSES)), classes=np.arange(len(CLASSES)))
    classifier.coef_ = np.asarray(base.coef, dtype=float).copy()
    classifier.intercept_ = np.asarray(base.intercept, dtype=float).copy()
    initial = scoring.confusion_matrix(test_y, classifier.predict(test_x),
                                       labels=np.arange(len(CLASSES))).tolist()
    if evaluation_only:
        return {"initial_matrix": initial}
    for _ in range(2):
        classifier.partial_fit(x, y, classes=np.arange(len(CLASSES)))
    model = Model.parse({"coef": classifier.coef_.tolist(),
                         "intercept": classifier.intercept_.tolist()})
    local = scoring.confusion_matrix(test_y, classifier.predict(test_x),
                                     labels=np.arange(len(CLASSES))).tolist()
    return {"team": team, "round_number": round_number, "schema": SCHEMA,
            "base_digest": base.digest(), "samples": len(y), "model": asdict(model),
            "initial_matrix": initial, "local_matrix": local}


def evaluate(team: str, model: Model) -> list[list[int]]:
    """Evaluate the frozen candidate on the same untouched local holdout."""
    # Initial evaluation in local_round is computed before any fitting.
    return list(local_round(team, model, 1, evaluation_only=True)["initial_matrix"])


def main() -> None:
    raw = json.loads(sys.stdin.read(100000))
    if set(raw) != {"team", "round_number", "model", "operation"}:
        raise ValueError("Unexpected request fields")
    model = Model.parse(raw["model"])
    if raw["operation"] == "train":
        response = local_round(raw["team"], model, raw["round_number"])
    elif raw["operation"] == "evaluate":
        response = {"team": raw["team"], "matrix": evaluate(raw["team"], model)}
    else:
        raise ValueError("Unsupported operation")
    print(json.dumps(response, allow_nan=False))


if __name__ == "__main__":
    main()
