import os

import pytest
from app.adapters.storage.postgres import Database
from app.worker.observer import reconcile_alerts, snapshot
from sqlalchemy import text
from sqlalchemy.engine import make_url


def test_persist_fire_clear() -> None:
    url = os.getenv("POSTGRES_TEST_URL", "")
    if not url:
        pytest.skip("isolated PostgreSQL integration job required")
    parsed = make_url(url)
    assert parsed.host in {"localhost", "127.0.0.1", "::1"}
    assert parsed.database == "cha_bagan_test"
    db = Database(url)
    try:
        assert "worker_alive" in snapshot(db)
        for name in ("MuApiBurn", "MuWorkerStall", "MuSelfHealConflict"):
            reconcile_alerts(db, {name: True})
            reconcile_alerts(db, {name: True})
            reconcile_alerts(db, {name: False})
            with db.engine.connect() as conn:
                rows = conn.execute(text(
                    "SELECT state FROM self_alerts WHERE alert_name=:n"
                ), {"n": name}).scalars().all()
                assert rows == ["CLEARED"]
    finally:
        db.close()
