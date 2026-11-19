"""Tests for PaymentConfirmationEmailHandler.

Verifies the handler sends a confirmation email to the tenant owner
when an APPROVED PaymentReceived event is processed, and handles all
edge cases gracefully per the spec.
"""

from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.auth.domain.entities._user_entity import UserEntity
from src.auth.domain.entities._user_role import UserRole
from src.auth.domain.repositories.users_repository_port import IUserRepository
from src.billing.domain.events.payment_events import PaymentReceived
from src.billing.infrastructure.events.handlers.payment_confirmation_email_handler import (
    PaymentConfirmationEmailHandler,
)
from src.common.application.ports.email_notifier import IEmailNotifier


class TestPaymentConfirmationEmailHandler:
    """PaymentConfirmationEmailHandler sends confirmation email on APPROVED."""

    def setup_method(self) -> None:
        self.user_repo = MagicMock(spec=IUserRepository)
        self.user_repo.list = AsyncMock()
        self.email_notifier = MagicMock(spec=IEmailNotifier)
        self.handler = PaymentConfirmationEmailHandler(
            user_repo=self.user_repo,
            email_notifier=self.email_notifier,
        )

    @pytest.mark.asyncio
    @patch("src.billing.infrastructure.events.handlers.payment_confirmation_email_handler.log")
    async def test_sends_email_to_owner_on_approved_payment(
        self,
        mock_log: MagicMock,
    ) -> None:
        # sourcery skip: class-extract-method
        """Scenario 1: APPROVED payment -> email to owner with correct content."""
        # Arrange
        tenant_id = uuid4()
        owner = UserEntity(
            id=uuid4(),
            name="Juan Pérez",
            dni="12345678",
            email="owner@example.com",
            role=UserRole.OWNER,
            tenant_id=tenant_id,
            created_at=datetime.now(timezone.utc),
        )
        self.user_repo.list.return_value = ([owner], 1, False)

        payment_id = uuid4()
        event = PaymentReceived(
            aggregate_id=payment_id,
            payment_id=payment_id,
            amount=Decimal("1500.00"),
            tenant_id=tenant_id,
            plan_type="pro",
            next_billing_date=datetime(2025, 8, 1, tzinfo=timezone.utc),
        )

        # Act
        await self.handler(event)

        # Assert - repo queried with correct params
        self.user_repo.list.assert_awaited_once_with(
            tenant_id=tenant_id,
            role=UserRole.OWNER,
            per_page=1,
        )
        # Assert - email sent with correct subject/body content
        self.email_notifier.send.assert_called_once()
        call_kwargs = self.email_notifier.send.call_args.kwargs
        assert call_kwargs["to"] == ["owner@example.com"]
        assert call_kwargs["subject"] == "Pago confirmado - El Rodeo"
        assert "$1500.00" in call_kwargs["body"]
        assert "pro" in call_kwargs["body"]
        assert "01/08/2025" in call_kwargs["body"]
        assert "Juan Pérez" in call_kwargs["body"]

    @pytest.mark.asyncio
    async def test_no_email_when_tenant_id_not_set(self) -> None:
        """Scenario 2: non-APPROVED (tenant_id None) -> no email."""
        # Arrange
        event = PaymentReceived(
            aggregate_id=uuid4(),
            payment_id=uuid4(),
            amount=Decimal("1500.00"),
            tenant_id=None,
        )

        # Act
        await self.handler(event)

        # Assert
        self.user_repo.list.assert_not_awaited()
        self.email_notifier.send.assert_not_called()

    @pytest.mark.asyncio
    @patch("src.billing.infrastructure.events.handlers.payment_confirmation_email_handler.log")
    async def test_owner_not_found_logs_warning_and_skips(
        self,
        mock_log: MagicMock,
    ) -> None:
        # sourcery skip: class-extract-method
        """Scenario 3: owner not found -> log warning, skip email."""
        # Arrange
        tenant_id = uuid4()
        self.user_repo.list.return_value = ([], 0, False)

        event = PaymentReceived(
            aggregate_id=uuid4(),
            payment_id=uuid4(),
            amount=Decimal("1500.00"),
            tenant_id=tenant_id,
        )

        # Act
        await self.handler(event)

        # Assert
        self.email_notifier.send.assert_not_called()
        mock_log.warning.assert_called_once()
        warning_args = mock_log.warning.call_args
        warning_text = str(warning_args)
        assert str(tenant_id) in warning_text

    @pytest.mark.asyncio
    @patch("src.billing.infrastructure.events.handlers.payment_confirmation_email_handler.log")
    async def test_email_failure_logs_error_and_does_not_crash(
        self,
        mock_log: MagicMock,
    ) -> None:
        # sourcery skip: class-extract-method
        """Scenario 4: email fails -> log error, handler returns no crash."""
        # Arrange
        tenant_id = uuid4()
        owner = UserEntity(
            id=uuid4(),
            name="Juan Pérez",
            dni="12345678",
            email="owner@example.com",
            role=UserRole.OWNER,
            tenant_id=tenant_id,
            created_at=datetime.now(timezone.utc),
        )
        self.user_repo.list.return_value = ([owner], 1, False)
        self.email_notifier.send.side_effect = Exception("SMTP connection failed")

        payment_id = uuid4()
        event = PaymentReceived(
            aggregate_id=payment_id,
            payment_id=payment_id,
            amount=Decimal("1500.00"),
            tenant_id=tenant_id,
        )

        # Act - should NOT raise
        await self.handler(event)

        # Assert
        mock_log.exception.assert_called_once()
        exception_args = mock_log.exception.call_args
        exception_text = str(exception_args)
        assert str(payment_id) in exception_text
        self.email_notifier.send.assert_called_once()
