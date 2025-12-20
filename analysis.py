from __future__ import annotations
import pandas as pd


REQUIRED_COLS_CANON = ["Cuenta", "Presupuesto", "Real"]

ALIASES = {
    "cuenta": "Cuenta",
    "concepto": "Cuenta",
    "partida": "Cuenta",
    "presupuesto": "Presupuesto",
    "budget": "Presupuesto",
    "real": "Real",
    "actual": "Real",
    "ejecutado": "Real",
}

def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    # Normaliza nombres por si vienen con espacios o mayúsculas raras
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    return df

def auto_map_columns(df: pd.DataFrame) -> dict:
    # intenta mapear columnas a Cuenta/Presupuesto/Real
    mapping = {}
    lower_map = {c.lower().strip(): c for c in df.columns}
    for k, canon in ALIASES.items():
        if k in lower_map and canon not in mapping:
            mapping[canon] = lower_map[k]
    return mapping

def validate_and_clean(df: pd.DataFrame, colmap: dict) -> tuple[pd.DataFrame, list[str], list[str]]:
    """
    Devuelve: df_limpio, ok_messages, warn_messages
    """
    ok, warn = [], []
    df = df.copy()

    # Column existence
    for canon in REQUIRED_COLS_CANON:
        if canon not in colmap:
            warn.append(f"Falta mapeo para columna requerida: {canon}")
    if warn:
        return df, ok, warn

    c_cuenta = colmap["Cuenta"]
    c_presu = colmap["Presupuesto"]
    c_real = colmap["Real"]

    # Rename to canonical
    df = df.rename(columns={c_cuenta: "Cuenta", c_presu: "Presupuesto", c_real: "Real"})

    # Strip Cuenta
    df["Cuenta"] = df["Cuenta"].astype(str).str.strip()

    # Numeric conversion
    for col in ["Presupuesto", "Real"]:
        before_na = df[col].isna().sum()
        df[col] = pd.to_numeric(df[col], errors="coerce")
        after_na = df[col].isna().sum()
        if after_na > before_na:
            warn.append(f"Valores no numéricos detectados en '{col}'. Se convirtieron a NaN: +{after_na - before_na}")

    # Drop rows without required values
    before = len(df)
    df = df.dropna(subset=["Cuenta", "Presupuesto", "Real"])
    dropped = before - len(df)
    if dropped > 0:
        warn.append(f"Filas eliminadas por datos incompletos (Cuenta/Presupuesto/Real): {dropped}")
    else:
        ok.append("No se eliminaron filas por datos incompletos.")

    # Presupuesto = 0
    zeros = (df["Presupuesto"] == 0).sum()
    if zeros > 0:
        warn.append(f"Hay {zeros} filas con Presupuesto=0. Var% no será interpretable ahí (se gestionará como NaN).")
    else:
        ok.append("No hay filas con Presupuesto=0.")

    return df, ok, warn

def compute_deviations(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["Var€"] = df["Real"] - df["Presupuesto"]

    # Evitar división por cero
    df["Var%"] = df["Var€"] / df["Presupuesto"].replace({0: pd.NA})
    df["Impacto"] = df["Var€"].abs()
    return df

def select_relevant(df: pd.DataFrame, umbral_impacto: float, umbral_var_pct: float) -> pd.DataFrame:
    df = df.copy()
    cond = (df["Impacto"] >= umbral_impacto) | (df["Var%"].abs() >= umbral_var_pct)
    out = df[cond].sort_values(["Impacto"], ascending=False)
    return out

def pareto_summary(df_relevante: pd.DataFrame) -> dict:
    if df_relevante.empty:
        return {"top80_count": 0, "top80_accounts": [], "top80_share": 0.0}

    tmp = df_relevante.copy()
    tmp["Impacto"] = tmp["Impacto"].astype(float)
    total = tmp["Impacto"].sum()
    tmp = tmp.sort_values("Impacto", ascending=False)
    tmp["cum_share"] = tmp["Impacto"].cumsum() / total if total else 0

    top80 = tmp[tmp["cum_share"] <= 0.80]
    if top80.empty:
        top80 = tmp.head(1)

    return {
        "top80_count": len(top80),
        "top80_accounts": top80["Cuenta"].tolist(),
        "top80_share": float(top80["Impacto"].sum() / total) if total else 0.0,
    }
