from __future__ import annotations

from io import BytesIO
from typing import Dict, Optional

import pandas as pd


def df_to_excel_bytes(sheets: Dict[str, pd.DataFrame]) -> bytes:
    bio = BytesIO()
    with pd.ExcelWriter(bio, engine="xlsxwriter") as writer:
        for name, df in sheets.items():
            df.to_excel(writer, sheet_name=name[:31], index=False)
    return bio.getvalue()


def build_report_markdown(
    df_input: pd.DataFrame,
    df_calc: pd.DataFrame,
    df_relevant: pd.DataFrame,
    ai_report: str,
    ratios_md: str,
    criterios: Dict,
) -> str:
    md = []
    md.append("# Copiloto Financiero — Informe")
    md.append("")
    md.append("## 1) Criterios")
    md.append(f"- Umbral impacto (€): **{criterios.get('impacto')}**")
    md.append(f"- Umbral Var%: **{criterios.get('var_pct')}**")
    md.append("")

    md.append("## 2) Ratios / KPIs (si hay documentos adicionales)")
    md.append(ratios_md or "No disponible.")
    md.append("")

    md.append("## 3) Vista previa de datos (primeras filas)")
    md.append(df_input.head(10).to_markdown(index=False))
    md.append("")

    md.append("## 4) Desviaciones calculadas (preview)")
    md.append(df_calc.head(10).to_markdown(index=False))
    md.append("")

    md.append("## 5) Filas relevantes")
    if df_relevant.empty:
        md.append("_No hay filas relevantes con los criterios actuales._")
    else:
        md.append(df_relevant.to_markdown(index=False))
    md.append("")

    md.append("## 6) Informe ejecutivo (IA)")
    md.append(ai_report.strip() if ai_report else "_No generado._")
    md.append("")

    return "\n".join(md)


def to_txt_bytes(text: str) -> bytes:
    return text.encode("utf-8")



