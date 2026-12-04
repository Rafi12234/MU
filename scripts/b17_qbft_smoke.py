"""Ephemeral four-validator QBFT smoke. CI only; never connect to external chains."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from extensions.ledger.chain import AnchorClient
from extensions.ledger.commitments import build_batch, verify_batch

IMAGE = "hyperledger/besu:24.12.0"
CHAIN = 17777
NETWORK = "mu-b17-qbft-ci"
NAMES = [f"{NETWORK}-{i}" for i in range(4)]


def docker(*args: str) -> str:
    return subprocess.run(
        ["docker", *args], check=True, text=True, capture_output=True, timeout=180,
    ).stdout.strip()


def cleanup() -> None:
    for name in NAMES:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True, check=False)
    subprocess.run(["docker", "network", "rm", NETWORK], capture_output=True, check=False)


def main(compiled_path: Path) -> None:
    from eth_account import Account
    from web3 import Web3

    compiled = json.loads(compiled_path.read_text())["contracts"]
    writer = Account.create()
    outsider = Account.create()
    cleanup()
    with tempfile.TemporaryDirectory(prefix="mu-qbft-") as tmp:
        root = Path(tmp)
        genesis = {
            "config": {
                "chainId": CHAIN, "berlinBlock": 0, "londonBlock": 0, "zeroBaseFee": True,
                "qbft": {"blockperiodseconds": 1, "epochlength": 30000,
                         "requesttimeoutseconds": 4},
            },
            "nonce": "0x0", "timestamp": "0x0", "gasLimit": "0x1c9c380",
            "difficulty": "0x1",
            "mixHash": "0x63746963616c2d627974652d746f2d7468652d6d6f6f6e000000000000000000",
            "coinbase": "0x0000000000000000000000000000000000000000",
            "alloc": {
                account.address[2:].lower(): {"balance": "0x3635c9adc5dea00000"}
                for account in (writer, outsider)
            },
        }
        (root / "qbft.json").write_text(json.dumps({
            "genesis": genesis, "blockchain": {"nodes": {"generate": True, "count": 4}},
        }))
        try:
            docker("run", "--rm", "--user", f"{os.getuid()}:{os.getgid()}",
                   "-v", f"{root}:/work", IMAGE, "operator", "generate-blockchain-config",
                   "--config-file=/work/qbft.json", "--to=/work/network",
                   "--private-key-file-name=key")
            generated = root / "network"
            keys = sorted(p for p in (generated / "keys").iterdir() if p.is_dir())
            assert len(keys) == 4
            docker("network", "create", "--subnet", "172.29.74.0/24", NETWORK)
            enodes = []
            for index, key in enumerate(keys):
                public = (key / "key.pub").read_text().strip().removeprefix("0x")
                assert len(public) == 128
                enodes.append(f"enode://{public}@172.29.74.{10 + index}:30303")
            for index, key in enumerate(keys):
                data = root / f"node-{index}"
                data.mkdir()
                shutil.copyfile(key / "key", data / "key")
                (data / "static-nodes.json").write_text(json.dumps([
                    enode for j, enode in enumerate(enodes) if j != index
                ]))
                docker("run", "-d", "--name", NAMES[index],
                       "--user", f"{os.getuid()}:{os.getgid()}",
                       "--network", NETWORK, "--ip", f"172.29.74.{10 + index}",
                       "-p", f"127.0.0.1:{18545 + index}:8545",
                       "-v", f"{data}:/data", "-v", f"{generated}:/config:ro",
                       IMAGE, "--data-path=/data", "--genesis-file=/config/genesis.json",
                       "--node-private-key-file=/data/key", f"--network-id={CHAIN}",
                       f"--p2p-host=172.29.74.{10 + index}", "--discovery-enabled=false",
                       "--sync-mode=FULL", "--min-gas-price=0", "--rpc-http-enabled",
                       "--rpc-http-host=0.0.0.0", "--host-allowlist=*",
                       "--rpc-http-api=ETH,NET,WEB3,QBFT")
            peers = [Web3(Web3.HTTPProvider(f"http://127.0.0.1:{18545 + i}",
                                           request_kwargs={"timeout": 3})) for i in range(4)]
            deadline = time.monotonic() + 120
            while time.monotonic() < deadline:
                try:
                    if all(w.eth.chain_id == CHAIN and w.eth.block_number >= 2 for w in peers):
                        break
                except Exception:
                    pass
                time.sleep(2)
            else:
                raise RuntimeError("Four QBFT nodes did not reach block 2")
            for w in peers:
                response = w.provider.make_request("qbft_getValidatorsByBlockNumber", ["latest"])
                assert len(response["result"]) == 4
            w3 = peers[0]

            def send(fn: Any, account: Any, *, expected: int = 1) -> Any:
                tx = fn.build_transaction({
                    "from": account.address, "nonce": w3.eth.get_transaction_count(account.address),
                    "chainId": CHAIN, "gasPrice": 0, "gas": 4000000,
                })
                signed = account.sign_transaction(tx)
                h = w3.eth.send_raw_transaction(signed.raw_transaction)
                receipt = w3.eth.wait_for_transaction_receipt(h, timeout=40)
                assert receipt["status"] == expected
                return receipt

            def deploy(name: str, *args: str) -> Any:
                artifact = next(v for k, v in compiled.items() if k.endswith(":" + name))
                contract = w3.eth.contract(abi=artifact["abi"], bytecode=artifact["bin"])
                receipt = send(contract.constructor(*args), writer)
                return w3.eth.contract(address=receipt["contractAddress"], abi=artifact["abi"])

            anchor = deploy("AuditAnchor", writer.address)
            approvals = deploy("ApprovalReceipt", writer.address)
            registry = deploy("ModelRegistry", writer.address, approvals.address)
            event = {
                "audit_seq": 1, "id": "synthetic-event", "stream_id": "synthetic-stream",
                "stream_seq": 1, "entity_id": "synthetic-incident", "event_type": "decision",
                "stage": "decide", "actor": "synthetic", "role": "sre",
                "timestamp": datetime(2026, 1, 1, tzinfo=UTC), "note": "private synthetic detail",
                "before_value": {"x": 2}, "after_value": {"x": 3}, "evidence_ids": ["test"],
            }
            salt = os.urandom(32)
            batch = build_batch([event], salt, None)
            client = AnchorClient("http://127.0.0.1:18545", CHAIN, anchor.address,
                                  anchor.abi, writer.key.hex())
            actual = client.anchor(batch)
            assert client.anchor(batch) == actual
            assert verify_batch(batch, [event], salt, client.get(batch.batch_id)) == "MATCH"
            assert verify_batch(batch, [dict(event, note="changed")], salt,
                                client.get(batch.batch_id)) == "MISMATCH"
            send(anchor.functions.anchor(*batch.chain_arguments()), writer, expected=0)
            send(anchor.functions.anchor(b"b"*32, b"d"*32, 2, 2), outsider, expected=0)
            send(anchor.functions.anchor(b"b"*32, b"\x00"*32, 2, 2), writer, expected=0)
            # Actual contract receipts for explicitly synthetic decisions; no human promotion.
            send(approvals.functions.record(b"a"*32, b"d"*32, 1), writer)
            send(approvals.functions.record(b"c"*32, b"e"*32, 4), writer)
            send(approvals.functions.record(b"p"*32, b"f"*32, 5), writer)
            send(approvals.functions.record(b"a"*32, b"d"*32, 1), writer, expected=0)
            send(approvals.functions.record(b"z"*32, b"d"*32, 1), outsider, expected=0)
            send(approvals.functions.record(b"z"*32, b"\x00"*32, 1), writer, expected=0)
            args = (b"m"*32, b"h"*32, 1, 1, b"i"*32, b"p"*32)
            send(registry.functions.register(*args), writer)
            send(registry.functions.register(*args), writer, expected=0)
            send(registry.functions.register(b"n"*32, b"h"*32, 1, 2, b"i"*32, b"a"*32),
                 writer, expected=0)
            send(registry.functions.register(b"n"*32, b"h"*32, 1, 2, b"i"*32, b"p"*32),
                 outsider, expected=0)
            assert registry.functions.get(b"m"*32).call()[-1]
            assert approvals.functions.get(b"c"*32).call()[-1]
            for peer in peers:
                deadline = time.monotonic() + 30
                while peer.eth.block_number < actual.block_number and time.monotonic() < deadline:
                    time.sleep(1)
                view = peer.eth.contract(address=anchor.address, abi=anchor.abi)
                assert view.functions.get(bytes.fromhex(batch.batch_id)).call()[-1]
            print(json.dumps({"validators": 4, "chain_id": CHAIN,
                              "anchor_tx": actual.tx_hash, "block": actual.block_number,
                              "anchor_address": actual.contract_address, "synthetic_only": True}))
        except Exception:
            for name in NAMES:
                subprocess.run(["docker", "logs", "--tail", "15", name], check=False)
            raise
        finally:
            cleanup()


if __name__ == "__main__":
    main(Path(sys.argv[1]))
