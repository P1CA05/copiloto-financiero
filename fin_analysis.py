from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Tuple, Optional

import pandas as pd


REQUIRED_COLS = ["Cuenta", "Presupuesto", "Real"]


@dataclass
class AnalysisResult:
    df_raw: pd.DataFrame
    df_calc: pd.DataFrame
    df_relevante: pd.DataFrame
    tabla_texto: str


def _normalize_cols(df: pd.DataFrame) -> pd.DataFrame:
    # Normaliza nombres: quita espacios, capitaliza iniciales esperadas si vienen raras
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    return df


def validate_and_load_excel(uploaded_file) -> pd.DataFrame:
    """
    uploaded_file: streamlit UploadedFile
    Devuelve DataFrame con columnas obligatorias.
    """
    # Lee excel; streamlit UploadedFile ofrece .read() en bytes
    data = uploaded_file.read()
    if not data:
        raise ValueError("El archivo está vacío o no se pudo leer.")

    bio = io.BytesIO(data)
    df = pd.read_excel(bio)
    df = _normalize_cols(df)

    missing = [c for c in REQUIRED_COLS if c not in df.columns]
    if missing:
        raise ValueError(
            f"Faltan columnas obligatorias: {missing}. Deben existir: {REQUIRED_COLS}"
        )

    # Limpieza básica
    df = df[REQUIRED_COLS].copy()
    df["Cuenta"] = df["Cuenta"].astype(str).str.strip()

    # Convierte numéricos
    for col in ["Presupuesto", "Real"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    # Elimina filas inválidas
    df = df.dropna(subset=["Cuenta", "Presupuesto", "Real"])
    return df


def compute_deviations(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["Var€"] = df["Real"] - df["Presupuesto"]

    # Evita división por 0
    df["Var%"] = df.apply(
        lambda r: (r["Var€"] / r["Presupuesto"]) if r["Presupuesto"] not in (0, 0.0) else 0.0,
        axis=1
    )

    df["Impacto"] = df["Var€"].abs()
    return df


def filter_relevant(df_calc: pd.DataFrame, umbral_impacto: float, umbral_varpct: float) -> pd.DataFrame:
    df = df_calc.copy()
    cond = (df["Impacto"] >= float(umbral_impacto)) | (df["Var%"].abs() >= float(umbral_varpct))
    df_rel = df.loc[cond].copy()

    # Ordena por impacto desc para que la IA vea primero lo importante
    df_rel = df_rel.sort_values(by="Impacto", ascending=False)
    return df_rel


def build_table_text(df_relevante: pd.DataFrame, max_rows: int = 50) -> str:
    view = df_relevante.head(max_rows).copy()
    # Redondeos para legibilidad
    if "Var%" in view.columns:
        view["Var%"] = view["Var%"].round(4)
    return view.to_string(index=False)


def run_full_analysis(
    df_raw: pd.DataFrame,
    umbral_impacto: float,
    umbral_varpct: float
) -> AnalysisResult:
    df_calc = compute_deviations(df_raw)
    df_relevante = filter_relevant(df_calc, umbral_impacto, umbral_varpct)
    tabla_texto = build_table_text(df_relevante)
    return AnalysisResult(
        df_raw=df_raw,
        df_calc=df_calc,
        df_relevante=df_relevante,
        tabla_texto=tabla_texto
    )
