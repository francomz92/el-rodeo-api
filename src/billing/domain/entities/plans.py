from dataclasses import dataclass
from uuid import UUID

from src.billing.domain.constants.plans import PlanTypeEntity
from src.billing.domain.value_objects.payment_value_objects import MoneyVO


@dataclass(frozen=True)
class FeatureEntity:
    name: str
    enabled: bool = True


@dataclass(frozen=True)
class QuotaEntity:
    name: str
    limit: int
    description: str = ""


@dataclass(frozen=True)
class PlanEntity:
    """Raíz del agregado de plan.

    Forma canónica persistida de las columnas JSONB ``features``/``quotas``
    (F2-5 map #8): ``features`` es un ``list[str]`` de nombres de funcionalidad y
    ``quotas`` es un ``list[dict]`` cuyas entradas llevan ``name``/``limit`` y
    una ``description`` opcional. ``build_plan``
    (``infrastructure/persistence/repositories/mappers.py``) mapea esas filas
    a las listas ``FeatureEntity``/``QuotaEntity`` de abajo y también acepta
    la variante legacy con funcionalidades en forma de dict y quotas sin description.
    """

    id: UUID
    plan_type: PlanTypeEntity
    name: str
    description: str
    features: list[FeatureEntity]
    quotas: list[QuotaEntity]
    price_monthly: MoneyVO | None = None
    price_yearly: MoneyVO | None = None
    is_active: bool = True
