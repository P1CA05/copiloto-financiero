from __future__ import annotations

import re
import pandas as pd


def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    return df


ALIASES = {
    "Cuenta": [
        "Cuenta", "Concepto", "Partida", "Categoría", "Categoria", "Cuenta contable", "Descripción", "Descripcion"
    ],
    "Presupuesto": [
        "Presupuesto", "Budget", "Previsto", "Plan", "Presupuestado", "Presupuesto (€)", "Presupuesto(€)"
    ],
    "Real": [
        "Real", "Actual", "Ejecutado", "Gastado", "Ingresado", "Real (€)", "Real(€)"
    ],
}


def auto_map_columns(df: pd.DataFrame) -> dict:
    cols = list(df.columns)
    lower_to_orig = {c.lower().strip(): c for c in cols}

    mapping = {}
    for canon, options in ALIASES.items():
        found = None
        # exact
        for opt in options:
            if opt in cols:
                found = opt
                break
        # case-insensitive
        if not found:
            for opt in options:
                if opt.lower().strip() in lower_to_orig:
                    found = lower_to_orig[opt.lower().strip()]
                    break
        if found:
            mapping[canon] = found

    return mapping


def _to_number(val):
    """
    Convierte '1.234,56 €' / '1,234.56' / '1234' a float.
    """
    if pd.isna(val):
        return None
    s = str(val).strip()
    if s == "":
        return None

    s = s.replace("€", "").replace("$", "").replace(" ", "")

    # Caso europeo: 1.234,56
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    else:
        # Solo coma: decimal
        if "," in s:
            s = s.replace(".", "")
            s = s.replace(",", ".")

    s = re.sub(r"[^0-9\.\-]", "", s)

    try:
        return float(s)
    except Exception:
        return None


def validate_and_clean(df: pd.DataFrame, colmap: dict) -> tuple[pd.DataFrame, list[str], list[str]]:
    """
    Devuelve:
      df_clean (con columnas canónicas Cuenta/Presupuesto/Real)
      ok_msgs
      warn_msgs
    """
    ok, warn = [], []
    df = df.copy()

    required = ["Cuenta", "Presupuesto", "Real"]
    for r in required:
        if r not in colmap or colmap[r] not in df.columns:
            warn.append(f"Falta mapeo correcto para columna requerida: {r}")
    if warn:
        return df, ok, warn

    df = df.rename(columns={
        colmap["Cuenta"]: "Cuenta",
        colmap["Presupuesto"]: "Presupuesto",
        colmap["Real"]: "Real",
    })

    df["Cuenta"] = df["Cuenta"].astype(str).str.strip()
    df = df[df["Cuenta"].ne("")].copy()

    # Convert numéricos
    df["Presupuesto"] = df["Presupuesto"].apply(_to_number)
    df["Real"] = df["Real"].apply(_to_number)

    # Reportar NaNs
    nan_pres = df["Presupuesto"].isna().sum()
    nan_real = df["Real"].isna().sum()
    if nan_pres > 0:
        warn.append(f"Hay {nan_pres} filas con Presupuesto no numérico (se eliminarán).")
    if nan_real > 0:
        warn.append(f"Hay {nan_real} filas con Real no numérico (se eliminarán).")

    before = len(df)
    df = df.dropna(subset=["Presupuesto", "Real"])
    dropped = before - len(df)
    if dropped > 0:
        warn.append(f"Filas eliminadas por datos incompletos/no numéricos: {dropped}")
    else:
        ok.append("No se eliminaron filas por datos incompletos/no numéricos.")

    zeros = (df["Presupuesto"] == 0).sum()
    if zeros > 0:
        warn.append(f"Hay {zeros} filas con Presupuesto=0. Var% se marcará como NaN.")
    else:
        ok.append("No hay filas con Presupuesto=0.")

    ok.append("Columnas detectadas y normalizadas correctamente (Cuenta/Presupuesto/Real).")
    return df, ok, warn


def group_accounts(df: pd.DataFrame) -> pd.DataFrame:
    """
    Agrupa por Cuenta sumando Presupuesto y Real.
    """
    return df.groupby("Cuenta", as_index=False)[["Presupuesto", "Real"]].sum()


def compute_deviations(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["Var€"] = df["Real"] - df["Presupuesto"]
    df["Var%"] = df["Var€"] / df["Presupuesto"].replace({0: pd.NA})
    df["Impacto"] = df["Var€"].abs()
    return df


def select_relevant(df: pd.DataFrame, umbral_impacto: float, umbral_var_pct: float) -> pd.DataFrame:
    df = df.copy()
    cond = (df["Impacto"] >= umbral_impacto) | (df["Var%"].abs() >= umbral_var_pct)
    return df[cond].sort_values("Impacto", ascending=False).copy()


def pareto_summary(df_rel: pd.DataFrame) -> dict:
    if df_rel is None or df_rel.empty:
        return {"top80_count": 0, "top80_accounts": [], "top80_share": 0.0}

    tmp = df_rel.copy()
    total = float(tmp["Impacto"].sum())
    if total == 0:
        return {"top80_count": 0, "top80_accounts": [], "top80_share": 0.0}

    tmp = tmp.sort_values("Impacto", ascending=False)
    tmp["cum_share"] = tmp["Impacto"].cumsum() / total

    top80 = tmp[tmp["cum_share"] <= 0.80]
    if top80.empty:
        top80 = tmp.head(1)

    return {
        "top80_count": int(len(top80)),
        "top80_accounts": top80["Cuenta"].tolist(),
        "top80_share": float(top80["Impacto"].sum() / total),
    }

    }
