"""Utilidad de cifrado Fernet para cifrar los secretos de webhook en reposo.

Deriva una clave compatible con Fernet de 32 bytes a partir de ``settings.SECRET``
mediante SHA-256 con separación de dominio, de modo que no hace falta gestionar
claves adicionales. La clave derivada se cachea a nivel de módulo por rendimiento.
"""

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from src.common.infrastructure.core import settings

# Cadena de contexto de separación de dominio — garantiza que la clave derivada
# para Fernet NUNCA sea igual a cualquier otra derivación desde SECRET
# (por ejemplo, la firma HMAC de JWT).
_DOMAIN_SEPARATION_CONTEXT = b"fernet-key-derivation:v1"


def _derive_key() -> bytes:
    """Deriva una clave base64 url-safe de 32 bytes compatible con Fernet desde settings.SECRET.

    Usa SHA-256 de ``_DOMAIN_SEPARATION_CONTEXT + settings.SECRET`` para que la
    clave mida siempre exactamente 32 bytes (requisito de Fernet) y quede
    separada por dominio de los demás usos de SECRET.
    """
    digest = hashlib.sha256(_DOMAIN_SEPARATION_CONTEXT + settings.SECRET.encode()).digest()
    return base64.urlsafe_b64encode(digest)


# Instancia de Fernet cacheada y derivada del SECRET actual.
_fernet: Fernet = Fernet(_derive_key())


class FernetEncryptionError(Exception):
    """Se lanza cuando el descifrado falla — datos corruptos o rotación del SECRET."""


class FernetEngine:
    """Utilidad estática de cifrado y descifrado para secretos de webhook.

    Uso::

        encrypted = FernetEngine.encrypt_secret("my-plaintext-secret")
        decrypted = FernetEngine.decrypt_secret(encrypted)
    """

    @staticmethod
    def encrypt_secret(secret: str) -> str:
        """Cifra *secret* y devuelve una cadena de texto cifrado en base64 url-safe."""
        return _fernet.encrypt(secret.encode()).decode()

    @staticmethod
    def decrypt_secret(encrypted: str) -> str:
        """Descifra un secreto cifrado y lo devuelve como texto plano.

        Raises:
            FernetEncryptionError: Si el token es inválido, está corrupto
                o se cifró con una clave distinta.
        """
        try:
            return _fernet.decrypt(encrypted.encode()).decode()
        except InvalidToken:
            raise FernetEncryptionError(
                "Failed to decrypt webhook secret — the token may be corrupted or SECRET has changed since encryption."
            ) from None
