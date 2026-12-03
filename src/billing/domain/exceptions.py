from src.common.domain.exceptions import DomainError


class BillingError(DomainError):
    """Excepción base para todos los errores del dominio de billing."""

    error_code = "billing_error"


class QuotaExceededException(BillingError):
    error_code = "quota_exceeded_error"

    def __init__(self, resource_name: str, limit: int, current_usage: int) -> None:
        self.resource_name = resource_name
        self.limit = limit
        self.current_usage = current_usage
        message = f"Cuota '{resource_name}' excedida: {current_usage} en uso, límite {limit}"
        super().__init__(message, [])


class PaymentGatewayError(BillingError):
    """Falla de la pasarela de pago que transporta dos conceptos de estado distintos.

    Attributes:
        status_code: Estado HTTP al que se mapea este error en la response de
            NUESTRA API. Lo lee el handler estándar de errores de dominio
            (``domain_errors.py``), el mismo rol de mapeo de response que
            ``PlanNotChangeableError.status_code`` cumple a nivel de clase. Cuando
            es falsy (``None`` o el centinela ``NO_RESPONSE_STATUS``), el handler
            recurre al mapeo por código de error (``payment_gateway_error`` -> 502).
        gateway_error: Mensaje de error crudo reportado por la pasarela, cuando se
            pudo extraer de un cuerpo de response.
        upstream_status: Estado HTTP devuelto por el upstream de la pasarela de pago,
            cuando hubo un intercambio HTTP; ``None`` para fallas de transporte
            (timeout o error de conexión) y para errores lanzados fuera de un
            intercambio con el upstream (por ejemplo, rechazos de firma de webhook).
    """

    error_code = "payment_gateway_error"

    #: Centinela almacenado en ``status_code`` para las fallas de transporte en las
    #: que no existe una response HTTP del upstream. Es falsy, así que el handler
    #: de errores de dominio sigue recurriendo al mapeo por código de error (502).
    NO_RESPONSE_STATUS: int = 0

    def __init__(
        self,
        message: str,
        status_code: int | None = None,
        gateway_error: str | None = None,
        upstream_status: int | None = None,
    ) -> None:
        self.status_code = status_code
        self.gateway_error = gateway_error
        self.upstream_status = upstream_status
        super().__init__(message, [])


# Alias de compatibilidad hacia atrás
MercadoPagoError = PaymentGatewayError


class PlanNotChangeableError(BillingError):
    error_code = "plan_change_error"
    # Conserva el estado del router previo al refactor (422) dentro del envelope
    # estándar de errores de dominio, que de otro modo mapearía este código a 400.
    status_code = 422

    def __init__(self, message: str) -> None:
        super().__init__(message, [])


class PlanRequiredError(BillingError):
    """El plan del tenant no habilita la funcionalidad solicitada.

    La lanza el feature gate de funcionalidades (ver
    ``odd/tasks/pro-feature-gate.md`` S3). El gate falla cerrado: se deniega una
    funcionalidad marcada ``enabled: false`` y también una funcionalidad ausente,
    igual que un tenant cuyo plan no se puede resolver.

    Attributes:
        feature: La clave de funcionalidad requerida (por ejemplo, ````reports.export````).
        plan_name: Nombre legible del plan que otorgaría la funcionalidad, cuando
            el llamador lo conoce.
        current_plan: El plan en el que está el tenant, cuando se conoce.
    """

    error_code = "plan_required_error"

    def __init__(
        self,
        feature: str,
        plan_name: str | None = None,
        current_plan: str | None = None,
    ) -> None:
        self.feature = feature
        self.plan_name = plan_name
        self.current_plan = current_plan
        message = f"Esta funcionalidad requiere el plan {plan_name}" if plan_name else "Esta funcionalidad requiere un plan superior"
        details: list[dict] = []
        if plan_name:
            detail = f"requerido: {plan_name.lower()}"
            if current_plan:
                detail = f"actual: {current_plan.lower()}, {detail}"
            details = [{"field": "plan_type", "message": detail}]
        super().__init__(message, details)
