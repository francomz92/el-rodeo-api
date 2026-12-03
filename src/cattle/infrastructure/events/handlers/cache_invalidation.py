"""Handler de invalidación de cache para los eventos de dominio de cattle.

Cuando se despacha un evento de dominio relacionado con animales, este handler
invalida las entradas de cache que coinciden.
"""

from src.common.domain.events.base import DomainEvent
from src.common.domain.ports.cache_service import ICacheService


class AnimalCacheInvalidationHandler:
    """Invalida las entradas de cache de cattle cuando ocurre un evento de animal."""

    ANIMAL_CACHE_PATTERN = "cattle:animals:*"

    def __init__(self, cache_service: ICacheService) -> None:
        self._cache_service = cache_service

    async def __call__(self, event: DomainEvent) -> None:
        """Invalida todas las claves de cache de animales."""
        await self._cache_service.invalidate_pattern(self.ANIMAL_CACHE_PATTERN)
