"""Adaptador de servicio de cache respaldado por Redis.

Implementa :class:`ICacheService` sobre una conexión compartida
``redis.asyncio.Redis``. Los valores se serializan como JSON con soporte
para modelos Pydantic.

Todas las operaciones de Redis se envuelven en try/except para que una caída
de Redis degrade de forma controlada (cache miss / no-op) en vez de devolver
un 500.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Any

from pydantic import BaseModel
from redis.asyncio import Redis

from src.common.domain.ports.cache_service import ICacheService
from src.common.utils import log


def _safe_key(key: str) -> str:
    """Sanitiza una clave de cache para el logging: trunca y hashea los segmentos sensibles.

    Reemplaza todo lo que sigue a los dos puntos por un prefijo SHA-256 para que la
    información personal identificable (p. ej. correos o IDs de usuario en los valores
    de la clave) nunca aparezca en claro en los logs.
    """
    import hashlib

    if ":" in key:
        prefix, suffix = key.split(":", 1)
        suffix_hash = hashlib.sha256(suffix.encode()).hexdigest()[:8]
        return f"{prefix}:{suffix_hash}"
    return key


# Todas las claves de cache llevan un prefijo para evitar colisiones con otros
# consumidores de Redis (p. ej. la lista negra de tokens).
_KEY_PREFIX = "cache:"

# TTL por defecto de cada dominio, en segundos.
_DEFAULT_TTLS: dict[str, int] = {
    "animals": 60,
    "users": 120,
    "catalogs": 300,
}

_DEFAULT_TTL = 300


def _serialize(value: Any) -> str:
    """Serializa *value* como JSON, manejando modelos Pydantic de forma transparente."""
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json")
    elif isinstance(value, dict):
        value = _serialize_dict(value)
    elif isinstance(value, list):
        value = [_serialize_value(item) for item in value]
    return json.dumps(value, default=str)


def _serialize_dict(d: dict[str, Any]) -> dict[str, Any]:
    """Serializa un dict de forma recursiva, convirtiendo los valores no serializables."""
    return {k: _serialize_value(v) for k, v in d.items()}


def _serialize_value(value: Any) -> Any:
    """Convierte un valor individual a un tipo seguro para JSON."""
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, dict):
        return _serialize_dict(value)
    if isinstance(value, list):
        return [_serialize_value(item) for item in value]
    return value


def _deserialize(data: str) -> Any:
    """Devuelve el objeto Python decodificado a partir de la cadena JSON *data*."""
    return json.loads(data)


class RedisCacheService(ICacheService):
    """Adaptador cache-aside respaldado por un pool compartido de ``redis.asyncio.Redis``.

    Parámetros
    ----------
    redis:
        El cliente Redis compartido (normalmente de ``connections/redis.py``).
    domain_ttls:
        Mapeo opcional de nombre de dominio → TTL en segundos. Se combina
        sobre los valores por defecto integrados para que quien invoca pueda
        sobrescribir o extender los TTL por dominio sin reemplazar el
        diccionario completo.
    key_prefix:
        Prefijo de clave opcional (por defecto ``"cache:"``).
    default_ttl:
        TTL de respaldo cuando no hay un TTL por dominio configurado y no se
        pasa un *ttl* explícito a ``set()``.
    """

    def __init__(
        self,
        redis: Redis,
        domain_ttls: dict[str, int] | None = None,
        key_prefix: str | None = None,
        default_ttl: int | None = None,
    ) -> None:
        self._redis = redis
        self._key_prefix = key_prefix or _KEY_PREFIX

        # Se combinan los TTL por dominio recibidos sobre los valores por defecto integrados.
        merged = dict(_DEFAULT_TTLS)
        if domain_ttls:
            merged.update(domain_ttls)
        self._domain_ttls = merged

        self._default_ttl = default_ttl or _DEFAULT_TTL

    # ------------------------------------------------------------------
    # Helpers internos
    # ------------------------------------------------------------------

    def _prefixed(self, key: str) -> str:
        """Devuelve *key* con el prefijo de claves de la aplicación."""
        return f"{self._key_prefix}{key}"

    def _resolve_ttl(self, ttl: int | None, domain: str | None) -> int:
        """Determina el TTL efectivo de una llamada a ``set()``.

        Precedencia: *ttl* explícito > valor por dominio > valor por defecto de la aplicación.
        """
        if ttl is not None:
            return ttl
        if domain is not None and domain in self._domain_ttls:
            return self._domain_ttls[domain]
        return self._default_ttl

    # ------------------------------------------------------------------
    # ICacheService
    # ------------------------------------------------------------------

    async def get(self, key: str) -> Any | None:
        """Devuelve el valor deserializado de *key*, o ``None``.

        Devuelve ``None`` ante cualquier error de Redis (degradación como cache miss).
        """
        try:
            raw = await self._redis.get(self._prefixed(key))
            if raw is None:
                return None
            return _deserialize(raw)
        except Exception:
            log.exception("Redis GET failed for key={} — degrading as cache miss", _safe_key(key))
            return None

    async def set(
        self,
        key: str,
        value: Any,
        ttl: int | None = None,
        domain: str | None = None,
    ) -> None:
        """Serializa *value* como JSON y lo guarda en *key* con el TTL resuelto.

        Ante un error de Redis no hace nada, de forma silenciosa (degradación write-through).
        """
        try:
            effective_ttl = self._resolve_ttl(ttl, domain)
            serialised = _serialize(value)
            await self._redis.set(self._prefixed(key), serialised, ex=effective_ttl)
        except Exception:
            log.exception("Redis SET failed for key={} — degrading silently", key)

    async def delete(self, key: str) -> None:
        """Elimina la entrada de *key* (no-op si no existe).

        Ante un error de Redis no hace nada, de forma silenciosa.
        """
        try:
            await self._redis.delete(self._prefixed(key))
        except Exception:
            log.exception("Redis DELETE failed for key={} — degrading silently", key)

    async def get_or_set(
        self,
        key: str,
        ttl: int,
        factory: Callable[[], Awaitable[Any]],
        domain: str | None = None,
    ) -> Any:
        """Cache-aside: devuelve el valor cacheado o llama a *factory*, lo cachea y lo devuelve.

        Ante cualquier error de Redis continúa con *factory*.
        """
        try:
            cached = await self.get(key)
            if cached is not None:
                return cached
        except Exception:
            log.exception(
                "Redis GET (get_or_set) failed for key={} — falling through to factory",
                key,
            )

        value = await factory()
        await self.set(key, value, ttl=ttl, domain=domain)
        return value

    async def invalidate_pattern(self, pattern: str) -> None:
        """Elimina todas las claves que coinciden con *pattern* mediante SCAN no bloqueante.

        Ante un error de Redis no hace nada, de forma silenciosa.
        """
        try:
            prefixed_pattern = self._prefixed(pattern)
            cursor = 0
            while True:
                cursor, keys = await self._redis.scan(cursor=cursor, match=prefixed_pattern, count=100)
                if keys:
                    await self._redis.delete(*keys)
                if cursor == 0:
                    break
        except Exception:
            log.exception(
                "Redis SCAN/DELETE failed for pattern={} — degrading silently",
                pattern,
            )
