"""Configuración del rate limit con slowapi.

Inicializa un Limiter de slowapi con backend Redis en producción/staging y
backend en memoria en desarrollo. Define los límites por endpoint a partir de
la configuración de la aplicación y exime las rutas de health/static.

Los endpoints se protegen con decoradores ``@rate_limit("5/minute")`` que solo
aplican el rate limit cuando ``settings.ENABLE_RATE_LIMIT`` es True.
"""

from collections.abc import Awaitable
from typing import Any, cast

from slowapi import Limiter
from slowapi.middleware import SlowAPIMiddleware

from src.common.infrastructure.core import settings
from src.common.infrastructure.presentation.middlewares.ip_utils import get_client_ip
from src.common.utils import log

# Limiter a nivel de módulo — se inicializa al importar.
# Usa RATE_LIMIT_DEFAULT como valor por defecto del middleware (100/minute).
# Los decoradores @rate_limit por endpoint añaden o sobrescriben límites encima.

limiter = Limiter(
    key_func=get_client_ip,
    storage_uri="memory://",
    default_limits=[settings.RATE_LIMIT_DEFAULT] if settings.ENABLE_RATE_LIMIT else [],
)

# Rutas exentas de rate limit.
EXEMPT_PATHS: list[str] = [
    "/health",
    "/metrics",
    "/static",
    "/openapi.json",
    "/docs",
]


def rate_limit(limit_string: str):
    """Decorador que aplica ``@limiter.limit()`` cuando el rate limit está habilitado.

    Solo aplica el límite cuando ``settings.ENABLE_RATE_LIMIT`` es True.
    La función decorada debe aceptar ``request: Request`` como parámetro.

    Args:
        limit_string: Cadena de rate limit, por ejemplo "5/minute".

    Returns:
        Decorador que opcionalmente envuelve la función con el limiter de slowapi.
    """

    def decorator(func):
        if settings.ENABLE_RATE_LIMIT:
            return limiter.limit(limit_string)(func)
        return func

    return decorator


def get_rate_limit_limits(settings: Any) -> dict[str, str]:
    """Extrae las cadenas de rate limit por endpoint desde la configuración.

    Args:
        settings: Configuración de la aplicación con los campos RATE_LIMIT_*.

    Returns:
        Dict que asocia nombres de endpoint con cadenas de rate limit.
    """
    return {
        "login": settings.RATE_LIMIT_LOGIN,
        "register": settings.RATE_LIMIT_REGISTER,
        "password_change": settings.RATE_LIMIT_PASSWORD_CHANGE,
        "refresh": settings.RATE_LIMIT_REFRESH,
    }


def _maybe_switch_to_redis(settings: Any) -> None:
    """Cambia el limiter de módulo a almacenamiento Redis cuando es posible.

    Comprueba si ``settings.REDIS_URL`` apunta a una URL distinta de memoria y
    después intenta un ``PING``. Si funciona, el ``limiter`` de módulo se
    reconstruye con ``storage_uri=settings.REDIS_URL``. Si falla, se registra
    una advertencia y se conserva el backend en memoria.

    Se llama una sola vez al arrancar desde ``configure_rate_limiter``.
    """
    redis_url: str = getattr(settings, "REDIS_URL", "")
    if not redis_url or redis_url == "memory://" or redis_url.startswith("memory://"):
        return  # Mantiene el backend en memoria — sin configuración de Redis

    global limiter
    try:
        import asyncio

        from redis.asyncio import Redis as AsyncRedis

        # Usa un event loop nuevo para la sonda de arranque (todavía no
        # estamos dentro de un contexto async).
        loop = asyncio.new_event_loop()
        try:
            probe = AsyncRedis.from_url(redis_url, socket_connect_timeout=2)
            # `AsyncRedis.ping()` es awaitable; redis-py comparte un stub con
            # su cliente sync, lo que amplía el tipo de retorno a `bool | Awaitable`.
            loop.run_until_complete(cast(Awaitable[bool], probe.ping()))
            loop.run_until_complete(probe.aclose())
        except Exception as err:
            log.warning(
                "Redis error: {err}",
                err=err,
            )
            raise  # Se relanza para que el except externo active el fallback a memoria
        finally:
            loop.close()

        # Redis es accesible — se cambia el limiter a almacenamiento Redis.
        limiter = Limiter(
            key_func=get_client_ip,
            storage_uri=redis_url,
            default_limits=[settings.RATE_LIMIT_DEFAULT] if settings.ENABLE_RATE_LIMIT else [],
        )
        log.info(
            "Rate limiter switched to Redis backend: {url}",
            url=redis_url,
        )
    except Exception as exc:
        log.warning(
            "Redis unreachable for rate limiter, falling back to in-memory: {exc}",
            exc=exc,
        )


def configure_rate_limiter(app: Any) -> Limiter:
    """Asocia el Limiter de módulo a la aplicación FastAPI.

    En modo desarrollo usa el almacenamiento en memoria por defecto.
    En producción/staging, cambia a almacenamiento Redis cuando ``REDIS_URL``
    está configurada y es accesible. Si falla, vuelve al almacenamiento en memoria.

    Args:
        app: Instancia de la aplicación FastAPI.
        settings: Configuración de la aplicación con el rate limit y REDIS_URL.

    Returns:
        La instancia del Limiter de módulo.
    """
    # ── Detección automática del backend Redis ─────────────────────────────
    _maybe_switch_to_redis(settings)

    app.state.limiter = limiter
    app.add_middleware(SlowAPIMiddleware)  # type: ignore[arg-type]
    return limiter
