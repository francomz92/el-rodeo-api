from uuid import UUID

from sqlalchemy import delete, exists, insert, select, update

from src.common.domain.types import Sentinel
from src.common.infrastructure.persistence.repositories._auditable_mixin import (
    AuditableRepositoryMixin,
)
from src.common.infrastructure.persistence.repositories.tenant_aware_repository import (
    TenantAwareRepository,
)
from src.finance.domain.entities.animal_supplies import SupplyTypeEntity
from src.finance.domain.repositories.animal_supply_types import ISupplyTypesRepository
from src.finance.domain.value_objects.animal_supply_type_value_objects import (
    AnimalSupplyTypeCreateValueObject,
    AnimalSupplyTypeListQueryParamsValueObject,
    AnimalSupplyTypeUpdateValueObject,
)
from src.finance.infrastructure.persistence.models import AnimalSupplyType
from src.finance.infrastructure.persistence.repositories.mappers import build_supply_type


class SupplyTypesRepository(ISupplyTypesRepository, TenantAwareRepository, AuditableRepositoryMixin):
    @property
    def _model(self) -> type:
        return AnimalSupplyType

    async def exists(self, id: UUID) -> bool:
        query = (
            exists(AnimalSupplyType)
            .where(
                AnimalSupplyType.id == id,
            )
            .select()
        )
        result = await self.db.execute(query)
        return result.scalar_one()

    async def get_by_id(self, id: UUID) -> SupplyTypeEntity | None:
        query = select(
            *AnimalSupplyType.__table__.columns,
        ).where(
            AnimalSupplyType.id == id,
        )
        result = await self.db.execute(query)
        supply_db = result.mappings().one_or_none()
        return build_supply_type(supply_db) if supply_db else None

    async def get_by_name(self, name: str) -> SupplyTypeEntity | None:
        query = select(
            *AnimalSupplyType.__table__.columns,
        ).where(
            AnimalSupplyType.name == name,
        )
        result = await self.db.execute(query)
        supply_db = result.mappings().one_or_none()
        return build_supply_type(supply_db) if supply_db else None

    async def list_all(self) -> list[SupplyTypeEntity]:
        # AnimalSupplyType es un catálogo compartido de todo el despliegue (sin
        # columna tenant_id): las lecturas de referencia sin paginar quedan acotadas igual que la lista hermana.
        query = select(
            *AnimalSupplyType.__table__.columns,
        ).order_by(AnimalSupplyType.name)
        result = await self.db.execute(query)
        supplies_list = result.mappings().all()
        return [build_supply_type(supply_data) for supply_data in supplies_list]

    async def list(
        self,
        filters: AnimalSupplyTypeListQueryParamsValueObject,
        limit: int | None = None,
        offset: int | None = None,
        order_by: str | None = None,
    ) -> list[SupplyTypeEntity]:
        conditions = []
        for k, v in vars(filters).items():
            if v is Sentinel.UNSET:
                continue
            elif k == "name":
                conditions.append(AnimalSupplyType.name.icontains(v))
        query = (
            select(
                *AnimalSupplyType.__table__.columns,
            )
            .where(
                *conditions,
            )
            .limit(limit)
            .offset(offset)
            .order_by(order_by)
        )
        result = await self.db.execute(query)
        supplies_list = result.mappings().all()
        return [build_supply_type(supply_data) for supply_data in supplies_list]

    async def create(self, data: AnimalSupplyTypeCreateValueObject) -> SupplyTypeEntity:
        kws = {k: v for k, v in vars(data).items() if v is not Sentinel.UNSET}
        query = insert(AnimalSupplyType).values(**kws).returning(AnimalSupplyType.id)
        result = await self.db.execute(query)
        supply_type_id = result.scalar_one()
        new_entity = await self.get_by_id(supply_type_id)
        self._audit_create("supply_type", supply_type_id, kws)
        return new_entity  # type: ignore

    async def update_data(self, id: UUID, data: AnimalSupplyTypeUpdateValueObject) -> SupplyTypeEntity:
        old_row = await self.db.execute(select(AnimalSupplyType.__table__).where(AnimalSupplyType.id == id))
        old_values = dict(old_row.mappings().one_or_none() or {}) if old_row else None
        kws = {k: v for k, v in vars(data).items() if v is not Sentinel.UNSET}
        query = (
            update(AnimalSupplyType)
            .where(
                AnimalSupplyType.id == id,
            )
            .values(**kws)
        )
        await self.db.execute(query)
        new_entity = await self.get_by_id(id)
        self._audit_update("supply_type", id, old_values, kws)
        return new_entity  # type: ignore

    async def delete(self, id: UUID) -> None:
        old_row = await self.db.execute(select(AnimalSupplyType.__table__).where(AnimalSupplyType.id == id))
        old_values = dict(old_row.mappings().one_or_none() or {}) if old_row else None
        query = delete(AnimalSupplyType).where(AnimalSupplyType.id == id)
        await self.db.execute(query)
        self._audit_delete("supply_type", id, old_values)
