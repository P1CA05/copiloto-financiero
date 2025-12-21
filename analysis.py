from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd


# ---------------------------
# Helpers de normalización
# ---------------------------
def _clean_col(col: str) -> str:
    col = str(col).strip().lower()
    col = re.sub(r"\s+", " ", col)
    col = col.replace("€", "").replace("%", "pct")
    col = col.replace("á", "a").replace("é", "e").replace("í", "i").replace("ó", "o").replace("ú", "u")
    col = col.replace("ñ", "n")
    col = re.sub(r"[^a-z0-9_ ]+", "", col)
    col = col.replace(" ", "_")
    return col


def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [_clean_col(c) for c in df.columns]
    return df


def _to_number(series: pd.Series) -> pd.Series:
    # Acepta formatos tipo "12.345,67" o "12,345.67"
    s = series.astype(str).str.strip()
    s = s.replace({"": np.nan, "None": np.nan, "nan": np.nan})

    s = s.str.replace(r"[ €]", "", regex=True)

    # Si hay coma como decimal (y puntos como miles): 12.345,67 -> 12345.67
    s = s.str.replace(r"\.(?=\d{3}(\D|$))", "", regex=True)
    s = s.str.replace(",", ".", regex=False)

    return pd.to_numeric(s, errors="coerce")


# ---------------------------
# Mapeo automático de columnas
# ---------------------------
DEFAULT_SYNONYMS = {
    "cuenta": ["cuenta", "concepto", "partida", "categoria", "nombre_cuenta", "descripcion", "desc"],
    "presupuesto": ["presupuesto", "budget", "previsto", "plan", "planificado", "budget_eur"],
    "real": ["real", "actual", "ejecutado", "gasto_real", "importe_real", "actual_eur"],
}

OPTIONAL_SYNONYMS = {
    "fecha": ["fecha", "date"],
    "centro_coste": ["centro_coste", "centro_de_coste", "cc", "cost_center"],
    "departamento": ["departamento", "area", "depto"],
    "mes": ["mes", "month"],
    "moneda": ["moneda", "currency"],
}


def auto_map_columns(df: pd.DataFrame, required: List[str] = None) -> Dict[str, str]:
    """
    Devuelve un mapping lógico->columna_df.
    required por defecto: ["cuenta","presupuesto","real"].
    """
    if required is None:
        required = ["cuenta", "presupuesto", "real"]

    cols = list(df.columns)
    mapping: Dict[str, str] = {}

    def find_match(target: str, synonyms: List[str]) -> Optional[str]:
        for syn in synonyms:
            if syn in cols:
                return syn
        # match parcial
        for c in cols:
            for syn in synonyms:
                if syn in c:
                    return c
        return None

    for key in required:
        m = find_match(key, DEFAULT_SYNONYMS.get(key, [key]))
        if m:
            mapping[key] = m

    # opcionales
    for key, syns in OPTIONAL_SYNONYMS.items():
        m = find_match(key, syns)
        if m:
            mapping[key] = m

    return mapping


@dataclass
class ValidationResult:
    ok: bool
    errors: List[str]
    warnings: List[str]
    df: Optional[pd.DataFrame] = None
    mapping: Optional[Dict[str, str]] = None


def validate_and_clean(df: pd.DataFrame, mapping: Dict[str, str]) -> ValidationResult:
    errors: List[str] = []
    warnings: List[str] = []

    required = ["cuenta", "presupuesto", "real"]
    for r in required:
        if r not in mapping:
            errors.append(f"Falta mapear la columna requerida: '{r}'. Columnas disponibles: {list(df.columns)}")

    if errors:
        return ValidationResult(ok=False, errors=errors, warnings=warnings)

    d = df.copy()

    # Renombramos a estándar
    rename = {mapping["cuenta"]: "Cuenta", mapping["presupuesto"]: "Presupuesto", mapping["real"]: "Real"}
    d = d.rename(columns=rename)

    # Limpieza de textos
    d["Cuenta"] = d["Cuenta"].astype(str).str.strip()

    # Números
    d["Presupuesto"] = _to_number(d["Presupuesto"])
    d["Real"] = _to_number(d["Real"])

    # Validaciones
    if d["Cuenta"].isna().all():
        errors.append("La columna Cuenta está vacía.")
    if d["Presupuesto"].isna().all():
        errors.append("No se han podido leer importes numéricos en Presupuesto.")
    if d["Real"].isna().all():
        errors.append("No se han podido leer importes numéricos en Real.")

    # Filas vacías
    before = len(d)
    d = d.dropna(subset=["Cuenta"], how="all")
    after = len(d)
    if after < before:
        warnings.append(f"Se han eliminado {before - after} filas sin 'Cuenta'.")

    # Reemplazo NaN numéricos por 0 (más estable para cálculos)
    na_budget = int(d["Presupuesto"].isna().sum())
    na_real = int(d["Real"].isna().sum())
    if na_budget > 0 or na_real > 0:
        warnings.append(f"Se han rellenado NaN numéricos con 0 (Presupuesto NaN={na_budget}, Real NaN={na_real}).")
        d["Presupuesto"] = d["Presupuesto"].fillna(0)
        d["Real"] = d["Real"].fillna(0)

    return ValidationResult(ok=(len(errors) == 0), errors=errors, warnings=warnings, df=d, mapping=mapping)


# ---------------------------
# Cálculo de desviaciones
# ---------------------------
def compute_variances(df: pd.DataFrame) -> pd.DataFrame:
    d = df.copy()
    d["Var€"] = d["Real"] - d["Presupuesto"]

    # Evitar división por 0
    denom = d["Presupuesto"].replace(0, np.nan)
    d["Var%"] = d["Var€"] / denom
    d["Var%"] = d["Var%"].replace([np.inf, -np.inf], np.nan).fillna(0)

    d["Impacto"] = d["Var€"].abs()
    return d


def select_relevant(df: pd.DataFrame, impact_threshold: float, var_pct_threshold: float) -> pd.DataFrame:
    d = df.copy()
    cond = (d["Impacto"] >= float(impact_threshold)) | (d["Var%"].abs() >= float(var_pct_threshold))
    out = d.loc[cond].copy()
    out = out.sort_values(["Impacto"], ascending=False)
    out.reset_index(drop=True, inplace=True)
    return out


# ---------------------------
# KPIs / ratios (docs opcionales)
# ---------------------------
def compute_basic_ratios(pyg: Optional[pd.DataFrame] = None, balance: Optional[pd.DataFrame] = None) -> Dict[str, float]:
    """
    Ratios básicos si el usuario sube PyG y/o Balance en formato tabular.
    Espera columnas típicas (flexible): cuenta/concepto + importe.
    No fuerza: si no encuentra, simplemente no devuelve ese ratio.
    """
    ratios: Dict[str, float] = {}

    def _find_amount(df_: pd.DataFrame, patterns: List[str]) -> Optional[float]:
        if df_ is None or df_.empty:
            return None
        dfc = normalize_columns(df_)
        # detectar columna de texto e importe
        text_col = None
        amt_col = None
        for c in dfc.columns:
            if any(k in c for k in ["cuenta", "concepto", "partida", "descripcion"]):
                text_col = c
            if any(k in c for k in ["importe", "amount", "valor", "saldo", "total"]):
                amt_col = c
        if text_col is None or amt_col is None:
            return None
        tmp = dfc[[text_col, amt_col]].copy()
        tmp[amt_col] = _to_number(tmp[amt_col]).fillna(0)
        txt = tmp[text_col].astype(str).str.lower()

        for p in patterns:
            mask = txt.str.contains(p, regex=False)
            if mask.any():
                return float(tmp.loc[mask, amt_col].sum())
        return None

    # PyG: ventas, coste ventas, resultado explotación
    ventas = _find_amount(pyg, ["ventas", "ingresos", "cifra de negocios"])
    cogs = _find_amount(pyg, ["coste de ventas", "consumos", "coste ventas"])
    ebit = _find_amount(pyg, ["resultado de explotacion", "ebit", "resultado operativo"])

    if ventas is not None and ventas != 0 and cogs is not None:
        ratios["margen_bruto_pct"] = (ventas - cogs) / ventas
    if ventas is not None and ventas != 0 and ebit is not None:
        ratios["margen_ebit_pct"] = ebit / ventas

    # Balance: activo corriente, pasivo corriente, deuda, patrimonio
    ac = _find_amount(balance, ["activo corriente"])
    pc = _find_amount(balance, ["pasivo corriente"])
    deuda = _find_amount(balance, ["deuda", "pasivo no corriente", "deudas a largo plazo"])
    patrimonio = _find_amount(balance, ["patrimonio neto", "fondos propios"])

    if ac is not None and pc is not None and pc != 0:
        ratios["liquidez_corriente"] = ac / pc
    if deuda is not None and patrimonio is not None and patrimonio != 0:
        ratios["deuda_sobre_patrimonio"] = deuda / patrimonio

    return ratios


def ratios_to_markdown(ratios: Dict[str, float]) -> str:
    if not ratios:
        return "No se han podido calcular ratios con los documentos adicionales (o no se han subido)."

    lines = []
    for k, v in ratios.items():
        if "pct" in k:
            lines.append(f"- **{k}**: {v:.2%}")
        else:
            lines.append(f"- **{k}**: {v:.2f}")
    return "\n".join(lines)



