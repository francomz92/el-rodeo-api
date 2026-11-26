"""Tests for billing domain exceptions."""

import json

from fastapi.responses import JSONResponse

from src.billing.domain.exceptions import (
    PaymentGatewayError,
    PlanNotChangeableError,
    PlanRequiredError,
    QuotaExceededException,
)
from src.common.domain.exceptions import NotFoundError
from src.common.infrastructure.presentation.middlewares.exceptions_handlers.domain_errors import (
    domain_exception_handler,
)


class TestQuotaExceededException:
    """Task 1.10: QuotaExceededException."""

    def test_construct_with_message_and_params(self) -> None:
        exc = QuotaExceededException(
            resource_name="animals",
            limit=50,
            current_usage=60,
        )
        assert exc.resource_name == "animals"
        assert exc.limit == 50
        assert exc.current_usage == 60
        assert str(exc) == "Cuota 'animals' excedida: 60 en uso, límite 50"

    def test_is_exception(self) -> None:
        exc = QuotaExceededException(
            resource_name="animals",
            limit=50,
            current_usage=60,
        )
        assert isinstance(exc, Exception)

    def test_default_message_format(self) -> None:
        exc = QuotaExceededException(
            resource_name="users",
            limit=5,
            current_usage=10,
        )
        assert str(exc) == "Cuota 'users' excedida: 10 en uso, límite 5"


class TestQuotaExceededStatusMapping:
    """S3 (odd/tasks/quota-enforcement.md): the quota rejection is 409.

    The plan limit is a business contract with the client (read-only mode over
    the limit), not a transient throttle, so it must not share slowapi's 429.
    """

    def test_handler_maps_quota_exceeded_to_409(self) -> None:
        exc = QuotaExceededException(
            resource_name="animals",
            limit=15,
            current_usage=15,
        )

        response = domain_exception_handler(None, exc)  # type: ignore[arg-type]

        assert response.status_code == 409

    def test_handler_payload_keeps_resource_limit_and_usage(self) -> None:
        exc = QuotaExceededException(
            resource_name="animals",
            limit=15,
            current_usage=15,
        )

        response = domain_exception_handler(None, exc)  # type: ignore[arg-type]

        payload = json.loads(bytes(response.body).decode())
        assert payload["success"] is False
        assert payload["error"]["code"] == "quota_exceeded_error"
        assert payload["error"]["message"] == "Cuota 'animals' excedida: 15 en uso, límite 15"
        assert payload["error"]["details"] == []

    def test_handler_keeps_the_other_domain_statuses(self) -> None:
        """PRESERVE: the status mapping shared with every domain error holds."""
        assert domain_exception_handler(None, NotFoundError("missing")).status_code == 404  # type: ignore[arg-type]
        assert domain_exception_handler(None, PlanRequiredError("reports.export")).status_code == 403  # type: ignore[arg-type]


class TestPaymentGatewayErrorStatusSplit:
    """F2-4 map #6 (odd/tasks/billing-refactor.md): one status concept per attribute.

    ``status_code`` is the RESPONSE-mapping attribute consumed by the standard
    domain-error handler (the same role ``PlanNotChangeableError.status_code``
    plays); ``upstream_status`` carries the gateway's HTTP status; the ``0``
    sentinel marks transport failures with no upstream response.
    """

    def test_response_and_upstream_status_are_independent(self) -> None:
        exc = PaymentGatewayError(message="boom", status_code=401, upstream_status=504)
        assert exc.status_code == 401
        assert exc.upstream_status == 504

    def test_defaults_leave_both_statuses_unset(self) -> None:
        exc = PaymentGatewayError(message="boom")
        assert exc.status_code is None
        assert exc.upstream_status is None

    def test_transport_sentinel_is_named_zero_and_falsy(self) -> None:
        """The historical ``status_code=0`` sentinel has a name and stays falsy,
        so the handler keeps falling back to the error-code mapping (502)."""
        assert PaymentGatewayError.NO_RESPONSE_STATUS == 0
        exc = PaymentGatewayError(
            message="timeout",
            status_code=PaymentGatewayError.NO_RESPONSE_STATUS,
        )
        assert not exc.status_code

    def test_handler_uses_response_status_when_set(self) -> None:
        exc = PaymentGatewayError(message="bad signature", status_code=401)
        response = domain_exception_handler(None, exc)  # type: ignore[arg-type]
        assert response.status_code == 401

    def test_handler_falls_back_to_error_code_mapping_for_sentinel(self) -> None:
        exc = PaymentGatewayError(
            message="timeout",
            status_code=PaymentGatewayError.NO_RESPONSE_STATUS,
        )
        response = domain_exception_handler(None, exc)  # type: ignore[arg-type]
        assert response.status_code == 502  # payment_gateway_error -> 502

    def test_handler_falls_back_when_no_status(self) -> None:
        exc = PaymentGatewayError(message="no exchange happened")
        response = domain_exception_handler(None, exc)  # type: ignore[arg-type]
        assert response.status_code == 502

    def test_plan_not_changeable_keeps_class_level_422(self) -> None:
        """PRESERVE: PlanNotChangeableError.status_code stays a class attribute."""
        assert PlanNotChangeableError.status_code == 422
        assert PlanNotChangeableError("nope").status_code == 422


class TestPlanRequiredError:
    """S3 (odd/tasks/pro-feature-gate.md): 403 + distinguishable error code."""

    def test_error_code_is_plan_required(self) -> None:
        assert PlanRequiredError("report lab").error_code == "plan_required_error"

    def test_default_message_names_the_required_plan(self) -> None:
        exc = PlanRequiredError("report lab", plan_name="PRO")
        assert str(exc) == "Esta funcionalidad requiere el plan PRO"

    def test_details_carry_actual_and_required_plan_on_plan_type_field(self) -> None:
        exc = PlanRequiredError("report lab", plan_name="PRO", current_plan="free")
        assert exc.details == [
            {"field": "plan_type", "message": "actual: free, requerido: pro"}
        ]

    def test_details_omit_actual_plan_when_current_plan_is_unknown(self) -> None:
        exc = PlanRequiredError("report lab", plan_name="PRO")
        assert exc.details == [
            {"field": "plan_type", "message": "requerido: pro"}
        ]

    def test_handler_maps_it_to_403(self) -> None:
        response = domain_exception_handler(None, PlanRequiredError("report lab"))  # type: ignore[arg-type]
        assert response.status_code == 403

    def test_handler_serializes_the_plan_required_envelope(self) -> None:
        import json

        response = domain_exception_handler(None, PlanRequiredError("report lab", plan_name="PRO", current_plan="free"))  # type: ignore[arg-type]
        assert isinstance(response, JSONResponse)
        payload = json.loads(bytes(response.body).decode())
        assert payload["success"] is False
        assert payload["error"]["code"] == "plan_required_error"
        assert payload["error"]["message"] == "Esta funcionalidad requiere el plan PRO"
        assert payload["error"]["details"] == [
            {"field": "plan_type", "message": "actual: free, requerido: pro"}
        ]
