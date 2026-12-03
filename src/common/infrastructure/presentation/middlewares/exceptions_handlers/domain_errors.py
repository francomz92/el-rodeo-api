from fastapi import Request, status
from fastapi.responses import JSONResponse

from src.common.domain.exceptions import DomainError, ErrorCode
from src.common.infrastructure.adapters.correlation import get_correlation_id
from src.common.infrastructure.adapters.http.output.errors import (
    ErrorDetailSchema,
    ErrorPayloadSchema,
    StandardErrorResponse,
    format_error_location,
)
from src.common.utils import log
from src.common.utils.date_utils import get_current_datetime

_status_code_errors: dict[ErrorCode, int] = {
    "domain_error": status.HTTP_400_BAD_REQUEST,
    "conflict_error": status.HTTP_409_CONFLICT,
    "duplicated_error": status.HTTP_409_CONFLICT,
    "validation_error": status.HTTP_422_UNPROCESSABLE_CONTENT,
    "not_found_error": status.HTTP_404_NOT_FOUND,
    "permission_error": status.HTTP_403_FORBIDDEN,
    "invalid_credentials_error": status.HTTP_401_UNAUTHORIZED,
    "unauthorized_error": status.HTTP_401_UNAUTHORIZED,
    "payment_gateway_error": status.HTTP_502_BAD_GATEWAY,
    "mercadopago_error": status.HTTP_502_BAD_GATEWAY,
    "billing_error": status.HTTP_400_BAD_REQUEST,
    # S3 (odd/tasks/quota-enforcement.md): un límite de plan es un contrato de
    # negocio (el tenant pasa a modo de solo lectura por él), no un throttle
    # transitorio, así que no debe compartir el 429 de slowapi.
    "quota_exceeded_error": status.HTTP_409_CONFLICT,
    "plan_change_error": status.HTTP_400_BAD_REQUEST,
    "plan_required_error": status.HTTP_403_FORBIDDEN,
}


def domain_exception_handler(request: Request, exc: DomainError):
    cid = get_correlation_id()
    log.warning(
        "Domain error: {message}",
        message=str(exc),
        correlation_id=cid,
        code=exc.error_code,
    )
    # Usa el status_code propio de la excepción cuando está disponible (por ejemplo,
    # PaymentGatewayError lleva 401 en fallos de autenticación y 400 en requests
    # inválidos), y recurre al mapeo por código de error para las subclases
    # genéricas de DomainError.
    status_code = getattr(exc, "status_code", None) or _status_code_errors.get(exc.error_code, status.HTTP_500_INTERNAL_SERVER_ERROR)
    details = [
        ErrorDetailSchema(
            field=format_error_location((error.get("field", ""),)),
            message=error.get("message", "Error de validación"),
        )
        for error in exc.details
    ]
    error_response = StandardErrorResponse(
        error=ErrorPayloadSchema(
            code=exc.error_code,
            message=exc.message,
            details=details,
        ),
        timestamp=get_current_datetime().isoformat(),
    )
    return JSONResponse(
        status_code=status_code,
        content=error_response.model_dump(),
    )
