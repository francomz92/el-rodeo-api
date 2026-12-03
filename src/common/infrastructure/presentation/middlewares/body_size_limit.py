"""Middleware ASGI de límite de tamaño del cuerpo.

Comprueba la cabecera ``Content-Length`` de los requests HTTP entrantes contra
un máximo configurable. Devuelve ``413 Payload Too Large`` cuando el cuerpo
supera el límite.

Debe colocarse al principio de la cadena de middleware (después de TrustedHost
y antes de que el middleware siguiente lea el cuerpo) para rechazar los
payloads demasiado grandes antes de que se procesen.
"""

from fastapi import FastAPI
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.status import HTTP_400_BAD_REQUEST, HTTP_413_CONTENT_TOO_LARGE
from starlette.types import ASGIApp, Receive, Scope, Send

from src.common.infrastructure.adapters.correlation import get_correlation_id
from src.common.infrastructure.adapters.http.output.errors import (
    ErrorPayloadSchema,
    StandardErrorResponse,
)
from src.common.infrastructure.core import settings as app_settings
from src.common.utils import log
from src.common.utils.date_utils import get_current_datetime


class BodySizeLimitMiddleware:
    """Middleware ASGI que rechaza los requests con cuerpos demasiado grandes.

    Comprueba la cabecera ``Content-Length`` contra un tamaño máximo
    configurable. Devuelve 413 Payload Too Large con el formato estándar de
    respuesta de error cuando se supera el límite.

    Uso::

        app.add_middleware(BodySizeLimitMiddleware, max_size=10_485_760)
    """

    def __init__(self, app: ASGIApp, max_size: int) -> None:
        self.app = app
        self.max_size = max_size

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        content_length = headers.get("content-length")

        if content_length is not None:
            try:
                parsed_length = int(content_length)
            except ValueError:
                cid = get_correlation_id()
                log.warning(
                    "Invalid Content-Length header: {value}",
                    value=content_length,
                    path=str(scope.get("path", "")),
                    correlation_id=cid,
                )
                response = StandardErrorResponse(
                    success=False,
                    error=ErrorPayloadSchema(
                        code="bad_request",
                        message="Cabecera Content-Length no válida",
                    ),
                    timestamp=get_current_datetime().isoformat(),
                )
                json_response = JSONResponse(
                    status_code=HTTP_400_BAD_REQUEST,
                    content=response.model_dump(),
                )
                await json_response(scope, receive, send)
                return
            if parsed_length > self.max_size:
                cid = get_correlation_id()
                log.warning(
                    "Request body too large: {size} bytes (max {max})",
                    size=content_length,
                    max=self.max_size,
                    path=str(scope.get("path", "")),
                    correlation_id=cid,
                )
                response = StandardErrorResponse(
                    success=False,
                    error=ErrorPayloadSchema(
                        code="request_entity_too_large",
                        message=f"El cuerpo de la solicitud supera el tamaño máximo permitido de {self.max_size} bytes",
                    ),
                    timestamp=get_current_datetime().isoformat(),
                )
                json_response = JSONResponse(
                    status_code=HTTP_413_CONTENT_TOO_LARGE,
                    content=response.model_dump(),
                )
                await json_response(scope, receive, send)
                return

        await self.app(scope, receive, send)


def configure_body_size_limit(app: FastAPI) -> None:
    app.add_middleware(
        BodySizeLimitMiddleware,
        max_size=app_settings.MAX_REQUEST_BODY_SIZE,
    )  # type: ignore[arg-type]
