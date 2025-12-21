from __future__ import annotations

import io
import re
from dataclasses import dataclass
from typing import Dict, Optional, Tuple, List

import numpy as np
import pandas as pd


REQUIRED_MAIN = {"Cuenta", "Presupuesto", "Real"}


def _standardize_colname(c: str) -> str:
    c = str(c).strip()
    c = re.sub(r"\s+", " ", c)
    return c


def _coerce_numeric(series: pd.Series) -> pd.Series:
    # Acepta 1.234,56 o 1234.56; quita símbolos
    s = series.astype(str).str.replace(r"[^\d,\.\-]", "", regex=True).str.strip()
    # Heurística: si hay coma y punto, asumimos coma decimal si el último separador es coma
    def parse_one(x: str) -> float:
        if x in ("", "nan", "None"):
            return np.nan
        if "," in x and "." in x:
            # decide por último separador
            if x.rfind(",") > x.rfind("."):
                x = x.replace(".", "").replace(",", ".")
            else:
                x = x.replace(",", "")
        else:
            # si solo coma, coma decimal
            if "," in x and "." not in x:
                x = x.replace(",", ".")
        try:
            return float(x)
        except Exception:
            return np.nan

    return s.map(parse_one)


def load_excel(file_bytes: bytes, sheet_name: Optional[str] = None) -> pd.DataFrame:
    bio = io.BytesIO(file_bytes)
    df = pd.read_excel(bio, sheet_name=sheet_name)
    df.columns = [_standardize_colname(c) for c in df.columns]
    return df


def normalize_main_df(df: pd.DataFrame) -> Tuple[pd.DataFrame, List[str]]:
    """
    Espera columnas mínimas: Cuenta, Presupuesto, Real.
    Acepta variaciones típicas y normaliza.
    """
    warnings = []
    df = df.copy()
    df.columns = [_standardize_colname(c) for c in df.columns]

    # aliases
    rename_map = {}
    for c in df.columns:
        lc = c.lower()
        if lc in ("cuenta", "partida", "concepto", "descripcion", "descripción"):
            rename_map[c] = "Cuenta"
        elif lc in ("presupuesto", "budget", "plan", "planificado"):
            rename_map[c] = "Presupuesto"
        elif lc in ("real", "actual", "ejecutado", "gasto real", "importe real"):
            rename_map[c] = "Real"
        elif lc in ("centro", "centro de coste", "centro de costo", "departamento", "area", "área"):
            rename_map[c] = "Centro"

    df = df.rename(columns=rename_map)

    missing = REQUIRED_MAIN - set(df.columns)
    if missing:
        raise ValueError(f"Faltan columnas obligatorias en el Excel principal: {sorted(missing)}")

    df["Cuenta"] = df["Cuenta"].astype(str).str.strip()
    df["Presupuesto"] = _coerce_numeric(df["Presupuesto"])
    df["Real"] = _coerce_numeric(df["Real"])

    # Limpieza
    before = len(df)
    df = df.dropna(subset=["Cuenta"]).copy()
    df = df[df["Cuenta"].astype(str).str.strip() != ""].copy()
    after = len(df)
    if after < before:
        warnings.append(f"Se eliminaron {before-after} filas sin 'Cuenta'.")

    # Nulos numéricos
    if df["Presupuesto"].isna().any() or df["Real"].isna().any():
        warnings.append("Hay valores no numéricos o vacíos en Presupuesto/Real (se interpretan como NaN).")

    return df, warnings


def compute_variances(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["Var€"] = out["Real"] - out["Presupuesto"]
    out["Var%"] = np.where(out["Presupuesto"].fillna(0) == 0, np.nan, out["Var€"] / out["Presupuesto"])
    out["Impacto"] = out["Var€"].abs()
    return out


def filter_relevant(df_var: pd.DataFrame, umbral_impacto: float, umbral_var_pct: float) -> pd.DataFrame:
    out = df_var.copy()
    cond = (out["Impacto"] >= float(umbral_impacto)) | (out["Var%"].abs() >= float(umbral_var_pct))
    out = out[cond].sort_values("Impacto", ascending=False)
    return out


def top_drivers(df_relev: pd.DataFrame, top_n: int = 8) -> pd.DataFrame:
    return df_relev.sort_values("Impacto", ascending=False).head(top_n).copy()


def concentration_8020(df_relev: pd.DataFrame) -> Dict[str, object]:
    if df_relev.empty:
        return {"pct_impacto_top": 0.0, "n_top": 0, "n_total": 0}
    total = df_relev["Impacto"].sum()
    df_sorted = df_relev.sort_values("Impacto", ascending=False).copy()
    df_sorted["cum"] = df_sorted["Impacto"].cumsum()
    df_sorted["cum_pct"] = df_sorted["cum"] / total
    # mínimo n para llegar a 80%
    n_top = int((df_sorted["cum_pct"] <= 0.80).sum())
    n_top = max(n_top, 1)
    pct = float(df_sorted.iloc[n_top-1]["cum_pct"])
    return {"pct_impacto_top": pct, "n_top": n_top, "n_total": int(len(df_relev))}


def detect_recurrence_from_history(
    df_history: pd.DataFrame,
    umbral_impacto: float,
    umbral_var_pct: float,
    min_repeats: int = 2,
) -> pd.DataFrame:
    """
    Espera df_history con columnas: Periodo, Cuenta, Presupuesto, Real
    Devuelve cuentas con repetición de desviación fuera de tolerancia.
    """
    df = df_history.copy()
    df.columns = [_standardize_colname(c) for c in df.columns]

    # Normalizar
    rename_map = {}
    for c in df.columns:
        lc = c.lower()
        if lc in ("periodo", "período", "mes", "month", "fecha"):
            rename_map[c] = "Periodo"
        elif lc in ("cuenta", "partida", "concepto", "descripcion", "descripción"):
            rename_map[c] = "Cuenta"
        elif lc in ("presupuesto", "budget", "plan"):
            rename_map[c] = "Presupuesto"
        elif lc in ("real", "actual", "ejecutado"):
            rename_map[c] = "Real"
        elif lc in ("centro", "centro de coste", "departamento", "area", "área"):
            rename_map[c] = "Centro"

    df = df.rename(columns=rename_map)

    required = {"Periodo", "Cuenta", "Presupuesto", "Real"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Histórico: faltan columnas obligatorias: {sorted(missing)}")

    df["Cuenta"] = df["Cuenta"].astype(str).str.strip()
    df["Presupuesto"] = _coerce_numeric(df["Presupuesto"])
    df["Real"] = _coerce_numeric(df["Real"])

    dfv = compute_variances(df)
    rel = filter_relevant(dfv, umbral_impacto, umbral_var_pct)

    if rel.empty:
        return rel

    # Cuentas repetidas
    grp = rel.groupby("Cuenta").agg(
        repeticiones=("Periodo", "nunique"),
        impacto_medio=("Impacto", "mean"),
        impacto_max=("Impacto", "max"),
    ).reset_index()

    grp = grp[grp["repeticiones"] >= int(min_repeats)].sort_values(
        ["repeticiones", "impacto_max"], ascending=False
    )
    return grp


def heatmap_by_centro(df_var: pd.DataFrame) -> Optional[pd.DataFrame]:
    if "Centro" not in df_var.columns:
        return None
    pivot = df_var.pivot_table(
        index="Centro",
        values="Var€",
        aggfunc="sum",
        fill_value=0.0
    ).sort_values("Var€", ascending=True)
    return pivot


@dataclass
class DataQuality:
    warnings: List[str]
    notes: List[str]


def build_data_quality(df_main: pd.DataFrame, df_var: pd.DataFrame) -> DataQuality:
    warnings = []
    notes = []

    if df_main["Presupuesto"].isna().mean() > 0:
        warnings.append("Hay importes de Presupuesto vacíos o no numéricos.")
    if df_main["Real"].isna().mean() > 0:
        warnings.append("Hay importes de Real vacíos o no numéricos.")

    n_zero_budget = int((df_main["Presupuesto"].fillna(0) == 0).sum())
    if n_zero_budget > 0:
        notes.append(f"{n_zero_budget} filas tienen Presupuesto = 0 (Var% puede no ser interpretable).")

    if "Centro" in df_main.columns:
        notes.append("Se detectó columna 'Centro' (se habilitan vistas por centro de coste/departamento).")

    if df_var.empty:
        warnings.append("No se han podido calcular desviaciones (dataset vacío).")

    return DataQuality(warnings=warnings, notes=notes)



