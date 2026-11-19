"""Tests for MercadoPago status mappers."""

import pytest

from src.billing.domain.constants.subscriptions import SubscriptionStatus
from src.billing.domain.exceptions import PaymentGatewayError
from src.billing.infrastructure.adapters.payment_gateway.mappers import (
    map_mp_subscription_status,
    map_subscription_status_to_mp,
)


class TestMapMpSubscriptionStatus:
    """Task 1.6: map_mp_subscription_status maps MP statuses correctly."""

    @pytest.mark.parametrize(
        ("mp_status", "expected"),
        [
            ("authorized", SubscriptionStatus.ACTIVE),
            ("cancelled", SubscriptionStatus.CANCELED),
            ("paused", SubscriptionStatus.PAUSED),
            # Fase 4 #4 (L14): "pending" carries no authority over the local
            # status; None means "keep the local status" (prevents an ACTIVE
            # subscription being downgraded to TRIAL by a pending preapproval).
            ("pending", None),
        ],
    )
    def test_maps_known_statuses(self, mp_status: str, expected: SubscriptionStatus) -> None:
        assert map_mp_subscription_status(mp_status) == expected

    def test_unknown_status_raises_error(self) -> None:
        with pytest.raises(PaymentGatewayError, match="Estado de suscripción de MercadoPago desconocido"):
            map_mp_subscription_status("unknown_status")


class TestMapSubscriptionStatusToMp:
    """F2-5 map #15 (odd/tasks/billing-refactor.md): the domain→gateway spelling
    lives in the mapper, so the cancel state is written as MP's "cancelled"
    (double l) while the domain enum keeps "canceled"."""

    def test_cancel_uses_the_gateway_spelling(self) -> None:
        assert map_subscription_status_to_mp(SubscriptionStatus.CANCELED) == "cancelled"

    def test_round_trip_through_both_mappers(self) -> None:
        wire_value = map_subscription_status_to_mp(SubscriptionStatus.CANCELED)
        assert map_mp_subscription_status(wire_value) == SubscriptionStatus.CANCELED

    def test_domain_status_without_gateway_spelling_raises(self) -> None:
        with pytest.raises(PaymentGatewayError, match="no tiene equivalente en MercadoPago"):
            map_subscription_status_to_mp(SubscriptionStatus.PAST_DUE)
