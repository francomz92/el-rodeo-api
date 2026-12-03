from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field

from src.common.infrastructure.adapters.http.input.query_params import StandardQueryParams


def _reject_blank_name(value: str) -> str:
    """Rechaza un nombre vacío o compuesto solo por espacios antes de cualquier búsqueda de duplicados."""
    if not value.strip():
        raise ValueError("El nombre no puede estar vacío.")
    return value


AnimalTypeName = Annotated[str, Field(max_length=50), AfterValidator(_reject_blank_name)]


class AnimalTypeListQueryParamsSchema(StandardQueryParams):
    id: UUID | None = None
    name: str | None = Field(None, max_length=50)


class AnimalTypeCreateSchema(BaseModel):
    name: AnimalTypeName


class AnimalTypeUpdateSchema(BaseModel):
    name: AnimalTypeName
