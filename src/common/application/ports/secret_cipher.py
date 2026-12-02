from typing import Protocol


class SecretCipher(Protocol):
    """Límite de la capa de aplicación para cifrar y descifrar secretos de webhook."""

    def encrypt_secret(self, secret: str) -> str:
        """Cifra un secreto en texto plano para su persistencia."""
        ...

    def decrypt_secret(self, encrypted: str) -> str:
        """Descifra un secreto persistido para su uso en la aplicación."""
        ...
