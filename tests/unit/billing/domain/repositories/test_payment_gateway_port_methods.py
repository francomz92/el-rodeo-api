"""Tests for IPaymentGateway port — subscription abstract methods."""

from abc import ABC

import pytest

from src.billing.domain.repositories._payment_gateway_port import (
    AuthorizedPaymentResult,
    IPaymentGateway,
    SubscriptionResult,
)


class TestIPaymentGatewaySubscriptionMethods:
    """Task 1.2: New abstract methods on IPaymentGateway."""

    def test_gateway_port_has_subscription_methods(self) -> None:
        """Verify abstract methods exist on the port."""
        methods = [
            "create_subscription",
            "get_subscription",
            "cancel_subscription",
            "update_subscription",
            "get_authorized_payment",
        ]
        for method_name in methods:
            assert hasattr(IPaymentGateway, method_name)
            method = getattr(IPaymentGateway, method_name)
            assert getattr(method, "__isabstractmethod__", False), f"{method_name} should be abstract"

    def test_concrete_implementation_requires_all_methods(self) -> None:
        """A partial implementation should fail with TypeError."""

        class PartialGateway(IPaymentGateway):
            async def create_preference(self, *a, **kw):
                pass

            async def get_payment(self, *a, **kw):
                pass

            async def refund(self, *a, **kw):
                pass

            def validate_signature(self, *a, **kw):
                pass

            async def create_subscription(self, *a, **kw):
                pass

        with pytest.raises(TypeError):
            PartialGateway()  # type: ignore[abstract]

    def test_can_implement_all_subscription_methods(self) -> None:
        """A complete implementation should work."""

        class FullGateway(IPaymentGateway):
            async def create_preference(self, *a, **kw):
                pass

            async def get_payment(self, *a, **kw):
                pass

            async def refund(self, *a, **kw):
                pass

            def validate_signature(self, *a, **kw):
                pass

            async def create_subscription(self, *a, **kw):
                return SubscriptionResult(id="x", status="authorized")

            async def get_subscription(self, gateway_subscription_id: str):
                return SubscriptionResult(id=gateway_subscription_id, status="authorized")

            async def cancel_subscription(self, gateway_subscription_id: str):
                pass

            async def update_subscription(self, gateway_subscription_id: str, data: dict):
                return SubscriptionResult(id=gateway_subscription_id, status="authorized")

            async def get_authorized_payment(self, authorized_payment_id: str):
                return AuthorizedPaymentResult(id=authorized_payment_id, status="approved", preapproval_id=authorized_payment_id)

        gateway = FullGateway()
        assert isinstance(gateway, IPaymentGateway)
        assert isinstance(gateway, ABC)
