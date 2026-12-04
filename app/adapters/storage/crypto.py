"""Authenticated restricted-field encryption; keys stay outside database and Git."""
from __future__ import annotations

import base64
import json
import os
from dataclasses import dataclass

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


@dataclass(frozen=True, slots=True)
class EncryptedPayload:
    ciphertext: bytes
    nonce: bytes
    key_id: str


def associated_data(entity_type: str, entity_id: str, field: str, version: int) -> bytes:
    if version < 1 or not all((entity_type, entity_id, field)):
        raise ValueError("Invalid associated-data scope")
    return json.dumps(
        [entity_type, entity_id, field, version], separators=(",", ":")
    ).encode("utf-8")


class PayloadCipher:
    def __init__(self, key: bytes, key_id: str) -> None:
        if len(key) != 32 or not key_id:
            raise ValueError("AES-256 requires a 32-byte key and a key ID")
        self._cipher = AESGCM(key)
        self.key_id = key_id

    @classmethod
    def from_env(cls) -> PayloadCipher:
        raw = os.getenv("APP_ENCRYPTION_KEY", "")
        return cls(base64.b64decode(raw, validate=True), os.getenv("APP_ENCRYPTION_KEY_ID", ""))

    def encrypt(self, data: bytes, aad: bytes) -> EncryptedPayload:
        if not aad:
            raise ValueError("Associated data required")
        nonce = os.urandom(12)
        return EncryptedPayload(self._cipher.encrypt(nonce, data, aad), nonce, self.key_id)

    def decrypt(self, data: EncryptedPayload, aad: bytes) -> bytes:
        if data.key_id != self.key_id or not aad:
            raise ValueError("Wrong key ID or missing associated data")
        return self._cipher.decrypt(data.nonce, data.ciphertext, aad)
