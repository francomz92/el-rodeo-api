"""Middleware ASGI de cabeceras de seguridad.

Inyecta cabeceras de endurecimiento de seguridad (CSP, HSTS, XFO, nosniff, etc.)
en cada response HTTP. Configurable mediante la configuración de la aplicación.
"""

from typing import Any

from src.common.infrastructure.core import settings
from src.common.utils import log

# Cabeceras de seguridad aplicadas a cada response HTTP.
_BASE_HEADERS: dict[str, str] = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "geolocation=(), microphone=(), camera=()",
}


class SecurityHeadersMiddleware:
    """Middleware ASGI que inyecta cabeceras de seguridad en cada response HTTP.

    HSTS solo se añade en entornos distintos de desarrollo.
    La CSP se configura desde settings.CSP_DEFAULT_SRC.

    Debe colocarse DESPUÉS del middleware CORS en la cadena para evitar
    interferencias con las responses de preflight.
    """

    def __init__(self, app: Any) -> None:
        self.app = app
        if not settings.CSP_DIRECTIVES_ENABLED:
            log.warning("CSP_DIRECTIVES_ENABLED is False")

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: dict) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))

                # Añade las cabeceras de seguridad base
                for name, value in _BASE_HEADERS.items():
                    headers.append((name.lower().encode(), value.encode()))

                # CSP (configurable desde la configuración)
                if settings.CSP_DIRECTIVES_ENABLED:
                    directives = getattr(settings, "CSP_DIRECTIVES", None)
                    if directives:
                        csp_value = "; ".join(f"{k} {v}" for k, v in directives.items())
                    else:
                        csp_value = f"default-src {settings.CSP_DEFAULT_SRC}"
                    headers.append((b"content-security-policy", csp_value.encode()))

                # HSTS — solo para entornos distintos de desarrollo
                if not settings.DEBUG:
                    hsts_value = f"max-age={settings.HSTS_MAX_AGE}; includeSubDomains"
                    headers.append((b"strict-transport-security", hsts_value.encode()))

                message["headers"] = headers

            await send(message)

        await self.app(scope, receive, send_with_headers)


def configure_security_headers(app: Any) -> None:
    app.add_middleware(SecurityHeadersMiddleware)
