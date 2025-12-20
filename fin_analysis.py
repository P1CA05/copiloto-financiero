from __future__ import annotations

import io
import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import pandas as pd


# Aliases típicos en Excel real
ALIASES = {
    "Cuenta": ["Cuenta", "Concepto", "Partida", "Cuenta contable", "Descripción", "Descripcion"],
    "Presupuesto": ["Presupuesto", "Budget", "Plan", "Previsto", "Forecast"],
    "Real": ["Real", "Actual", "Ejecutado", "Gasto real", "Importe", "Amount"],
    # Opcional (si existe, lo usamos)
    "Tipo": ["Tipo", "Categoria", "Categoría", "Nature", "Naturaleza"],  # Ingreso/Gasto
}

REQUIRED_CANON = ["Cuenta", "Presupuesto", "Real"]


@dataclass
class KPIs:
    total_presupuesto: float
    total_real: float
    var_eur_neta: float
    var_pct_neta: float
    n_cuentas: int
    n_relevantes: int


@dataclass
class AnalysisResult:
    df_raw: pd.DataFrame
    df_calc: pd.DataFrame
    df_relevante: pd.DataFrame
    kpis: KPIs
    contexto_texto: str
    auditoria_df: pd.DataFrame


def _clean_number(x):
    if pd.isna(x):
        return None
    s = str(x).strip()
    # elimina moneda y espacios
    s = s.replace("€", "").replace("$", "").replace(" ", "")
    # convierte formato europeo 1.234,56 -> 1234.56
    if re.match(r"^-?\d{1,3}(\.\d{3})*(,\d+)?$", s):
        s = s.replace(".", "").replace(",", ".")
    # si viene 1,234.56 (usa coma miles), quitamos comas
    if re.match(r"^-?\d{1,3}(,\d{3})*(\.\d+)?$", s):
        s = s.replace(",", "")
    try:
        return float(s)
    except:
        return None


def detect_sheet_names(uploaded_file) -> List[str]:
    data = uploaded_file.read()
    bio = io.BytesIO(data)
    xls = pd.ExcelFile(bio)
    return xls.sheet_names


def load_excel(uploaded_file, sheet_name: Optional[str] = None) -> pd.DataFrame:
    data = uploaded_file.read()
    if not data:
        raise ValueError("Archivo vacío o ilegible.")
    bio = io.BytesIO(data)
    df = pd.read_excel(bio, sheet_name=sheet_name)
    df.columns = [str(c).strip() for c in df.columns]
    return df


def map_columns(df: pd.DataFrame) -> Tuple[pd.DataFrame, Dict[str, str]]:
    """
    Encuentra columnas por alias y las renombra a canónicas.
    Devuelve df reducido + mapping (canon -> original).
    """
    cols = list(df.columns)
    mapping: Dict[str, str] = {}

    def find_col(canon: str) -> Optional[str]:
        for alias in ALIASES.get(canon, []):
            for c in cols:
                if str(c).strip().lower() == alias.strip().lower():
                    return c
        return None

    for canon in REQUIRED_CANON:
        found = find_col(canon)
        if not found:
            raise ValueError(f"Falta columna obligatoria '{canon}'. Columnas encontradas: {cols}")
        mapping[canon] = found

    # opcional
    tipo_col = find_col("Tipo")
    if tipo_col:
        mapping["Tipo"] = tipo_col

    out = df[[mapping["Cuenta"], mapping["Presupuesto"], mapping["Real"]]].copy()
    out.columns = ["Cuenta", "Presupuesto", "Real"]

    if "Tipo" in mapping:
        out["Tipo"] = df[mapping["Tipo"]].astype(str).str.strip()

    out["Cuenta"] = out["Cuenta"].astype(str).str.strip()
    out["Presupuesto"] = out["Presupuesto"].apply(_clean_number)
    out["Real"] = out["Real"].apply(_clean_number)

    out = out.dropna(subset=["Cuenta", "Presupuesto", "Real"])
    return out, mapping


def infer_tipo(cuenta: str) -> str:
    """
    Heurística simple: si contiene ventas/ingresos -> Ingreso, si contiene alquiler/marketing/rrhh/etc -> Gasto
    """
    c = cuenta.lower()
    ingresos_kw = ["venta", "ventas", "ingreso", "ingresos", "facturación", "facturacion"]
    gastos_kw = ["gasto", "coste", "costo", "marketing", "personal", "rrhh", "alquiler", "viaje", "servicio", "software", "suministro", "proveedor"]

    if any(k in c for k in ingresos_kw):
        return "Ingreso"
    if any(k in c for k in gastos_kw):
        return "Gasto"
    # default conservador: gasto
    return "Gasto"


def add_tipo(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    if "Tipo" not in df.columns:
        df["Tipo"] = df["Cuenta"].apply(infer_tipo)
    else:
        # normaliza
        df["Tipo"] = df["Tipo"].str.lower().map(
            lambda x: "Ingreso" if "ing" in x or "venta" in x else ("Gasto" if "gas" in x or "cost" in x else "Gasto")
        )
    return df


def compute(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["Var€"] = df["Real"] - df["Presupuesto"]
    df["Var%"] = df.apply(lambda r: (r["Var€"] / r["Presupuesto"]) if r["Presupuesto"] not in (0, 0.0) else 0.0, axis=1)
    df["Impacto"] = df["Var€"].abs()

    # Favorable/Desfavorable según tipo
    # Ingreso: Var€>0 favorable, Gasto: Var€<0 favorable (gastar menos)
    def fav(row):
        if row["Tipo"] == "Ingreso":
            return "Favorable" if row["Var€"] > 0 else ("Desfavorable" if row["Var€"] < 0 else "Neutro")
        return "Favorable" if row["Var€"] < 0 else ("Desfavorable" if row["Var€"] > 0 else "Neutro")

    df["Lectura"] = df.apply(fav, axis=1)

    return df


def outliers_by_zscore(df: pd.DataFrame, z: float = 2.5) -> pd.Series:
    imp = df["Impacto"].astype(float)
    if len(imp) < 3:
        return pd.Series([False] * len(df), index=df.index)
    mu = imp.mean()
    sd = imp.std(ddof=0)
    if sd == 0:
        return pd.Series([False] * len(df), index=df.index)
    zscore = (imp - mu) / sd
    return zscore.abs() >= z


def filter_relevant_professional(
    df_calc: pd.DataFrame,
    umbral_impacto_gasto: float,
    umbral_varpct_gasto: float,
    umbral_impacto_ingreso: float,
    umbral_varpct_ingreso: float
) -> pd.DataFrame:
    df = df_calc.copy()

    is_ing = df["Tipo"].eq("Ingreso")
    is_gas = df["Tipo"].eq("Gasto")

    cond_ing = is_ing & ((df["Impacto"] >= umbral_impacto_ingreso) | (df["Var%"].abs() >= umbral_varpct_ingreso))
    cond_gas = is_gas & ((df["Impacto"] >= umbral_impacto_gasto) | (df["Var%"].abs() >= umbral_varpct_gasto))
    df_rel = df.loc[cond_ing | cond_gas].copy()

    df_rel["Outlier"] = outliers_by_zscore(df_rel)
    df_rel = df_rel.sort_values(by=["Outlier", "Impacto"], ascending=[False, False])

    return df_rel


def build_kpis(df_calc: pd.DataFrame, df_rel: pd.DataFrame) -> KPIs:
    total_p = float(df_calc["Presupuesto"].sum())
    total_r = float(df_calc["Real"].sum())
    var_e = total_r - total_p
    var_pct = (var_e / total_p) if total_p not in (0, 0.0) else 0.0
    return KPIs(
        total_presupuesto=total_p,
        total_real=total_r,
        var_eur_neta=var_e,
        var_pct_neta=var_pct,
        n_cuentas=len(df_calc),
        n_relevantes=len(df_rel)
    )


def build_auditoria(df_rel: pd.DataFrame) -> pd.DataFrame:
    """
    Checklist de evidencias por tipo de cuenta (heurística).
    """
    rows = []
    for _, r in df_rel.iterrows():
        cuenta = str(r["Cuenta"])
        tipo = str(r["Tipo"])
        lectura = str(r["Lectura"])

        checklist = []
        c = cuenta.lower()

        if "marketing" in c:
            checklist = ["Informe campañas", "CPC/CPA/ROAS", "Facturas agencia", "Calendario campañas"]
        elif "personal" in c or "rrhh" in c:
            checklist = ["Altas/bajas mes", "Horas extra", "Cambios salariales", "Planificación plantilla"]
        elif "viaje" in c:
            checklist = ["Dietas", "Billetes y hoteles", "Motivo del viaje", "Política de gastos"]
        elif "servicio" in c or "extern" in c:
            checklist = ["Contratos proveedores", "Órdenes de compra", "Detalle facturas", "Motivo del incremento"]
        elif "software" in c:
            checklist = ["Renovaciones", "Nuevas licencias", "Usuarios activos", "Optimización licencias"]
        elif tipo == "Ingreso":
            checklist = ["Volumen (unidades)", "Precio medio", "Mix de producto", "Pipeline comercial / conversión"]
        else:
            checklist = ["Detalle contable", "Facturas/recibos", "Aprobaciones", "Explicación del responsable"]

        rows.append({
            "Cuenta": cuenta,
            "Tipo": tipo,
            "Lectura": lectura,
            "Checklist evidencias": " | ".join(checklist)
        })

    return pd.DataFrame(rows)


def build_context_text(kpis: KPIs, df_rel: pd.DataFrame) -> str:
    top = df_rel.head(15).copy()
    if "Var%" in top.columns:
        top["Var%"] = top["Var%"].round(4)

    tabla = top[["Cuenta", "Tipo", "Presupuesto", "Real", "Var€", "Var%", "Impacto", "Lectura", "Outlier"]].to_string(index=False)

    return f"""
KPIs globales:
- Total Presupuesto: {kpis.total_presupuesto:,.2f}
- Total Real: {kpis.total_real:,.2f}
- Desviación neta (Real - Presupuesto): {kpis.var_eur_neta:,.2f}
- Desviación neta %: {kpis.var_pct_neta:.2%}
- Nº cuentas: {kpis.n_cuentas}
- Nº relevantes: {kpis.n_relevantes}

Tabla de desviaciones relevantes (Top 15 por impacto/outlier):
{tabla}
""".strip()


def compare_months(df_calc_current: pd.DataFrame, df_calc_prev: pd.DataFrame) -> pd.DataFrame:
    """
    Une por Cuenta + Tipo y calcula deltas de Real y Var€ vs mes anterior.
    """
    a = df_calc_current.copy()
    b = df_calc_prev.copy()

    key = ["Cuenta", "Tipo"]
    a = a[key + ["Presupuesto", "Real", "Var€"]].rename(columns={
        "Presupuesto": "Presupuesto_actual",
        "Real": "Real_actual",
        "Var€": "Var€_actual"
    })
    b = b[key + ["Presupuesto", "Real", "Var€"]].rename(columns={
        "Presupuesto": "Presupuesto_prev",
        "Real": "Real_prev",
        "Var€": "Var€_prev"
    })

    m = a.merge(b, on=key, how="outer").fillna(0.0)
    m["Δ Real"] = m["Real_actual"] - m["Real_prev"]
    m["Δ Var€"] = m["Var€_actual"] - m["Var€_prev"]
    return m.sort_values(by="Δ Var€", ascending=False)


def full_pipeline(
    df_raw_mapped: pd.DataFrame,
    umbral_gasto_imp: float,
    umbral_gasto_pct: float,
    umbral_ing_imp: float,
    umbral_ing_pct: float
) -> AnalysisResult:
    df_t = add_tipo(df_raw_mapped)
    df_calc = compute(df_t)
    df_rel = filter_relevant_professional(df_calc, umbral_gasto_imp, umbral_gasto_pct, umbral_ing_imp, umbral_ing_pct)
    kpis = build_kpis(df_calc, df_rel)
    auditoria = build_auditoria(df_rel)
    contexto = build_context_text(kpis, df_rel)

    return AnalysisResult(
        df_raw=df_t,
        df_calc=df_calc,
        df_relevante=df_rel,
        kpis=kpis,
        contexto_texto=contexto,
        auditoria_df=auditoria
    )

