"""Puerto del servicio de cache (interfaz).

Define el contrato del patrón cache-aside usado por los casos de uso de dominio.
Las implementaciones se encargan de la serialización, el TTL y los detalles
específicos de cada backend.
"""

from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from typing import Any


class ICacheService(ABC):
    """Puerto para un servicio de cache con patrón cache-aside.

    Ofrece operaciones tipadas get/set/delete con TTL configurable por clave
    y la utilidad get_or_set, que cachea ante un fallo de cache usando una factory.
    """

    @abstractmethod
    async def get(self, key: str) -> Any | None:
        """Devuelve el valor deserializado de *key*, o None si no existe o expiró."""
        ...

    @abstractmethod
    async def set(
        self,
        key: str,
        value: Any,
        ttl: int | None = None,
        domain: str | None = None,
    ) -> None:
        """Almacena *value* bajo *key* con un *ttl* opcional (en segundos).

        Cuando se indica *domain*, se usa el TTL por defecto específico de ese
        dominio salvo que *ttl* se pase de forma explícita. El TTL efectivo es:

            ttl  si *ttl* no es None
            domain_ttl  si *domain* está configurado y *ttl* es None
            default_ttl  en caso contrario
        """
        ...

    @abstractmethod
    async def delete(self, key: str) -> None:
        """Elimina la entrada de *key* si existe (en caso contrario, no hace nada)."""
        ...

    @abstractmethod
    async def get_or_set(
        self,
        key: str,
        ttl: int,
        factory: Callable[[], Awaitable[Any]],
    ) -> Any:
        """Devuelve el valor cacheado de *key*, o llama a *factory*, cachea y devuelve.

        Es el patrón clásico cache-aside / read-through:
        1. Se intenta ``get(key)``.
        2. Si hay acierto de cache → se devuelve el valor.
        3. Si hay fallo de cache → se llama a ``factory()``, se hace ``set(key, result, ttl)`` y se devuelve el resultado.
        """
        ...

    @abstractmethod
    async def invalidate_pattern(self, pattern: str) -> None:
        """Elimina todas las claves que coinciden con el glob estilo Redis *pattern* (por ejemplo ``"user:*"``).

        Usa SCAN internamente para no bloquear el event loop de Redis.
        Las implementaciones DEBERÍAN prefijar el patrón con el namespace de claves
        de la aplicación.
        """
        ...
