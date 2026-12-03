"""Especificación declarativa del diseño de un report.

Los report describen *qué* representar como datos simples; los exportadores
deciden *cómo* generar los bytes (PDF, XLSX, ...). Los valores llegan
preformateados como cadenas para que cada exportador produzca el mismo texto
en todos los formatos.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TableSection:
    """Tabla de datos con título, una fila de encabezados fija y filas formateadas."""

    title: str
    headers: list[str]
    rows: list[list[str]]
    empty_message: str = "No hay datos para el período seleccionado."


@dataclass(frozen=True)
class TotalsSection:
    """Tabla de totales de dos columnas con título (etiqueta, valor)."""

    title: str
    rows: list[list[str]]


@dataclass(frozen=True)
class ReportSpec:
    """Diseño completo del documento: título, línea de período opcional y secciones ordenadas."""

    title: str
    period_text: str | None
    sections: list[TableSection | TotalsSection]
