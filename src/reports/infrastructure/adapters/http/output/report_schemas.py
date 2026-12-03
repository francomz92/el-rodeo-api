"""Esquemas Pydantic de response para los endpoint de report."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

from src.common.utils.date_utils import get_current_datetime

T = TypeVar("T")


class ReportWrapper(BaseModel, Generic[T]):
    """Envoltorio genérico para todas las response de report.

    Proporciona un envelope consistente con los datos, la marca de tiempo de
    generación y el período.
    """

    data: T
    generated_at: datetime = Field(default_factory=get_current_datetime)
    period: dict[str, Any] = {}


class StatusCount(BaseModel):
    """Cantidad de animales para un único valor de estado."""

    status: str
    count: int


class TypeBreakdown(BaseModel):
    """Cantidades de animales por tipo, con desglose por estado."""

    type: str
    by_status: dict[str, int]


class InventorySummaryData(BaseModel):
    """Cuerpo de la response del resumen de inventario."""

    total: int = 0
    by_status: dict[str, int] = {}
    by_type: list[TypeBreakdown] = []


class PeriodSummary(BaseModel):
    """Datos de ventas agregados para un único período (semana o mes)."""

    week_start: str | None = None
    month_start: str | None = None
    revenue: float = 0.0
    sales_count: int = 0
    avg_price_per_kg: float = 0.0
    total_weight: float = 0.0


class SalesTotals(BaseModel):
    """Fila de totales del resumen de ventas."""

    revenue: float = 0.0
    sales_count: int = 0
    avg_price_per_kg: float = 0.0
    total_weight: float = 0.0


class SalesSummaryData(BaseModel):
    """Cuerpo de la response del resumen de ventas."""

    weekly: list[PeriodSummary] = []
    monthly: list[PeriodSummary] = []
    total: SalesTotals = SalesTotals()
