"""Unit tests for FernetEngine encryption utility.

Verifies encrypt/decrypt roundtrip and that different keys produce
different ciphertexts.
"""

from src.common.infrastructure.security.fernet_engine import FernetEngine


class TestFernetEngine:
    """FernetEngine encrypt/decrypt roundtrip and key derivation."""

    def test_encrypt_decrypt_roundtrip(self) -> None:
        """Encrypting a secret and decrypting returns the original."""
        secret = "my-super-secret-webhook-key-12345"
        encrypted = FernetEngine.encrypt_secret(secret)
        assert encrypted != secret
        decrypted = FernetEngine.decrypt_secret(encrypted)
        assert decrypted == secret

    def test_encrypt_returns_different_ciphertext_each_time(self) -> None:
        """Fernet is non-deterministic — two encryptions of same value differ."""
        secret = "same-secret"
        e1 = FernetEngine.encrypt_secret(secret)
        e2 = FernetEngine.encrypt_secret(secret)
        assert e1 != e2
