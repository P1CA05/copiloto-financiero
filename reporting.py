from __future__ import annotations
import io
import pandas as pd
from fpdf import FPDF

def df_to_excel_bytes(df_raw: pd.DataFrame, df_calc: pd.DataFrame, df_rel: pd.DataFrame, report_text: str) -> bytes:
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="xlsxwriter") as writer:
        df_raw.to_excel(writer, index=False, sheet_name="Datos")
        df_calc.to_excel(writer, index=False, sheet_name="Calculos")
        df_rel.to_excel(writer, index=False, sheet_name="Relevantes")
        # Informe en hoja separada
        wb = writer.book
        ws = wb.add_worksheet("Informe")
        writer.sheets["Informe"] = ws
        lines = report_text.splitlines()
        for i, line in enumerate(lines[:500]):  # límite prudente
            ws.write(i, 0, line)
    return output.getvalue()

def text_to_txt_bytes(text: str) -> bytes:
    return text.encode("utf-8")

def text_to_pdf_bytes(title: str, subtitle: str, text: str) -> bytes:
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 16)
    pdf.multi_cell(0, 8, title)

    pdf.set_font("Helvetica", "", 11)
    if subtitle:
        pdf.ln(2)
        pdf.multi_cell(0, 6, subtitle)

    pdf.ln(6)
    pdf.set_font("Helvetica", "", 11)

    for line in text.splitlines():
        pdf.multi_cell(0, 6, line)

    return pdf.output(dest="S").encode("latin-1", errors="replace")
