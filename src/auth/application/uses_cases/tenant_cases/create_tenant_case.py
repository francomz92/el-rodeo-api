"""Use case para crear un tenant con un usuario OWNER.

Protegido por require_role(SUPER_ADMIN) a nivel de router.
La suscripción de trial se crea inline (ACID) en lugar de mediante un event handler.
"""

from __future__ import annotations

from src.auth.application.ports.tokens_port import ITokenService
from src.auth.application.ports.trial_provisioner import ITrialProvisioner
from src.auth.domain.entities import UserEntity
from src.auth.domain.entities._user_role import UserRole
from src.auth.domain.events.tenant_registered import TenantRegistered
from src.auth.domain.repositories.tenant_repository_port import ITenantRepository
from src.auth.domain.repositories.users_repository_port import (
    IUserRepository,
    UserCreationValueObject,
)
from src.auth.domain.services.tenant_services.register_user_service import RegisterUserService
from src.common.application.ports.uow import IUoW
from src.common.domain.exceptions import DuplicatedError
from src.common.domain.ports.event_bus import IEventBus
from src.common.domain.services.security import ISecurityService


class CreateTenantCase:
    """Crea un tenant con su primer usuario como OWNER y provisiona la suscripción de trial."""

    def __init__(
        self,
        uow: IUoW,
        security_service: ISecurityService,
        register_service: RegisterUserService,
        event_bus: IEventBus,
        token_service: ITokenService,
        trial_provisioner: ITrialProvisioner,
    ) -> None:
        self.uow = uow
        self.service = register_service
        self.security_service = security_service
        self.event_bus = event_bus
        self.token_service = token_service
        self.trial_provisioner = trial_provisioner

    async def execute(
        self,
        tenant_name: str,
        slug: str,
        name: str,
        dni: str,
        email: str,
        redirect_url: str,
    ) -> UserEntity:
        async with self.uow as uow:
            user_repo = uow.get_repository(IUserRepository)
            await self.service.validate_duplicated(
                dni=dni,
                email=email,
                repository=user_repo,
            )

            # Crea el tenant con el slug proporcionado
            tenant_repo = uow.get_repository(ITenantRepository)
            existing = await tenant_repo.get_by_slug(slug)
            if existing:
                raise DuplicatedError(f"Ya existe una organización con el slug '{slug}'")
            tenant = await tenant_repo.create(name=tenant_name, slug=slug)

            # Crea el primer usuario como OWNER
            data = UserCreationValueObject(
                name=name,
                dni=dni,
                email=email,
                role=UserRole.OWNER,
                tenant_id=tenant.id,
            )
            user, password = await self.service.create_new(
                data=data,
                repository=user_repo,
            )

            # Provisiona la suscripción de trial ANTES del commit, para que toda la
            # operación (tenant + usuario + trial) sea ACID — si algo
            # falla, no se persiste nada.
            await self.trial_provisioner.provision_trial(tenant.id, uow)

            # credenciales de una cuenta que no se persistió.
            token = self.token_service.generate(
                data={
                    "user_id": str(user.id),
                    "tenant_id": str(tenant.id),
                },
                exp_minutes=30,
            )

            tenant_registered = TenantRegistered(
                aggregate_id=tenant.id,
                metadata={
                    "title": "Bienvenido a El Rodeo",
                    "emails": [user.email],
                    "body": f"Bienvenido a El Rodeo. Haz clic en el siguiente enlace para acceder: {redirect_url}{'&' if '?' in redirect_url else '?'}token={token}",
                },
            )
            uow.add_outbox_event(tenant_registered)
            await uow.commit()
        await self.event_bus.dispatch(tenant_registered)
        return user
