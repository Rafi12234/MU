import pytest
from app.adapters.storage.crypto import PayloadCipher, associated_data
from cryptography.exceptions import InvalidTag


def test_aes_256_authenticated_scope_and_fresh_nonce() -> None:
    cipher = PayloadCipher(b"a" * 32, "test-key")
    aad = associated_data("incident", "INC-test", "raw", 1)
    first = cipher.encrypt(b"synthetic private input", aad)
    second = cipher.encrypt(b"synthetic private input", aad)
    assert first.nonce != second.nonce
    assert cipher.decrypt(first, aad) == b"synthetic private input"
    with pytest.raises(InvalidTag):
        cipher.decrypt(first, associated_data("incident", "other", "raw", 1))
    with pytest.raises(InvalidTag):
        PayloadCipher(b"b" * 32, "test-key").decrypt(first, aad)
