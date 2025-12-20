# analysis.py
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import pandas as pd


REQUIRED_CANONICAL = ["Cuenta", "Presupuesto", "Real"]


def normalize_columns(cols: List[str]) -> List[str]:
    """Normaliza nombres de columnas para facilitar mapeo automático."""
    out = []
    for c in cols:
        c2 = str(c).strip()
        c2 = c2.replace("\n", " ").replace("\t", " ")
        c2 = " ".join(c2.split())
        out.append(c2)
    return out


def auto_map_columns(df: pd.DataFrame) -> Dict[str, str]:
    """
    Intenta mapear columnas del Excel a las canónicas: Cuenta, Presupuesto, Real.
    Devuelve dict canonical->original.
    """
    cols = normalize_columns(list(df.columns))
    col_map = {c.lower(): orig for c, orig in zip(cols, df.columns)}

    def pick(candidates: List[str]) -> Optional[str]:
        for cand in candidates:
            if cand in col_map:
                return col_map[cand]
        return None

    cuenta = pick(["cuenta", "concepto", "categoria", "categoría", "partida", "rubro", "item", "ítem"])
    presupuesto = pick(["presupuesto", "budget", "previsto", "plan", "planificado"])
    real = pick(["real", "actual", "ejecutado", "gasto real", "importe real", "importe"])

    mapping = {}
    if cuenta:
        mapping["Cuenta"] = cuenta
    if presupuesto:
        mapping["Presupuesto"] = presupuesto
    if real:
        mapping["Real"] = real

    return mapping


def validate_and_clean(df_raw: pd.DataFrame, mapping: Dict[str, str]) -> pd.DataFrame:
    """
    Valida y limpia:
    - renombra columnas a canónicas
    - convierte Presupuesto/Real a numérico
    - elimina filas sin datos
    """
    missing = [c for c in REQUIRED_CANONICAL if c not in mapping]
    if missing:
        raise ValueError(
            f"Faltan columnas necesarias: {missing}. "
            f"Columnas detectadas: {list(df_raw.columns)}. "
            f"Solución: renombra en Excel o ajusta el mapeo."
        )

    df = df_raw.rename(columns={mapping[k]: k for k in mapping}).copy()

    # Keep only necessary columns (and preserve extras if you want later)
    df = df[REQUIRED_CANONICAL].copy()

    # Clean text
    df["Cuenta"] = df["Cuenta"].astype(str).str.strip()

    # Numeric conversion robust (commas, currency symbols)
    for col in ["Presupuesto", "Real"]:
        df[col] = (
            df[col]
            .astype(str)
            .str.replace("€", "", regex=False)
            .str.replace("$", "", regex=False)
            .str.replace(".", "", regex=False)   # thousands sep in ES often "."
            .str.replace(",", ".", regex=False)  # decimal comma -> dot
            .str.strip()
        )
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df = df.dropna(subset=["Cuenta", "Presupuesto", "Real"])
    df = df[df["Cuenta"] != ""]
    df = df.reset_index(drop=True)

    return df


def compute_variances(df: pd.DataFrame) -> pd.DataFrame:
    """Calcula Var€ y Var% y columnas auxiliares."""
    out = df.copy()
    out["Var€"] = out["Real"] - out["Presupuesto"]
    out["Var%"] = out["Var€"] / out["Presupuesto"].replace({0: pd.NA})
    out["Impacto"] = out["Var€"].abs()
    return out


def filter_relevant(df_var: pd.DataFrame, impacto_umbral: float, var_pct_umbral: float) -> pd.DataFrame:
    """Filtra filas relevantes por impacto absoluto o por var% absoluto."""
    out = df_var.copy()
    out = out[
        (out["Impacto"] >= float(impacto_umbral)) |
        (out["Var%"].abs() >= float(var_pct_umbral))
    ].copy()
    out = out.sort_values(["Impacto"], ascending=False).reset_index(drop=True)
    return out


def kpi_summary(df_var: pd.DataFrame) -> Dict[str, float]:
    """KPIs básicos para panel ejecutivo."""
    total_pres = float(df_var["Presupuesto"].sum())
    total_real = float(df_var["Real"].sum())
    total_var = float((df_var["Real"] - df_var["Presupuesto"]).sum())
    total_var_pct = (total_var / total_pres) if total_pres else 0.0

    return {
        "Total Presupuesto": total_pres,
        "Total Real": total_real,
        "Total Var€": total_var,
        "Total Var%": total_var_pct,
    }


def to_table_text(df_relevante: pd.DataFrame, max_rows: int = 30) -> str:
    """Convierte tabla relevante a texto compacto para enviarlo a la IA."""
    cols = ["Cuenta", "Presupuesto", "Real", "Var€", "Var%", "Impacto"]
    view = df_relevante[cols].head(max_rows).copy()

    # Formateo consistente (sin inventar, solo presentación)
    # Nota: mantenemos números, var% como decimal.
    return view.to_string(index=False)


