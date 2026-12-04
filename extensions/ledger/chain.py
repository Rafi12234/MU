"""Explicit Web3 audit worker; only opaque digests are submitted to trusted contract."""
from __future__ import annotations

from dataclasses import dataclass
from importlib import import_module
from typing import Any

from extensions.ledger.commitments import Batch


@dataclass(frozen=True, slots=True)
class Receipt:
    tx_hash: str
    block_number: int
    chain_id: int
    contract_address: str


class AnchorClient:
    def __init__(self, rpc_url: str, chain_id: int, address: str,
                 abi: list[dict[str, Any]], signing_key: str) -> None:
        if not rpc_url.startswith(("http://127.0.0.1:", "http://localhost:", "https://")):
            raise ValueError("Only loopback demo RPC or HTTPS allowed")
        web3 = import_module("web3")
        self.w3 = web3.Web3(web3.HTTPProvider(rpc_url, request_kwargs={"timeout": 10}))
        if self.w3.eth.chain_id != chain_id:
            raise ValueError("Unexpected chain ID")
        self.chain_id = chain_id
        self.address = self.w3.to_checksum_address(address)
        if not self.w3.eth.get_code(self.address):
            raise ValueError("No deployed contract")
        self.contract = self.w3.eth.contract(address=self.address, abi=abi)
        self.account = self.w3.eth.account.from_key(signing_key)
        if self.contract.functions.writer().call() != self.account.address:
            raise ValueError("Signing key is not the authorized writer")

    def get(self, batch_id: str) -> tuple[bytes, int, int, bool]:
        value = self.contract.functions.get(bytes.fromhex(batch_id)).call()
        return bytes(value[0]), int(value[1]), int(value[2]), bool(value[3])

    def anchor(self, batch: Batch) -> Receipt:
        """Reconcile an existing matching event before retrying an uncertain transaction."""
        expected = (bytes.fromhex(batch.batch_digest), batch.first_seq, batch.last_seq, True)
        existing = self.get(batch.batch_id)
        if existing[3] and existing != expected:
            raise ValueError("On-chain digest mismatch")
        if not existing[3]:
            tx = self.contract.functions.anchor(*batch.chain_arguments()).build_transaction({
                "from": self.account.address,
                "nonce": self.w3.eth.get_transaction_count(self.account.address, "pending"),
                "chainId": self.chain_id,
                "gas": 300000,
                "gasPrice": self.w3.eth.gas_price,
            })
            signed = self.account.sign_transaction(tx)
            tx_hash = self.w3.eth.send_raw_transaction(signed.raw_transaction)
            receipt = self.w3.eth.wait_for_transaction_receipt(tx_hash, timeout=30)
            if receipt["status"] != 1:
                raise ValueError("Anchor transaction reverted")
        if self.get(batch.batch_id) != expected:
            raise ValueError("Anchor readback mismatch")
        logs = self.contract.events.Anchored().get_logs(
            from_block=0, to_block="latest",
            argument_filters={"batchId": bytes.fromhex(batch.batch_id)},
        )
        if len(logs) != 1:
            raise ValueError("Expected exactly one committed anchor log")
        log = logs[0]
        receipt = self.w3.eth.get_transaction_receipt(log["transactionHash"])
        if receipt["status"] != 1 or receipt["to"] != self.address:
            raise ValueError("Untrusted receipt")
        return Receipt(self.w3.to_hex(log["transactionHash"]), int(receipt["blockNumber"]),
                       self.chain_id, self.address)
