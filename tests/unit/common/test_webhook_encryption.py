"""Tests for webhook secret encryption at rest.

Verifies that webhook secrets are encrypted when stored and decrypted
when read for dispatch.
"""

from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from src.common.infrastructure.security.fernet_engine import FernetEngine

pytestmark = pytest.mark.asyncio


class TestWebhookServiceEncryption:
    """WebhookSubscriptionService encrypts secrets on write and decrypts on read."""

    async def test_create_encrypts_secret(self) -> None:
        """create() stores an encrypted secret (not plaintext)."""
        from src.common.application.services.webhook_subscription_service import (
            WebhookSubscriptionService,
        )
        from src.common.infrastructure.persistence.models.webhook_subscription import (
            WebhookSubscription,
        )

        uow = MagicMock()
        repo = AsyncMock()
        uow.get_repository.return_value = repo
        uow.commit = AsyncMock()
        uow.refresh = AsyncMock()

        created_sub = WebhookSubscription(
            tenant_id=uuid4(),
            url="https://example.com/webhook",
            secret="placeholder",
            subscribed_events=["user.created"],
        )
        repo.create.return_value = created_sub

        service = WebhookSubscriptionService(uow=uow, secret_cipher=FernetEngine())
        result = await service.create(
            tenant_id=uuid4(),
            url="https://example.com/webhook",
            subscribed_events=["user.created"],
        )

        # The repo.create was called — verify the secret passed was encrypted
        create_call = repo.create.call_args
        stored_sub = create_call[0][0]
        assert stored_sub.secret != result.secret  # stored is encrypted
        # The stored value should be decryptable
        decrypted = FernetEngine.decrypt_secret(stored_sub.secret)
        assert decrypted == result.secret  # decrypted matches returned value

    async def test_get_by_id_for_tenant_returns_decrypted_secret(self) -> None:
        """get_by_id_for_tenant() returns the model with decrypted secret."""
        from src.common.application.services.webhook_subscription_service import (
            WebhookSubscriptionService,
        )
        from src.common.infrastructure.persistence.models.webhook_subscription import (
            WebhookSubscription,
        )

        tenant_id = uuid4()
        sub_id = uuid4()
        plain_secret = "my-plain-secret-value"
        encrypted_secret = FernetEngine.encrypt_secret(plain_secret)

        sub = WebhookSubscription(
            id=sub_id,
            tenant_id=tenant_id,
            url="https://example.com/webhook",
            secret=encrypted_secret,
            subscribed_events=["user.created"],
        )

        uow = MagicMock()
        uow.__aenter__.return_value = uow
        uow.__aexit__ = AsyncMock()
        repo = AsyncMock()
        repo.get_by_id.return_value = sub
        uow.get_repository.return_value = repo

        service = WebhookSubscriptionService(uow=uow, secret_cipher=FernetEngine())
        result = await service.get_by_id_for_tenant(sub_id, tenant_id)

        assert result.secret == plain_secret


class TestWebhookDispatchDecryption:
    """WebhookDispatcher receives decrypted secret for HMAC signing."""

    async def test_dispatch_uses_plaintext_secret(self) -> None:
        """Dispatcher receives decrypted secret and signs correctly."""
        import hashlib
        import hmac
        import json

        from httpx import AsyncClient

        from src.common.infrastructure.events.webhook_dispatcher import (
            WebhookDispatcher,
        )

        client = AsyncMock(spec=AsyncClient)
        client.post = AsyncMock(return_value=MagicMock(is_success=True, status_code=200))
        dispatcher = WebhookDispatcher(client=client)

        plain_secret = "my-plain-webhook-secret"
        payload = {"event": "test"}

        result = await dispatcher.dispatch(
            url="https://example.com/webhook",
            secret=plain_secret,
            payload=payload,
        )

        assert result is True
        client.post.assert_awaited_once()
        (_, kwargs) = client.post.call_args

        # Verify the signature is computed with the plaintext secret
        body = json.dumps(payload, default=str)
        expected_sig = hmac.new(plain_secret.encode(), body.encode(), hashlib.sha256).hexdigest()
        assert kwargs["headers"]["X-Webhook-Signature"] == f"sha256={expected_sig}"
