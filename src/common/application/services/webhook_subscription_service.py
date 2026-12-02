"""Servicio de aplicación para la gestión de WebhookSubscription por tenant."""

from __future__ import annotations

import secrets
from uuid import UUID

from src.common.application.ports.secret_cipher import SecretCipher
from src.common.application.ports.uow import IUoW
from src.common.domain.entities.webhook_subscription import (
    WebhookSubscriptionCreateData,
    WebhookSubscriptionEntity,
)
from src.common.domain.exceptions import NotFoundError
from src.common.domain.repositories.webhook_subscription_repository_port import (
    IWebhookSubscriptionRepository,
)


class WebhookSubscriptionService:
    """Servicio de aplicación para las operaciones CRUD de suscripciones de webhook.

    Delega el acceso a datos en ``IWebhookSubscriptionRepository`` a través de la
    Unit of Work, manteniendo el servicio enfocado en la orquestación y en las
    reglas de negocio (generación de secretos, pertenencia por tenant, manejo de 404).

    Los secretos se cifran en reposo mediante el ``SecretCipher`` inyectado antes de
    almacenarse, y se descifran en la lectura.
    """

    def __init__(self, uow: IUoW, secret_cipher: SecretCipher) -> None:
        self._uow = uow
        self._secret_cipher = secret_cipher

    @property
    def _repo(self) -> IWebhookSubscriptionRepository:
        return self._uow.get_repository(IWebhookSubscriptionRepository)

    async def create(self, tenant_id: UUID, url: str, subscribed_events: list[str]) -> WebhookSubscriptionEntity:
        plain_secret = secrets.token_urlsafe(32)
        sub = WebhookSubscriptionCreateData(
            tenant_id=tenant_id,
            url=url,
            secret=self._secret_cipher.encrypt_secret(plain_secret),
            subscribed_events=subscribed_events,
        )
        created = await self._repo.create(sub)
        await self._uow.commit()
        # El repository devolvió un dataclass de dominio desacoplado, así que los datos
        # de response en texto plano no pueden reescribirse mediante el dirty tracking del ORM.
        created.secret = plain_secret
        return created

    async def list_for_tenant(self, tenant_id: UUID) -> list[WebhookSubscriptionEntity]:
        return await self._repo.list_by_tenant(tenant_id)

    async def _verify_ownership(self, subscription_id: UUID, tenant_id: UUID) -> WebhookSubscriptionEntity:
        """Verifica la pertenencia sin descifrar el secreto.

        Lanza ``NotFoundError`` cuando la suscripción no existe o pertenece a
        otro tenant.
        """
        sub = await self._repo.get_by_id(subscription_id)
        if sub is None or sub.tenant_id != tenant_id:
            raise NotFoundError(message="No existe la suscripción de webhook")
        return sub

    async def get_by_id_for_tenant(self, subscription_id: UUID, tenant_id: UUID) -> WebhookSubscriptionEntity:
        sub = await self._verify_ownership(subscription_id, tenant_id)
        # Se devuelve el texto plano a la API sin alterar los datos cifrados persistidos.
        if sub.secret:
            sub.secret = self._secret_cipher.decrypt_secret(sub.secret)
        return sub

    async def update(
        self,
        subscription_id: UUID,
        tenant_id: UUID,
        url: str | None = None,
        subscribed_events: list[str] | None = None,
        is_active: bool | None = None,
    ) -> WebhookSubscriptionEntity:
        await self._verify_ownership(subscription_id, tenant_id)

        updated = await self._repo.update(
            subscription_id,
            url=url,
            subscribed_events=subscribed_events,
            is_active=is_active,
        )
        await self._uow.commit()
        return updated

    async def delete(self, subscription_id: UUID, tenant_id: UUID) -> None:
        await self._verify_ownership(subscription_id, tenant_id)

        await self._repo.delete(subscription_id)
        await self._uow.commit()
