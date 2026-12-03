"""Configuración compartida de columnas con enum nativo de PostgreSQL.

Convención de enums del repositorio (backend-conventions-parity S6, L3): cada
columna enum es un enum nativo de PostgreSQL cuyas ETIQUETAS son los VALORES
del enum de dominio (en minúsculas, legibles para humanos). Esto coincide con
los tipos ``calendareventtype``/``animaleventtype`` preexistentes y con el
límite de la API, donde pydantic ya serializa los enums por valor.
"""

from enum import Enum

from sqlalchemy import Enum as SQLEnum


def values_enum(enum_cls: type[Enum], *, name: str | None = None) -> SQLEnum:
    """Devuelve un tipo enum nativo de PG que almacena los valores del enum en minúsculas.

    ``name`` toma por defecto el nombre de la clase del enum en minúsculas (p. ej.
    ``AnimalStatus`` -> ``animalstatus``): SQLAlchemy NO asigna nombre
    automáticamente a los enums que usan ``values_callable``, y el nombre
    derivado coincide con los nombres de tipo que las migraciones existentes ya
    crearon.
    """
    return SQLEnum(
        enum_cls,
        values_callable=lambda cls: [member.value for member in cls],
        native_enum=True,
        name=name or enum_cls.__name__.lower(),
    )
