"""Independent durable fixture telemetry drain; no business-state writes."""
from __future__ import annotations

import asyncio
import os
from pathlib import Path

from app.adapters.telemetry.otel_replayer import OTelReplayer


async def run() -> None:
    path = os.environ["OTEL_REPLAY_SPOOL_PATH"]
    replay = OTelReplayer(
        os.getenv("OTEL_HTTP_ENDPOINT") or "http://collector:4318", spool_path=Path(path),
    )
    while True:
        await replay.flush_spool()
        await asyncio.sleep(5)


if __name__ == "__main__":
    asyncio.run(run())
