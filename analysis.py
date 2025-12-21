from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd


REQUIRED_BUDGET_COLS = ["Cuenta", "Presupuesto", "Real"]


@dataclass
class BudgetAnalysisResult:
    raw_df: pd.DataFrame
    calc_df: pd.DataFrame
    relevant_df: pd.DataFrame
    kpis: Dict[str, float]
    notes: List[str]


def _normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    # Normaliza nombres de columna: quita espacios, homogeniza mayúsculas iniciales
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    return df


def _coerce_numeric(series: pd.Series) -> pd.Series:
    # Soporta números como "12.000,50" o "12,000.50"
    s = series.astype(str).str.strip()

    # Vacíos a NaN
    s = s.replace({"": np.nan, "None": np.nan, "nan": np.nan})

    # Detecta coma decimal típica ES: si hay coma y no hay punto, cambia coma->punto
    # Si hay ambos, asume formato con separador de miles y decimal.
    # Estrategia robusta:
    # - elimina separadores de miles
    # - unifica decimal a punto
    s = s.str.replace(" ", "", regex=False)

    # Caso 1: "12.345,67" -> miles "." decimal "," => "12345.67"
    s = s.str.replace(r"\.(?=\d{3}(\D|$))", "", regex=True)  # quita puntos de miles
    s = s.str.replace(",", ".", regex=False)  # coma decimal a punto

    # Caso 2: "12,345.67" -> miles "," decimal "." => "12345.67"
    # después del paso anterior podría haberse roto, pero el intento final:
    s = s.str.replace(r"(?<=\d)\.(?=\d{3}(\D|$))", "", regex=True)

    return pd.to_numeric(s, errors="coerce")


def load_excel(
    file_bytes: bytes,
    sheet_name: Optional[str] = None,
) -> pd.DataFrame:
    bio = io.BytesIO(file_bytes)
    df = pd.read_excel(bio, sheet_name=sheet_name)
    df = _normalize_columns(df)
    return df


def validate_budget_df(df: pd.DataFrame) -> Tuple[bool, List[str]]:
    errors: List[str] = []
    cols = list(df.columns)

    for c in REQUIRED_BUDGET_COLS:
        if c not in cols:
            errors.append(f"Falta la columna obligatoria: '{c}'")

    if errors:
        return False, errors

    # Normaliza Cuenta
    if df["Cuenta"].isna().all():
        errors.append("La columna 'Cuenta' está vacía.")

    # Convierte numéricos (sin modificar original todavía)
    presupuesto = _coerce_numeric(df["Presupuesto"])
    real = _coerce_numeric(df["Real"])
    if presupuesto.isna().all():
        errors.append("No se han podido interpretar números en 'Presupuesto'.")
    if real.isna().all():
        errors.append("No se han podido interpretar números en 'Real'.")

    return len(errors) == 0, errors


def compute_budget_deviations(
    df: pd.DataFrame,
    impacto_umbral: float = 1000.0,
    varpct_umbral: float = 0.10,
) -> BudgetAnalysisResult:
    notes: List[str] = []
    d = df.copy()

    d["Cuenta"] = d["Cuenta"].astype(str).str.strip()

    d["Presupuesto"] = _coerce_numeric(d["Presupuesto"])
    d["Real"] = _coerce_numeric(d["Real"])

    # Quita filas sin cuenta o sin números
    before = len(d)
    d = d.dropna(subset=["Cuenta", "Presupuesto", "Real"])
    after = len(d)
    if after < before:
        notes.append(f"Se han descartado {before-after} filas por datos incompletos.")

    d["Var€"] = d["Real"] - d["Presupuesto"]
    d["Var%"] = np.where(
        d["Presupuesto"].abs() > 0,
        d["Var€"] / d["Presupuesto"],
        np.nan,
    )
    d["Impacto"] = d["Var€"].abs()

    # Relevancia
    relevant = d[(d["Impacto"] >= float(impacto_umbral)) | (d["Var%"].abs() >= float(varpct_umbral))].copy()
    relevant = relevant.sort_values(by="Impacto", ascending=False)

    # KPIs básicos
    total_pres = float(d["Presupuesto"].sum())
    total_real = float(d["Real"].sum())
    total_var = float((total_real - total_pres))
    total_var_pct = float(total_var / total_pres) if abs(total_pres) > 0 else float("nan")

    kpis = {
        "total_presupuesto": total_pres,
        "total_real": total_real,
        "total_var_eur": total_var,
        "total_var_pct": total_var_pct,
        "num_filas": float(len(d)),
        "num_relevantes": float(len(relevant)),
    }

    # Tabla “bonita” para UI (redondeos no destructivos se hacen en la capa Streamlit)
    calc_df = d.copy()

    return BudgetAnalysisResult(
        raw_df=df,
        calc_df=calc_df,
        relevant_df=relevant,
        kpis=kpis,
        notes=notes,
    )


def dataframe_for_prompt(df_relevant: pd.DataFrame, max_rows: int = 30) -> str:
    # Reducimos columnas y filas para prompt
    cols = ["Cuenta", "Presupuesto", "Real", "Var€", "Var%", "Impacto"]
    d = df_relevant.copy()
    for c in cols:
        if c not in d.columns:
            d[c] = np.nan
    d = d[cols].head(max_rows)

    # Formato tabla texto estable
    return d.to_string(index=False)


def try_load_financial_statement(file_bytes: bytes, kind: str) -> Tuple[Optional[pd.DataFrame], List[str]]:
    """
    Carga “otros documentos” financieros en formato Excel con una heurística mínima.
    No impone un estándar rígido: solo devuelve df si puede cargar.
    kind: 'pnl' | 'balance' | 'cashflow' | 'invoices'
    """
    notes: List[str] = []
    try:
        df = load_excel(file_bytes)
        if df is None or df.empty:
            return None, [f"El Excel de {kind} está vacío."]
        df = _normalize_columns(df)
        return df, notes
    except Exception as e:
        return None, [f"No se pudo leer el Excel de {kind}: {type(e).__name__}: {e}"]



