from abc import ABC, abstractmethod


class ITokenBlacklistService(ABC):
    """Interfaz para incluir en la lista negra y verificar tokens revocados.

    Cuando un usuario cierra sesión, el ID único del token (jti) se almacena en una lista negra
    durante el tiempo restante de validez del token. Cada request autenticado
    consulta esta lista negra antes de aceptar el token.
    """

    @abstractmethod
    async def blacklist(self, jti: str, ttl: int) -> None:
        """Marca un token como inválido durante el TTL indicado (en segundos)."""
        raise NotImplementedError

    @abstractmethod
    async def is_blacklisted(self, jti: str) -> bool:
        """Devuelve True si el token fue revocado."""
        raise NotImplementedError
