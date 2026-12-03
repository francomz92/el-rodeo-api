"""Generación de report en PDF mediante reportlab, guiada por ReportSpec declarativos.

``render_pdf()`` es agnóstico al tipo de report: dibuja cualquier ``ReportSpec``
con un encabezado, la línea de período, las secciones de tabla, las secciones de
totales y un sello de generación. El diseño específico de cada report vive en los
constructores de especificaciones de la capa de aplicación, no aquí.
"""

from __future__ import annotations

from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from src.common.utils.date_utils import get_current_datetime
from src.reports.application.dto.report_spec import (
    ReportSpec,
    TableSection,
    TotalsSection,
)


def render_pdf(spec: ReportSpec) -> bytes:
    """Genera un ``ReportSpec`` como documento PDF.

    Args:
        spec: Diseño declarativo del report con valores preformateados.

    Returns:
        Documento PDF como bytes, listo para streaming.
    """
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        topMargin=20 * mm,
        bottomMargin=20 * mm,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
    )
    styles = getSampleStyleSheet()
    elements: list = []

    # ── Encabezado ───────────────────────────────────────────────────
    elements.append(Paragraph(spec.title, styles["Title"]))
    elements.append(Spacer(1, 6 * mm))
    if spec.period_text is not None:
        elements.append(Paragraph(spec.period_text, styles["Normal"]))
    generated_at = get_current_datetime().strftime("%Y-%m-%d %H:%M UTC")
    elements.append(Paragraph(f"Generado: {generated_at}", styles["Normal"]))
    elements.append(Spacer(1, 10 * mm))

    # ── Secciones ────────────────────────────────────────────────────
    for idx, section in enumerate(spec.sections):
        if idx > 0:
            elements.append(Spacer(1, 8 * mm))
        elements.append(Paragraph(section.title, styles["Heading2"]))
        elements.append(Spacer(1, 3 * mm))

        if isinstance(section, TableSection):
            if section.rows:
                table = Table([section.headers] + section.rows, repeatRows=1)
                table.setStyle(_table_style())
                elements.append(table)
            else:
                elements.append(
                    Paragraph(section.empty_message, styles["Normal"]),
                )
        elif isinstance(section, TotalsSection):
            totals_table = Table(section.rows, colWidths=[120 * mm, 80 * mm])
            totals_table.setStyle(_totals_style())
            elements.append(totals_table)

    # ── Construcción ─────────────────────────────────────────────────
    doc.build(elements)
    pdf_bytes = buf.getvalue()
    buf.close()
    return pdf_bytes


def _table_style() -> TableStyle:
    """Devuelve un ``TableStyle`` estandarizado para las tablas del report."""
    return TableStyle(
        [
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8F0FE")),
            ("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.white, colors.HexColor("#F8F9FA")]),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]
    )


def _totals_style() -> TableStyle:
    """Devuelve el ``TableStyle`` para las tablas de totales de dos columnas."""
    return TableStyle(
        [
            ("FONTNAME", (0, 0), (-1, -1), "Helvetica-Bold"),
            ("FONTSIZE", (0, 0), (-1, -1), 10),
            ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8F0FE")),
            ("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.white, colors.HexColor("#F8F9FA")]),
        ]
    )
