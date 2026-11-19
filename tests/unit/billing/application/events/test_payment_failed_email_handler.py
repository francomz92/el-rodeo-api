"""Tests for PaymentFailedEmailHandler.

Verifies the handler sends a dunning notification email to ADMIN and
OWNER users when a PaymentFailed event is processed, handles dedup,
edge cases gracefully, and that the Celery task has retry configured.
"""

from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from src.auth.domain.entities._user_entity import UserEntity
from src.auth.domain.entities._user_role import UserRole
from src.auth.domain.repositories.users_repository_port import IUserRepository
from src.billing.domain.events.payment_events import PaymentFailed
from src.billing.infrastructure.events.handlers._payment_failed_email_handler import (
    PaymentFailedEmailHandler,
)
from src.common.application.ports.email_notifier import IEmailNotifier


def _make_user(*, user_id=None, name="Test User", email="test@example.com", role=UserRole.ADMIN, tenant_id=None) -> UserEntity:
    """Helper to construct a UserEntity with sensible defaults."""
    return UserEntity(
        id=user_id or uuid4(),
        name=name,
        dni="12345678",
        email=email,
        role=role,
        tenant_id=tenant_id or uuid4(),
        created_at=datetime.now(timezone.utc),
    )


class TestPaymentFailedEmailHandler:
    """PaymentFailedEmailHandler sends dunning email to ADMIN + OWNER users."""

    def setup_method(self) -> None:
        self.user_repo = MagicMock(spec=IUserRepository)
        self.user_repo.list = AsyncMock()
        self.email_notifier = MagicMock(spec=IEmailNotifier)
        self.handler = PaymentFailedEmailHandler(
            user_repo=self.user_repo,
            email_notifier=self.email_notifier,
        )

    @pytest.mark.asyncio
    @patch("src.billing.infrastructure.events.handlers._payment_failed_email_handler.log")
    async def test_sends_email_to_admin_and_owner(self, mock_log: MagicMock) -> None:
        """Scenario: PaymentFailed -> email to ADMIN + OWNER with correct content."""
        # Arrange
        tenant_id = uuid4()
        owner = _make_user(
            user_id=uuid4(),
            name="María García",
            email="owner@example.com",
            role=UserRole.OWNER,
            tenant_id=tenant_id,
        )
        admin = _make_user(
            user_id=uuid4(),
            name="Carlos López",
            email="admin@example.com",
            role=UserRole.ADMIN,
            tenant_id=tenant_id,
        )

        # Handler calls list() twice — once for ADMIN, once for OWNER
        self.user_repo.list.side_effect = [
            ([admin], 1, False),  # ADMIN query result
            ([owner], 1, False),  # OWNER query result
        ]

        event = PaymentFailed(
            aggregate_id=uuid4(),
            payment_id=uuid4(),
            tenant_id=tenant_id,
            subscription_id=uuid4(),
            plan_type="pro",
            amount=Decimal("1500.00"),
            failure_reason="insufficient_funds",
            occurred_at=datetime(2025, 7, 10, tzinfo=timezone.utc),
        )

        # Act
        await self.handler(event)

        # Assert — both roles queried
        assert self.user_repo.list.await_count == 2
        admin_call = self.user_repo.list.await_args_list[0]
        assert admin_call.kwargs["role"] == UserRole.ADMIN
        owner_call = self.user_repo.list.await_args_list[1]
        assert owner_call.kwargs["role"] == UserRole.OWNER

        # Assert — emails sent to both
        assert self.email_notifier.send.call_count == 2
        sent_emails = {call.kwargs["to"][0] for call in self.email_notifier.send.call_args_list}
        assert "owner@example.com" in sent_emails
        assert "admin@example.com" in sent_emails

        # Assert — subject and body content
        for call in self.email_notifier.send.call_args_list:
            kwargs = call.kwargs
            assert kwargs["subject"] == "Pago rechazado — El Rodeo"
            assert "$1500.00" in kwargs["body"]
            assert "10/07/2025" in kwargs["body"]
            assert "PAST_DUE" in kwargs["body"] or "past_due" in kwargs["body"]
            assert "método de pago" in kwargs["body"] or "pago" in kwargs["body"].lower()

    @pytest.mark.asyncio
    @patch("src.billing.infrastructure.events.handlers._payment_failed_email_handler.log")
    async def test_dual_role_user_receives_one_email(self, mock_log: MagicMock) -> None:
        """Scenario: user with ADMIN + OWNER roles receives exactly one email."""
        # Arrange
        tenant_id = uuid4()
        same_user_id = uuid4()

        # Same user appears in both ADMIN and OWNER results
        admin_user = _make_user(
            user_id=same_user_id,
            name="Juan Pérez",
            email="juan@example.com",
            role=UserRole.ADMIN,
            tenant_id=tenant_id,
        )
        owner_user = _make_user(
            user_id=same_user_id,
            name="Juan Pérez",
            email="juan@example.com",
            role=UserRole.OWNER,
            tenant_id=tenant_id,
        )

        self.user_repo.list.side_effect = [
            ([admin_user], 1, False),  # ADMIN query
            ([owner_user], 1, False),  # OWNER query
        ]

        event = PaymentFailed(
            aggregate_id=uuid4(),
            payment_id=uuid4(),
            tenant_id=tenant_id,
            subscription_id=uuid4(),
            plan_type="free",
            amount=Decimal("0.00"),
        )

        # Act
        await self.handler(event)

        # Assert — only ONE email sent (deduped)
        self.email_notifier.send.assert_called_once()
        assert self.email_notifier.send.call_args.kwargs["to"] == ["juan@example.com"]

    @pytest.mark.asyncio
    @patch("src.billing.infrastructure.events.handlers._payment_failed_email_handler.log")
    async def test_no_recipients_logs_warning_and_skips(self, mock_log: MagicMock) -> None:
        """Scenario: no ADMIN/OWNER users -> log warning, skip email."""
        # Arrange
        tenant_id = uuid4()
        self.user_repo.list.side_effect = [
            ([], 0, False),  # ADMIN query — empty
            ([], 0, False),  # OWNER query — empty
        ]

        event = PaymentFailed(
            aggregate_id=uuid4(),
            payment_id=uuid4(),
            tenant_id=tenant_id,
            subscription_id=uuid4(),
            plan_type="pro",
            amount=Decimal("100.00"),
        )

        # Act
        await self.handler(event)

        # Assert
        self.email_notifier.send.assert_not_called()
        mock_log.warning.assert_called_once()
        warning_text = str(mock_log.warning.call_args)
        assert str(tenant_id) in warning_text

    @pytest.mark.asyncio
    @patch("src.billing.infrastructure.events.handlers._payment_failed_email_handler.log")
    async def test_email_failure_logs_error_and_does_not_crash(self, mock_log: MagicMock) -> None:
        """Scenario: email send fails -> log error, handler does not crash."""
        # Arrange
        tenant_id = uuid4()
        owner = _make_user(
            user_id=uuid4(),
            name="Test Owner",
            email="owner@example.com",
            role=UserRole.OWNER,
            tenant_id=tenant_id,
        )
        self.user_repo.list.side_effect = [
            ([], 0, False),  # ADMIN — empty
            ([owner], 1, False),  # OWNER — found
        ]
        self.email_notifier.send.side_effect = Exception("SMTP connection failed")

        payment_id = uuid4()
        event = PaymentFailed(
            aggregate_id=payment_id,
            payment_id=payment_id,
            tenant_id=tenant_id,
            subscription_id=uuid4(),
            plan_type="pro",
            amount=Decimal("100.00"),
        )

        # Act — should NOT raise
        await self.handler(event)

        # Assert
        mock_log.exception.assert_called_once()
        self.email_notifier.send.assert_called_once()

    @pytest.mark.asyncio
    async def test_no_email_when_tenant_id_not_set(self) -> None:
        """Scenario: tenant_id is None -> no email, no queries."""
        # Arrange
        event = PaymentFailed(
            aggregate_id=uuid4(),
            payment_id=uuid4(),
            tenant_id=None,
            subscription_id=uuid4(),
            plan_type="pro",
            amount=Decimal("100.00"),
        )

        # Act
        await self.handler(event)

        # Assert
        self.user_repo.list.assert_not_awaited()
        self.email_notifier.send.assert_not_called()


class TestPaymentFailedEmailContent:
    """Dunning email content includes amount, date, failure reason, PAST_DUE status, and instructions."""

    def setup_method(self) -> None:
        self.user_repo = MagicMock(spec=IUserRepository)
        self.user_repo.list = AsyncMock()
        self.email_notifier = MagicMock(spec=IEmailNotifier)
        self.handler = PaymentFailedEmailHandler(
            user_repo=self.user_repo,
            email_notifier=self.email_notifier,
        )

    @pytest.mark.asyncio
    async def test_email_body_includes_all_required_content(self) -> None:
        """Email body contains: amount, date, failure reason, PAST_DUE, update instructions."""
        # Arrange
        tenant_id = uuid4()
        owner = _make_user(
            user_id=uuid4(),
            name="Juan Pérez",
            email="juan@example.com",
            role=UserRole.OWNER,
            tenant_id=tenant_id,
        )
        self.user_repo.list.side_effect = [
            ([], 0, False),
            ([owner], 1, False),
        ]

        occurred_at = datetime(2025, 7, 10, 14, 30, 0, tzinfo=timezone.utc)
        event = PaymentFailed(
            aggregate_id=uuid4(),
            payment_id=uuid4(),
            tenant_id=tenant_id,
            subscription_id=uuid4(),
            plan_type="pro",
            amount=Decimal("1500.00"),
            failure_reason="insufficient_funds",
            occurred_at=occurred_at,
        )

        # Act
        await self.handler(event)

        # Assert
        body = self.email_notifier.send.call_args.kwargs["body"]
        assert "$1500.00" in body
        assert "10/07/2025" in body
        assert "insufficient_funds" in body
        assert "PAST_DUE" in body or "past_due" in body
        assert "método de pago" in body


class TestDunningCeleryRetry:
    """Celery task used for dunning email has retry configured."""

    def test_send_email_task_has_retry_config(self) -> None:
        """The send_email Celery task has max_retries=3 with exponential backoff."""
        from src.common.infrastructure.workers.email_tasks import send_email

        task = send_email
        assert task.max_retries == 3
        assert task.default_retry_delay >= 60

    def test_send_email_autoretriable_exceptions(self) -> None:
        """send_email autoretriable on SMTPException and OSError."""
        from smtplib import SMTPException

        from src.common.infrastructure.workers.email_tasks import send_email

        task = send_email
        assert SMTPException in task.autoretry_for
        assert OSError in task.autoretry_for
