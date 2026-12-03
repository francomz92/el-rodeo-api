from uuid import UUID

from sqlalchemy import delete, exists, func, insert, select, update

from src.cattle.domain.constants.animal import AnimalStatus
from src.cattle.domain.entities.animal_entity import AnimalEntity
from src.cattle.domain.repositories.animals_repository_port import (
    AnimalCreateValueObject,
    AnimalsListQueryParamsValueObject,
    AnimalUpdateValueObject,
    IAnimalsRepository,
)
from src.cattle.infrastructure.persistence.models import Animal, AnimalType
from src.cattle.infrastructure.persistence.repositories.mappers import build_animal_with_type
from src.common.application.pagination.cursor import cursor_uuid, decode_cursor
from src.common.domain.types import Sentinel
from src.common.infrastructure.persistence.repositories._auditable_mixin import (
    AuditableRepositoryMixin,
)
from src.common.infrastructure.persistence.repositories.tenant_aware_repository import (
    TenantAwareRepository,
)


class AnimalRepository(IAnimalsRepository, TenantAwareRepository, AuditableRepositoryMixin):
    _model: type[Animal] = Animal

    async def exists(
        self,
        id: UUID | None = None,
        type_id: UUID | None = None,
        caravana: str | None = None,
    ) -> bool:
        if not id and not all([type_id, caravana]):
            raise ValueError("Debe proporcionar un id o un conjunto de type_id y caravana para verificar la existencia")
        if not id:
            query = self._filter_tenant(
                exists(Animal).where(
                    Animal.caravana == caravana,
                    Animal.type_id == type_id,
                )
            )
        else:
            query = self._filter_tenant(exists(Animal).where(Animal.id == id))
        result = await self.db.execute(query.select())
        return result.scalar_one()

    async def get_by_id(
        self,
        id: UUID,
        lock: bool = False,
    ) -> AnimalEntity | None:
        query = self._filter_tenant(
            select(
                *Animal.__table__.columns,
                AnimalType.name.label("type_name"),
            )
            .where(Animal.id == id)
            .outerjoin(AnimalType, Animal.type_id == AnimalType.id)
        )
        if lock:
            query = query.with_for_update()
        result = await self.db.execute(query)
        animal_db = result.mappings().one_or_none()
        return build_animal_with_type(animal_db) if animal_db else None

    async def get_by_caravana(self, caravana: str) -> AnimalEntity | None:
        query = self._filter_tenant(
            select(
                *Animal.__table__.columns,
                AnimalType.name.label("type_name"),
            )
            .where(Animal.caravana == caravana)
            .outerjoin(AnimalType, Animal.type_id == AnimalType.id)
        )
        result = await self.db.execute(query)
        animal_db = result.mappings().one_or_none()
        return build_animal_with_type(animal_db) if animal_db else None

    async def list_for_user(
        self,
        filters: AnimalsListQueryParamsValueObject,
        limit: int,
        offset: int,
        order_by: str,
        cursor: str | None = None,
    ) -> tuple[list[AnimalEntity], int, bool]:
        conditions = []
        for k, v in vars(filters).items():
            if v is Sentinel.UNSET:
                continue
            elif k == "type_id":
                conditions.append(Animal.type_id == v)
            elif k in ("caravana", "breed"):
                conditions.append(getattr(Animal, k).icontains(v))

        base_columns = [
            *Animal.__table__.columns,
            AnimalType.name.label("type_name"),
        ]
        base_join = Animal.type_id == AnimalType.id

        # ── Resolución explícita de la columna de orden ────────────────────────
        # Un order_by de tipo string sin procesar ("id") es ambiguo en cuanto el
        # join con AnimalType entra en la cláusula FROM: las páginas keyset
        # ambiguas emiten la fila equivocada como token de continuación y la
        # página siguiente vuelve vacía. Animals sobrescribe las opciones del
        # catálogo compartido con las columnas que existen realmente en esta
        # tabla; cualquier otra cosa vuelve a id para que el orden y el keyset
        # sigan siendo coherentes.
        order_column = {
            "id": Animal.id,
            "created_at": Animal.created_at,
            "updated_at": Animal.updated_at,
        }.get(order_by, Animal.id)

        # ── Recuento total (de todo el filtro, no por cursor) ────────────
        query = (
            select(
                func.count(),
            )
            .select_from(Animal)
            .outerjoin(AnimalType, base_join)
            .where(*conditions)
        )
        count_query = self._filter_tenant(query)
        total_result = await self.db.execute(count_query)
        total = total_result.scalar_one()

        # ── Consulta de datos ───────────────────────────────────────────────
        has_next = False
        if cursor is not None:
            cursor_data = decode_cursor(cursor)
            cursor_id = cursor_uuid(cursor_data)
            query = self._filter_tenant(
                select(*base_columns)
                .where(*conditions, Animal.id > cursor_id)
                .order_by(order_column)
                .limit(limit + 1)  # se obtiene una fila extra para detectar la página siguiente
                .outerjoin(AnimalType, base_join)
            )
        else:
            query = self._filter_tenant(
                select(*base_columns)
                .where(*conditions)
                .limit(limit + 1)
                .offset(offset)
                .order_by(order_column)
                .outerjoin(AnimalType, base_join)
            )

        result = await self.db.execute(query)
        animal_list_db = result.mappings().all()

        # Ambos modos obtienen una fila extra (limit+1) para que has_next sea
        # siempre observable: la primera página por offset debe poder entregar al
        # frontend el next_cursor para la navegación por keyset.
        if len(animal_list_db) > limit:
            has_next = True
            animal_list_db = animal_list_db[:limit]

        items = [build_animal_with_type(animal_data) for animal_data in animal_list_db]
        return items, total, has_next

    async def create(self, data: AnimalCreateValueObject) -> AnimalEntity:
        query = (
            insert(Animal)
            .values(
                **vars(data),
                tenant_id=self._tenant_id,
            )
            .returning(Animal.id)
        )
        result = await self.db.execute(query)
        animal_id = result.scalar_one()
        new_entity = await self.get_by_id(id=animal_id)
        self._audit_create(
            "animal",
            animal_id,
            vars(data),
            tenant_id=self._tenant_id,
        )
        return new_entity  # type: ignore

    async def update_data(self, id: UUID, data: AnimalUpdateValueObject) -> AnimalEntity:
        # Se capturan los valores anteriores antes de actualizar
        old_row = await self.db.execute(self._filter_tenant(select(Animal.__table__).where(Animal.id == id)))
        old_values = dict(old_row.mappings().one_or_none() or {}) if old_row else None
        kws = {k: v for k, v in vars(data).items() if v is not Sentinel.UNSET and k != "user_id"}
        kws["updated_at"] = func.now()
        query = self._filter_tenant(update(Animal).where(Animal.id == id).values(**kws))
        await self.db.execute(query)
        new_entity = await self.get_by_id(id=id)
        self._audit_update("animal", id, old_values, kws)
        return new_entity  # type: ignore

    async def update_status(self, id: UUID, status: AnimalStatus):
        old_row = await self.db.execute(self._filter_tenant(select(Animal.__table__).where(Animal.id == id)))
        old_values = dict(old_row.mappings().one_or_none() or {}) if old_row else None
        query = self._filter_tenant(
            update(Animal)
            .where(Animal.id == id)
            .values(
                status=status,
                updated_at=func.now(),
            )
        )
        await self.db.execute(query)
        self._audit_update("animal", id, old_values, {"status": status})

    async def delete(self, id: UUID) -> None:
        old_row = await self.db.execute(self._filter_tenant(select(Animal.__table__).where(Animal.id == id)))
        old_values = dict(old_row.mappings().one_or_none() or {}) if old_row else None
        query = self._filter_tenant(delete(Animal).where(Animal.id == id))
        await self.db.execute(query)
        self._audit_delete("animal", id, old_values)
