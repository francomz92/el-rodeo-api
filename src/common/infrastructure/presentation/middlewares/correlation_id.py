"""Middleware ASGI de correlation ID.

Lee ``X-Request-ID`` de las cabeceras del request entrante. Si está presente y
es válido (máximo 64 caracteres, solo alfanuméricos y guiones) se reutiliza el
valor; en caso contrario se genera una nueva cadena UUID en hexadecimal. El ID
se guarda en el contextvar ``correlation_id`` para que esté disponible durante
todo el ciclo de vida del request y se devuelve en la cabecera ``X-Request-ID``
de la response.

Debe colocarse lo antes posible en la cadena de middleware para que todo el
middleware posterior y los handlers de rutas tengan acceso al correlation ID.
"""

import re
from typing import Any

from fastapi import FastAPI

from src.common.infrastructure.adapters.correlation import reset_correlation_id, set_correlation_id

# Patrón de validación: alfanumérico y guiones, máximo 64 caracteres.
_VALID_CID_RE = re.compile(r"^[a-zA-Z0-9\-]{1,64}$")


class CorrelationIdMiddleware:
    """Middleware ASGI que gestiona los correlation ID de los requests.

    Uso::

        app.add_middleware(CorrelationIdMiddleware)
    """

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # ── Extrae o genera el correlation ID ───────────────────────────────
        headers = {}
        for k, v in scope.get("headers", []):
            try:
                headers[k.decode()] = v.decode()
            except UnicodeDecodeError:
                pass  # Omite los bytes de cabecera mal formados
        raw_request_id = headers.get("x-request-id", "").strip()

        # Valida: solo alfanumérico y guiones, máximo 64 caracteres.
        # Si no es válido o falta, se deja que set_correlation_id() genere un UUID nuevo.
        if raw_request_id and _VALID_CID_RE.match(raw_request_id):
            cid, token = set_correlation_id(raw_request_id)
        else:
            cid, token = set_correlation_id()  # genera un UUID en hexadecimal

        # ── Envuelve send para inyectar X-Request-ID en las cabeceras ──────
        async def send_with_cid(message: dict) -> None:
            if message["type"] == "http.response.start":
                resp_headers = list(message.get("headers", []))
                resp_headers.append((b"x-request-id", cid.encode()))
                message["headers"] = resp_headers
            await send(message)

        try:
            await self.app(scope, receive, send_with_cid)
        finally:
            reset_correlation_id(token)


def configure_correlation_id_middleware(app: FastAPI) -> None:
    app.add_middleware(CorrelationIdMiddleware)
