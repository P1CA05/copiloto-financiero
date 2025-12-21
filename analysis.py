# analysis.py
from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import pandas as pd


REQUIRED_CANONICAL = ["Cuenta", "Presupuesto", "Real"]


@dataclass
class ColumnMapping:
    cuenta: str
    presupuesto: str
    real: str


def _normalize_colname(s: str) -> str:
    s = str(s).strip().lower()
    s = s.replace("\n", " ").replace("\t", " ")
    s = " ".join(s.split())
    return s


def auto_map_columns(df: pd.DataFrame) -> Dict[str, str]:
    """
    Intenta mapear columnas típicas a:
      Cuenta, Presupuesto, Real
    Devuelve dict canonical->original
    """
    cols = list(df.columns)
    norm_map = {_normalize_colname(c): c for c in cols}

    def pick(cands: List[str]) -> Optional[str]:
        for cand in cands:
            if cand in norm_map:
                return norm_map[cand]
        return None

    cuenta = pick(["cuenta", "concepto", "categoria", "categoría", "partida", "rubro", "item", "ítem"])
    presupuesto = pick(["presupuesto", "budget", "previsto", "plan", "planificado"])
    real = pick(["real", "actual", "ejecutado", "importe", "importe real", "gasto", "gasto real"])

    out = {}
    if cuenta: out["Cuenta"] = cuenta
    if presupuesto: out["Presupuesto"] = presupuesto
    if real: out["Real"] = real
    return out


def validate_mapping(df: pd.DataFrame, mapping: ColumnMapping) -> None:
    for col in [mapping.cuenta, mapping.presupuesto, mapping.real]:
        if col not in df.columns:
            raise ValueError(f"La columna '{col}' no existe en el Excel. Columnas: {list(df.columns)}")


def _to_number_series_es(s: pd.Series) -> pd.Series:
    """
    Convierte strings con formato ES (1.234,56 €) a float.
    - Elimina símbolos y espacios
    - Interpreta '.' como miles y ',' como decimal
    """
    x = s.astype(str).str.strip()
    x = x.str.replace("€", "", regex=False).str.replace("$", "", regex=False)
    x = x.str.replace(" ", "", regex=False)

    # Caso ES típico: 1.234,56 -> 1234.56
    x = x.str.replace(".", "", regex=False)
    x = x.str.replace(",", ".", regex=False)

    return pd.to_numeric(x, errors="coerce")


def clean_dataframe(df_raw: pd.DataFrame, mapping: ColumnMapping) -> pd.DataFrame:
    """
    Devuelve DF con columnas canonical: Cuenta, Presupuesto, Real
    Limpia NaNs y convierte numéricos.
    """
    validate_mapping(df_raw, mapping)

    df = df_raw.rename(
        columns={
            mapping.cuenta: "Cuenta",
            mapping.presupuesto: "Presupuesto",
            mapping.real: "Real",
        }
    ).copy()

    df = df[["Cuenta", "Presupuesto", "Real"]].copy()
    df["Cuenta"] = df["Cuenta"].astype(str).str.strip()

    df["Presupuesto"] = _to_number_series_es(df["Presupuesto"])
    df["Real"] = _to_number_series_es(df["Real"])

    df = df.dropna(subset=["Cuenta", "Presupuesto", "Real"])
    df = df[df["Cuenta"] != ""].reset_index(drop=True)
    return df


def compute_variances(df: pd.DataFrame) -> pd.DataFrame:
    """
    Añade:
      Var€ = Real - Presupuesto
      Var% = Var€ / Presupuesto (safe)
      Impacto = abs(Var€)
    """
    out = df.copy()
    out["Var€"] = out["Real"] - out["Presupuesto"]
    pres_safe = out["Presupuesto"].replace({0: pd.NA})
    out["Var%"] = out["Var€"] / pres_safe
    out["Impacto"] = out["Var€"].abs()
    return out


def filter_relevant(df_var: pd.DataFrame, impacto_umbral: float, var_pct_umbral: float) -> pd.DataFrame:
    rel = df_var[
        (df_var["Impacto"] >= float(impacto_umbral)) |
        (df_var["Var%"].abs() >= float(var_pct_umbral))
    ].copy()

    rel = rel.sort_values("Impacto", ascending=False).reset_index(drop=True)
    return rel


def kpis(df_var: pd.DataFrame) -> Dict[str, float]:
    total_pres = float(df_var["Presupuesto"].sum())
    total_real = float(df_var["Real"].sum())
    total_var = float(df_var["Var€"].sum())
    total_var_pct = (total_var / total_pres) if total_pres else 0.0

    return {
        "total_presupuesto": total_pres,
        "total_real": total_real,
        "total_var_eur": total_var,
        "total_var_pct": total_var_pct,
    }


def table_text(df_rel: pd.DataFrame, max_rows: int = 30) -> str:
    cols = ["Cuenta", "Presupuesto", "Real", "Var€", "Var%", "Impacto"]
    view = df_rel[cols].head(max_rows).copy()
    return view.to_string(index=False)


def to_excel_bytes(df_var: pd.DataFrame, df_rel: pd.DataFrame) -> bytes:
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="xlsxwriter") as writer:
        df_var.to_excel(writer, sheet_name="Desviaciones", index=False)
        df_rel.to_excel(writer, sheet_name="Relevantes", index=False)
    return output.getvalue()



