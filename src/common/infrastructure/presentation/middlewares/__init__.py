from fastapi import FastAPI

from src.common.infrastructure.core import settings
from src.common.infrastructure.presentation.middlewares.body_size_limit import configure_body_size_limit
from src.common.infrastructure.presentation.middlewares.compresion import configure_compression_body

# Middleware de observabilidad — solo se añade cuando OBSERVABILITY_MIDDLEWARE_ENABLED=True
from src.common.infrastructure.presentation.middlewares.correlation_id import configure_correlation_id_middleware
from src.common.infrastructure.presentation.middlewares.cors import configure_cors
from src.common.infrastructure.presentation.middlewares.rate_limiter import configure_rate_limiter
from src.common.infrastructure.presentation.middlewares.request_logging import configure_request_logging_middleware
from src.common.infrastructure.presentation.middlewares.security_headers import configure_security_headers
from src.common.infrastructure.presentation.middlewares.trusted_host import configure_trusted_host


def configure_middlewares(app: FastAPI):
    """Registra todos los middleware en el orden correcto.

    Orden (de fuera hacia dentro):
        1. TrustedHost — valida la cabecera Host (antes de procesar cualquier cuerpo)
        2. BodySizeLimit — rechaza payloads demasiado grandes antes de leer el cuerpo
        3. CORS — gestiona el preflight de OPTIONS
        4. Rate Limiter — límites por IP+endpoint (slowapi)
        5. Security Headers — inyecta las cabeceras de seguridad en cada response
        6. Correlation ID — establece el contextvar ``X-Request-ID`` (observabilidad)
        7. Request Logging — registra el método y la ruta antes, y la duración después
        8. GZip — comprime el cuerpo de la response
    """
    # 1. Trusted Host — el más externo, valida la cabecera Host antes que nada
    configure_trusted_host(app)

    # 2. Body Size Limit — rechaza payloads demasiado grandes antes de leer el cuerpo
    configure_body_size_limit(app)

    # 3. CORS — gestiona el preflight de OPTIONS
    configure_cors(app)

    # 4. Rate Limiter — middleware de slowapi (registrado dentro de configure_rate_limiter)
    configure_rate_limiter(app)

    # 5. Security Headers — a nivel ASGI, se ejecuta después del Rate Limiter
    configure_security_headers(app)

    # 6. Correlation ID — a nivel ASGI, se ejecuta después de Security Headers
    if settings.OBSERVABILITY_MIDDLEWARE_ENABLED:
        configure_correlation_id_middleware(app)

    # 7. Request Logging — a nivel ASGI, se ejecuta después del Correlation ID
    if settings.OBSERVABILITY_MIDDLEWARE_ENABLED:
        configure_request_logging_middleware(app)

    # 8. GZip — compresión (el más interno)
    configure_compression_body(app)
