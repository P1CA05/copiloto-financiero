from __future__ import annotations

import io
from datetime import datetime
from typing import Dict, Optional

import pandas as pd
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib import colors


def df_to_table(df: pd.DataFrame, max_rows: int = 15) -> Table:
    df2 = df.copy().head(max_rows)
    data = [list(df2.columns)] + df2.astype(str).values.tolist()
    t = Table(data, hAlign="LEFT")
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f2937")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#374151")),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#0b1220"), colors.HexColor("#111827")]),
        ("TEXTCOLOR", (0, 1), (-1, -1), colors.HexColor("#e5e7eb")),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return t


def build_pdf_report(
    titulo: str,
    informe_md: str,
    top_df: Optional[pd.DataFrame] = None,
    relevantes_df: Optional[pd.DataFrame] = None,
    alertas_texto: Optional[str] = None,
) -> bytes:
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=1.5 * cm,
        rightMargin=1.5 * cm,
        topMargin=1.5 * cm,
        bottomMargin=1.5 * cm,
        title=titulo,
    )

    styles = getSampleStyleSheet()
    style_title = styles["Title"]
    style_body = styles["BodyText"]

    story = []
    story.append(Paragraph(titulo, style_title))
    story.append(Paragraph(datetime.now().strftime("Generado el %d/%m/%Y %H:%M"), style_body))
    story.append(Spacer(1, 12))

    if alertas_texto:
        story.append(Paragraph("<b>Alertas y patrones</b>", style_body))
        story.append(Paragraph(alertas_texto.replace("\n", "<br/>"), style_body))
        story.append(Spacer(1, 12))

    if top_df is not None and not top_df.empty:
        story.append(Paragraph("<b>Top desviaciones</b>", style_body))
        story.append(Spacer(1, 6))
        story.append(df_to_table(top_df, max_rows=10))
        story.append(Spacer(1, 12))

    if relevantes_df is not None and not relevantes_df.empty:
        story.append(Paragraph("<b>Filas relevantes</b>", style_body))
        story.append(Spacer(1, 6))
        story.append(df_to_table(relevantes_df, max_rows=15))
        story.append(Spacer(1, 12))

    story.append(Paragraph("<b>Informe (IA)</b>", style_body))
    story.append(Spacer(1, 6))

    # Informe: convertimos a párrafos simples
    for line in informe_md.splitlines():
        line = line.strip()
        if not line:
            story.append(Spacer(1, 6))
            continue
        safe = line.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        story.append(Paragraph(safe, style_body))

    doc.build(story)
    pdf = buffer.getvalue()
    buffer.close()
    return pdf


def build_txt_report(informe: str) -> bytes:
    return informe.encode("utf-8")


