"""Opt-in independent batch scheduler; a chain outage cannot block incident recovery."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from extensions.ledger.chain import AnchorClient

from app.adapters.storage.anchor_worker import run_once
from app.adapters.storage.crypto import PayloadCipher
from app.adapters.storage.postgres import Database


def configured_client() -> AnchorClient | None:
    if os.getenv("BLOCKCHAIN_ANCHOR_ENABLED") != "true":
        return None
    abi_file = Path(os.environ["BLOCKCHAIN_ANCHOR_ABI_FILE"])
    if abi_file.stat().st_size > 1_000_000:
        raise ValueError("ABI too large")
    abi = json.loads(abi_file.read_text(encoding="utf-8"))
    if not isinstance(abi, list) or not all(isinstance(row, dict) for row in abi):
        raise ValueError("Expected trusted contract ABI")
    key = Path(os.environ["BLOCKCHAIN_SIGNING_KEY_FILE"]).read_text(encoding="utf-8").strip()
    chain_id = int(os.environ["BLOCKCHAIN_CHAIN_ID"])
    if chain_id <= 0 or not key:
        raise ValueError("Missing authorized chain identity")
    return AnchorClient(os.environ["BLOCKCHAIN_RPC_URL"], chain_id,
                        os.environ["BLOCKCHAIN_ANCHOR_ADDRESS"], abi, key)


def main() -> None:
    if os.getenv("BLOCKCHAIN_ANCHOR_ENABLED") != "true":
        return
    db = Database.from_env()
    try:
        cipher = PayloadCipher.from_env()
        while os.getenv("BLOCKCHAIN_ANCHOR_ENABLED") == "true":
            try:
                port = configured_client()
                if port is None:
                    return
                result = run_once(db, cipher, port, enabled=True)
                if result == "MISMATCH":
                    print("Anchor commitment mismatch; human reconciliation required")
                    return
                time.sleep(2 if result == "ANCHORED" else 30)
            except (OSError, KeyError, ValueError, ImportError):
                # Never print a signing key, connection string or RPC response.
                print("Anchor configuration or dependency unavailable; no new effect authorized")
                time.sleep(60)
            except Exception:
                print("Anchor dependency unavailable; pending audit state retained")
                time.sleep(60)
    finally:
        db.close()


if __name__ == "__main__":
    main()
