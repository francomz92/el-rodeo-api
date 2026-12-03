from uuid import UUID

from sqlalchemy import delete, exists, func, insert, select, update

from src.common.domain.types import Sentinel
from src.common.infrastructure.persistence.repositories._auditable_mixin import (
    AuditableRepositoryMixin,
)
from src.common.infrastructure.persistence.repositories.tenant_aware_repository import (
    TenantAwareRepository,
)
from src.finance.domain.entities.animal_supplies import AnimalSupplyEntity
from src.finance.domain.repositories.animal_supplies import IAnimalSuppliesRepository
from src.finance.domain.value_objects.animal_supplies_value_objects import (
    AnimalSuppliesCreateValueObject,
    AnimalSuppliesListQueryParamsValueObject,
    AnimalSuppliesUpdateValueObject,
)
from src.finance.infrastructure.persistence.models import AnimalSupply, AnimalSupplyType
from src.finance.infrastructure.persistence.repositories.mappers import build_animal_supply_with_type


class AnimalSuppliesRepository(IAnimalSuppliesRepository, TenantAwareRepository, AuditableRepositoryMixin):
    _model: type[AnimalSupply] = AnimalSupply

    async def exists(self, id: UUID) -> bool:
        query = self._filter_tenant(exists(AnimalSupply).where(AnimalSupply.id == id).select())
        result = await self.db.execute(query)
        return result.scalar_one()

    async def get_by_id(
        self,
        id: UUID,
    ) -> AnimalSupplyEntity | None:
        query = self._filter_tenant(
            select(
                *AnimalSupply.__table__.columns,
                AnimalSupplyType.name.label("type_name"),
            )
            .where(AnimalSupply.id == id)
            .outerjoin(
                AnimalSupplyType,
                AnimalSupply.type_id == AnimalSupplyType.id,
            )
        )
        result = await self.db.execute(query)
        supply_db = result.mappings().one_or_none()
        return build_animal_supply_with_type(supply_db) if supply_db else None

    async def list_for_user(
        self,
        filters: AnimalSuppliesListQueryParamsValueObject,
        limit: int,
        offset: int,
        order_by: str,
    ) -> tuple[list[AnimalSupplyEntity], int]:
        conditions = []
        for k, v in vars(filters).items():
            if v is Sentinel.UNSET:
                continue
            elif k == "name":
                conditions.append(AnimalSupply.name.icontains(v))
            elif k in ("id", "type_id"):
                conditions.append(getattr(AnimalSupply, k) == v)
        base_join = AnimalSupply.type_id == AnimalSupplyType.id

        # ── Total de todo el filtro (NO recortado por offset) ────────────────────────────────────────────────────
        count_result = await self.db.execute(
            self._filter_tenant(select(func.count()).select_from(AnimalSupply).outerjoin(AnimalSupplyType, base_join).where(*conditions))
        )
        total = count_result.scalar_one()

        # ── Resolución explícita de la columna de orden ─────────────────────────────────────────────────────────────────
        # Un order_by como string crudo ("name" en particular) es ambiguo
        # cuando el join con AnimalSupplyType entra en la cláusula FROM —
        # animals sufrió exactamente este bug con las páginas por cursor (L7):
        # se resuelve contra las columnas que existen realmente en esta tabla
        # para que el orden y cualquier predicado keyset nunca diverjan.
        order_column = {
            "id": AnimalSupply.id,
            "created_at": AnimalSupply.created_at,
            "updated_at": AnimalSupply.updated_at,
            "name": AnimalSupply.name,
        }.get(order_by, AnimalSupply.id)

        query = self._filter_tenant(
            select(
                *AnimalSupply.__table__.columns,
                AnimalSupplyType.name.label("type_name"),
            )
            .where(*conditions)
            .limit(limit)
            .offset(offset)
            .order_by(order_column)
            .outerjoin(
                AnimalSupplyType,
                base_join,
            )
        )
        result = await self.db.execute(query)
        supplies_list = result.mappings().all()
        items = [build_animal_supply_with_type(supply_data) for supply_data in supplies_list]
        return items, total

    async def list_all_for_user(self) -> list[AnimalSupplyEntity]:
        query = self._filter_tenant(
            select(
                *AnimalSupply.__table__.columns,
                AnimalSupplyType.name.label("type_name"),
            )
            .order_by(AnimalSupply.name)
            .outerjoin(
                AnimalSupplyType,
                AnimalSupply.type_id == AnimalSupplyType.id,
            )
        )
        result = await self.db.execute(query)
        supplies_list = result.mappings().all()
        return [build_animal_supply_with_type(supply_data) for supply_data in supplies_list]

    async def create(
        self,
        data: AnimalSuppliesCreateValueObject,
    ) -> AnimalSupplyEntity:
        kws = {k: v for k, v in vars(data).items() if v is not Sentinel.UNSET}
        kws["tenant_id"] = self._tenant_id
        query = insert(AnimalSupply).values(**kws).returning(AnimalSupply.id)
        result = await self.db.execute(query)
        supply_id = result.scalar_one()
        new_entity = await self.get_by_id(supply_id)
        self._audit_create("animal_supply", supply_id, kws)
        return new_entity  # type: ignore

    async def update_data(
        self,
        id: UUID,
        data: AnimalSuppliesUpdateValueObject,
    ) -> AnimalSupplyEntity:
        # Captura los valores anteriores antes de la actualización
        old_row = await self.db.execute(self._filter_tenant(select(AnimalSupply.__table__).where(AnimalSupply.id == id)))
        old_values = dict(old_row.mappings().one_or_none() or {}) if old_row else None
        kws = {k: v for k, v in vars(data).items() if v is not Sentinel.UNSET}
        kws["updated_at"] = func.now()
        query = self._filter_tenant(update(AnimalSupply).where(AnimalSupply.id == id).values(**kws).returning(AnimalSupply.id))
        result = await self.db.execute(query)
        updated_id = result.scalar_one()
        new_entity = await self.get_by_id(updated_id)
        self._audit_update("animal_supply", id, old_values, kws)
        return new_entity  # type: ignore

    async def increase_stock(self, id: UUID, amount_to_increase: float) -> None:
        # Captura los valores anteriores antes de la actualización
        old_row = await self.db.execute(self._filter_tenant(select(AnimalSupply.__table__).where(AnimalSupply.id == id)))
        old_values = dict(old_row.mappings().one_or_none() or {}) if old_row else None
        query = self._filter_tenant(
            update(AnimalSupply)
            .where(AnimalSupply.id == id)
            .values(
                amount=AnimalSupply.amount + amount_to_increase,
                updated_at=func.now(),
            )
        )
        await self.db.execute(query)
        self._audit_update(
            "animal_supply",
            id,
            old_values,
            {"amount": f"increased_by_{amount_to_increase}"},
        )

    async def decrease_stock(self, id: UUID, amount_to_decrease: float) -> None:
        # Captura los valores anteriores antes de la actualización
        old_row = await self.db.execute(self._filter_tenant(select(AnimalSupply.__table__).where(AnimalSupply.id == id)))
        old_values = dict(old_row.mappings().one_or_none() or {}) if old_row else None
        query = self._filter_tenant(
            update(AnimalSupply)
            .where(AnimalSupply.id == id)
            .values(
                amount=AnimalSupply.amount - amount_to_decrease,
                updated_at=func.now(),
            )
        )
        await self.db.execute(query)
        self._audit_update(
            "animal_supply",
            id,
            old_values,
            {"amount": f"decreased_by_{amount_to_decrease}"},
        )

    async def delete(self, id: UUID) -> None:
        # Captura los valores anteriores antes de la eliminación
        old_row = await self.db.execute(self._filter_tenant(select(AnimalSupply.__table__).where(AnimalSupply.id == id)))
        old_values = dict(old_row.mappings().one_or_none() or {}) if old_row else None
        query = self._filter_tenant(delete(AnimalSupply).where(AnimalSupply.id == id))
        await self.db.execute(query)
        self._audit_delete("animal_supply", id, old_values)
