"""S00 liveness endpoint; persistence and readiness belong to B02/B06."""

import os

from fastapi import FastAPI

app = FastAPI(title="CHA-BAGAN OPS AI", version="0.1.0")


@app.get("/health/live")
def liveness() -> dict[str, str]:
    """Report process liveness, not dependency or database readiness."""
    return {
        "status": "alive",
        "instance_id": os.getenv("API_INSTANCE_ID", "api-local"),
    }
