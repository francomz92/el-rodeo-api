"""Unit tests for WebhookSubscriptionService.

These tests verify that the service uses domain exceptions instead of
HTTPException, matching the spec requirement that service-layer code
must use domain exceptions (NotFoundError) and let infrastructure
errors bubble up to the server_exception_handler.
"""

from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest

from src.common.application.services.webhook_subscription_service import (
    WebhookSubscriptionService,
)
from src.common.domain.exceptions import NotFoundError
from src.common.infrastructure.persistence.models.webhook_subscription import (
    WebhookSubscription,
)
from src.common.infrastructure.security.fernet_engine import (
    FernetEncryptionError,
)


@pytest.fixture
def tenant_id() -> UUID:
    return uuid4()


@pytest.fixture
def subscription_id() -> UUID:
    return uuid4()


@pytest.fixture
def mock_sub(tenant_id: UUID, subscription_id: UUID) -> WebhookSubscription:
    return WebhookSubscription(
        id=subscription_id,
        tenant_id=tenant_id,
        url="https://example.com/webhook",
        secret="encrypted-secret-value",
        subscribed_events=["payment.received"],
        is_active=True,
        failure_count=0,
    )


@pytest.fixture
def mock_uow() -> MagicMock:
    uow = MagicMock()
    repo = MagicMock()
    repo.get_by_id = AsyncMock()
    repo.create = AsyncMock()
    repo.list_by_tenant = AsyncMock()
    repo.update = AsyncMock()
    repo.delete = AsyncMock()
    uow.get_repository = MagicMock(return_value=repo)
    uow.commit = AsyncMock()
    uow.refresh = AsyncMock()
    return uow


@pytest.fixture
def service(mock_uow: MagicMock) -> WebhookSubscriptionService:
    # Production wiring (dependencies/webhooks.py) injects a FernetEngine.
    from src.common.infrastructure.security.fernet_engine import FernetEngine

    return WebhookSubscriptionService(uow=mock_uow, secret_cipher=FernetEngine())


class TestGetByIdForTenant:
    """get_by_id_for_tenant — must raise NotFoundError, not HTTPException."""

    @pytest.mark.asyncio
    async def test_raises_not_found_error_when_sub_is_none(
        self,
        service: WebhookSubscriptionService,
        mock_uow: MagicMock,
        subscription_id: UUID,
        tenant_id: UUID,
    ) -> None:
        """Repo returns None → raises NotFoundError (not HTTPException)."""
        repo = mock_uow.get_repository.return_value
        repo.get_by_id.return_value = None

        with pytest.raises(NotFoundError) as exc_info:
            await service.get_by_id_for_tenant(subscription_id, tenant_id)

        assert "no existe" in str(exc_info.value.message).lower()

    @pytest.mark.asyncio
    async def test_raises_not_found_error_when_tenant_mismatch(
        self,
        service: WebhookSubscriptionService,
        mock_uow: MagicMock,
        mock_sub: WebhookSubscription,
        subscription_id: UUID,
        tenant_id: UUID,
    ) -> None:
        """Repo returns sub with different tenant_id → raises NotFoundError."""
        repo = mock_uow.get_repository.return_value
        # Give the sub a different tenant_id
        mock_sub.tenant_id = uuid4()
        repo.get_by_id.return_value = mock_sub

        with pytest.raises(NotFoundError) as exc_info:
            await service.get_by_id_for_tenant(subscription_id, tenant_id)

        assert "no existe" in str(exc_info.value.message).lower()

    @pytest.mark.asyncio
    async def test_lets_fernet_encryption_error_bubble(
        self,
        service: WebhookSubscriptionService,
        mock_uow: MagicMock,
        mock_sub: WebhookSubscription,
        subscription_id: UUID,
        tenant_id: UUID,
    ) -> None:
        """FernetEncryptionError is NOT caught — bubbles to server handler."""

        from src.common.infrastructure.security.fernet_engine import FernetEngine

        repo = mock_uow.get_repository.return_value
        repo.get_by_id.return_value = mock_sub

        # Patch decrypt_secret to raise FernetEncryptionError
        original_decrypt = FernetEngine.decrypt_secret

        def _raise_fernet_error(*args, **kwargs):
            raise FernetEncryptionError("Decryption failed — key mismatch")

        FernetEngine.decrypt_secret = _raise_fernet_error

        try:
            with pytest.raises(FernetEncryptionError):
                await service.get_by_id_for_tenant(subscription_id, tenant_id)
        finally:
            FernetEngine.decrypt_secret = original_decrypt
