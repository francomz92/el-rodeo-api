"""Middleware ASGI de logging de requests.

Registra cada request HTTP entrante (método, path, query, IP del cliente, user
agent, correlation ID) en nivel INFO y después captura el código de estado y la
duración de la response, registrando el resultado en el nivel adecuado:

- INFO para responses 2xx
- WARNING para responses 4xx
- ERROR para responses 5xx

Debe colocarse DESPUÉS del middleware de Correlation ID para que el correlation
ID esté disponible al registrar.

Los parámetros de query sensibles (password, token, secret, key, etc.) se
redactan automáticamente — sus valores se reemplazan por ``"***"``.
"""

import time
from typing import Any
from urllib.parse import parse_qs, urlencode

from fastapi import FastAPI

from src.common.infrastructure.adapters.correlation import get_correlation_id
from src.common.infrastructure.core import settings
from src.common.utils import log


def _sanitize_query_string(raw: str) -> str:
    """Analiza y redacta los parámetros de query sensibles y devuelve una cadena segura.

    Reemplaza los valores de los nombres de parámetro sensibles por ``"***"``.
    Los parámetros no sensibles se conservan tal cual.
    """
    if not raw:
        return ""
    parsed = parse_qs(raw, keep_blank_values=True)
    sanitized: dict[str, list[str]] = {}
    sensitive = {k.lower() for k in settings.SANITIZE_QUERY_KEYS}
    for param, values in parsed.items():
        if param.lower() in sensitive:
            sanitized[param] = ["***"] * len(values)
        else:
            sanitized[param] = values
    return urlencode(sanitized, doseq=True)


class RequestLoggingMiddleware:
    """Middleware ASGI que registra los detalles de request/response HTTP.

    Uso::

        app.add_middleware(RequestLoggingMiddleware)
    """

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        # ── Extrae la información del request ───────────────────────────────
        method = scope["method"]
        path = scope["path"]
        raw_query = scope.get("query_string", b"").decode()
        safe_query = _sanitize_query_string(raw_query)
        client = scope.get("client")
        client_ip = client[0] if client else ""
        raw_headers = {k.decode(): v.decode() for k, v in scope.get("headers", [])}
        user_agent = raw_headers.get("user-agent", "")
        cid = get_correlation_id()

        # ── Registra el request entrante ────────────────────────────────────
        log.info(
            "Request: {method} {path}",
            method=method,
            path=path,
            correlation_id=cid,
            client_ip=client_ip,
            user_agent=user_agent,
            query_string=safe_query,
        )

        # ── Captura el tiempo de inicio y el código de estado ───────────────
        start = time.perf_counter()
        status_code: int = 0

        async def send_wrapper(message: dict) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
            await send(message)

        # ── Procesa el request ──────────────────────────────────────────────
        await self.app(scope, receive, send_wrapper)

        # ── Registra la response ────────────────────────────────────────────
        duration_ms = (time.perf_counter() - start) * 1000
        log_msg = f"Response: {method} {path} → {status_code} ({duration_ms:.0f}ms)"
        log_level = "info"
        if status_code >= 500:
            log_level = "error"
        elif status_code >= 400:
            log_level = "warning"
        getattr(log, log_level)(log_msg, correlation_id=cid, status=status_code, duration_ms=duration_ms)


def configure_request_logging_middleware(app: FastAPI) -> None:
    app.add_middleware(RequestLoggingMiddleware)
