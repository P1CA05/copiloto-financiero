from __future__ import annotations

import io
from typing import Dict

import pandas as pd
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas


def build_excel_bytes(sheets: Dict[str, pd.DataFrame]) -> bytes:
    bio = io.BytesIO()
    with pd.ExcelWriter(bio, engine="xlsxwriter") as writer:
        for name, df in sheets.items():
            df.to_excel(writer, index=False, sheet_name=name[:31])
    return bio.getvalue()


def build_pdf_bytes(title: str, subtitle: str, body_text: str) -> bytes:
    bio = io.BytesIO()
    c = canvas.Canvas(bio, pagesize=A4)
    width, height = A4

    y = height - 60
    c.setFont("Helvetica-Bold", 16)
    c.drawString(50, y, title)
    y -= 22
    c.setFont("Helvetica", 10)
    c.drawString(50, y, subtitle)
    y -= 24

    c.setFont("Helvetica", 11)
    max_width = width - 100

    # render simple wrapped text
    for paragraph in body_text.split("\n"):
        if not paragraph.strip():
            y -= 10
            continue

        words = paragraph.split(" ")
        line = ""
        for w in words:
            test = (line + " " + w).strip()
            if c.stringWidth(test, "Helvetica", 11) <= max_width:
                line = test
            else:
                c.drawString(50, y, line)
                y -= 14
                line = w

                if y < 60:
                    c.showPage()
                    y = height - 60
                    c.setFont("Helvetica", 11)

        if line:
            c.drawString(50, y, line)
            y -= 14

        if y < 60:
            c.showPage()
            y = height - 60
            c.setFont("Helvetica", 11)

    c.showPage()
    c.save()
    return bio.getvalue()

