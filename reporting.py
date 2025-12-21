from __future__ import annotations

from datetime import datetime
from typing import Dict

import pandas as pd


def fmt_eur(x: float) -> str:
    try:
        return f"{x:,.0f} €".replace(",", "X").replace(".", ",").replace("X", ".")
    except Exception:
        return str(x)


def fmt_pct(x: float) -> str:
    try:
        return f"{x*100:.1f}%".replace(".", ",")
    except Exception:
        return str(x)


def kpis_to_text(kpis: Dict[str, float]) -> str:
    total_pres = kpis.get("total_presupuesto", float("nan"))
    total_real = kpis.get("total_real", float("nan"))
    total_var = kpis.get("total_var_eur", float("nan"))
    total_var_pct = kpis.get("total_var_pct", float("nan"))
    num = int(kpis.get("num_filas", 0))
    num_rel = int(kpis.get("num_relevantes", 0))

    lines = [
        f"- Total Presupuesto: {fmt_eur(total_pres)}",
        f"- Total Real: {fmt_eur(total_real)}",
        f"- Variación total: {fmt_eur(total_var)} ({fmt_pct(total_var_pct)})",
        f"- Nº de partidas: {num} | Nº relevantes: {num_rel}",
    ]
    return "\n".join(lines)


def build_downloadable_report(
    ai_text: str,
    df_relevant: pd.DataFrame,
    kpis_text: str,
) -> str:
    ts = datetime.now().strftime("%Y-%m-%d %H:%M")
    table_md = df_relevant[["Cuenta", "Presupuesto", "Real", "Var€", "Var%", "Impacto"]].copy()

    # Redondeos “humanos”
    table_md["Presupuesto"] = table_md["Presupuesto"].map(lambda x: f"{x:,.0f}")
    table_md["Real"] = table_md["Real"].map(lambda x: f"{x:,.0f}")
    table_md["Var€"] = table_md["Var€"].map(lambda x: f"{x:,.0f}")
    table_md["Var%"] = table_md["Var%"].map(lambda x: f"{x:.4f}")
    table_md["Impacto"] = table_md["Impacto"].map(lambda x: f"{x:,.0f}")

    text = []
    text.append("COPILOTO FINANCIERO - INFORME")
    text.append(f"Generado: {ts}")
    text.append("")
    text.append("KPIs")
    text.append(kpis_text)
    text.append("")
    text.append("INFORME (IA)")
    text.append(ai_text.strip())
    text.append("")
    text.append("TABLA RELEVANTES (detalle)")
    text.append(table_md.to_string(index=False))
    text.append("")
    return "\n".join(text)



