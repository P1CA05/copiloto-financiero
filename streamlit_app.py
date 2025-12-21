from __future__ import annotations

import os
from typing import Optional, Tuple

import pandas as pd
import streamlit as st
from openai import OpenAI

from analysis import (
    normalize_columns,
    auto_map_columns,
    validate_and_clean,
    compute_variances,
    select_relevant,
    compute_basic_ratios,
    ratios_to_markdown,
)
from prompts import resumen_ejecutivo_prompt, qa_prompt
from reporting import df_to_excel_bytes, build_report_markdown, to_txt_bytes


# -------------------------
# Config general Streamlit
# -------------------------
st.set_page_config(
    page_title="Copiloto Financiero",
    page_icon="📊",
    layout="wide",
)

st.markdown(
    """
    <style>
    .block-container {padding-top: 1.2rem; padding-bottom: 2rem;}
    [data-testid="stSidebar"] {min-width: 320px; max-width: 420px;}
    </style>
    """,
    unsafe_allow_html=True,
)


# -------------------------
# Utilidades
# -------------------------
@st.cache_data(show_spinner=False)
def read_excel(file) -> pd.DataFrame:
    return pd.read_excel(file)


def get_openai_client() -> Optional[OpenAI]:
    # Prioridad: secrets -> env -> input
    key = None
    if "OPENAI_API_KEY" in st.secrets:
        key = st.secrets["OPENAI_API_KEY"]
    elif os.getenv("OPENAI_API_KEY"):
        key = os.getenv("OPENAI_API_KEY")
    elif "openai_key" in st.session_state and st.session_state.openai_key:
        key = st.session_state.openai_key

    if not key:
        return None
    return OpenAI(api_key=key)


def df_to_table_text(df: pd.DataFrame, max_rows: int = 50) -> str:
    if df.empty:
        return ""
    return df.head(max_rows).to_string(index=False)


def safe_float(x, default=0.0) -> float:
    try:
        return float(x)
    except Exception:
        return float(default)


# -------------------------
# Sidebar (configuración)
# -------------------------
st.sidebar.title("⚙️ Configuración")

model = st.sidebar.selectbox("Modelo", ["gpt-4o-mini", "gpt-4o"], index=0)

impact_threshold = st.sidebar.number_input("Umbral Impacto (€)", min_value=0.0, value=1000.0, step=100.0)
var_pct_threshold = st.sidebar.number_input("Umbral Var% (ej. 0.10 = 10%)", min_value=0.0, value=0.10, step=0.01)

st.sidebar.divider()
st.sidebar.subheader("🔐 API Key")
st.sidebar.caption("Recomendado: guarda la key en Streamlit Cloud → App settings → Secrets.")
if "OPENAI_API_KEY" not in st.secrets and not os.getenv("OPENAI_API_KEY"):
    st.sidebar.text_input("OPENAI_API_KEY (temporal)", type="password", key="openai_key")

st.sidebar.divider()
st.sidebar.subheader("📌 Ayuda rápida")
st.sidebar.write(
    "- Sube un Excel con columnas **Cuenta / Presupuesto / Real**.\n"
    "- Opcional: sube PyG y Balance para ratios.\n"
    "- Genera informe y descárgalo."
)


# -------------------------
# Título
# -------------------------
st.title("📊 Copiloto Financiero")
st.caption("Análisis de desviaciones presupuestarias, KPIs y generación de informe ejecutivo con IA.")


# -------------------------
# Uploaders (documentos)
# -------------------------
with st.container(border=True):
    st.subheader("1) Documentos de entrada")

    col1, col2 = st.columns([1.3, 1])

    with col1:
        st.markdown("### Presupuesto vs Real (obligatorio)")
        file_budget = st.file_uploader(
            "Sube tu Excel (.xlsx / .xlsm)",
            type=["xlsx", "xlsm"],
            key="file_budget",
            help="Debe contener columnas tipo: Cuenta, Presupuesto, Real",
        )

    with col2:
        st.markdown("### Documentos adicionales (opcionales)")
        file_pyg = st.file_uploader("PyG (Pérdidas y Ganancias) Excel", type=["xlsx", "xlsm"], key="file_pyg")
        file_balance = st.file_uploader("Balance Excel", type=["xlsx", "xlsm"], key="file_balance")
        # En futuras iteraciones: cashflow, mayor, aging, etc. (ya dejaremos hooks)

    st.info(
        "Consejo: Si tu empresa exporta desde ERP (Sage, A3, Holded, SAP B1, Odoo), normalmente puedes obtener "
        "Presupuesto vs Real + PyG + Balance en Excel."
    )


# -------------------------
# Pipeline principal
# -------------------------
if not file_budget:
    st.stop()

# 2) Lectura + normalización
df_raw = read_excel(file_budget)
df_norm = normalize_columns(df_raw)

mapping = auto_map_columns(df_norm)
val = validate_and_clean(df_norm, mapping)

if not val.ok:
    st.error("No se puede procesar el Excel por estos motivos:")
    for e in val.errors:
        st.write(f"- {e}")
    st.stop()

df_input = val.df

# 3) Cálculo
df_calc = compute_variances(df_input)
df_relevant = select_relevant(df_calc, impact_threshold=impact_threshold, var_pct_threshold=var_pct_threshold)

criterios = {"impacto": impact_threshold, "var_pct": var_pct_threshold}


# 4) Ratios con docs opcionales
ratios = {}
pyg_df = None
bal_df = None
if file_pyg:
    pyg_df = read_excel(file_pyg)
if file_balance:
    bal_df = read_excel(file_balance)

if pyg_df is not None or bal_df is not None:
    ratios = compute_basic_ratios(pyg=pyg_df, balance=bal_df)

ratios_md = ratios_to_markdown(ratios)


# -------------------------
# Vistas (Tabs)
# -------------------------
tabs = st.tabs(
    [
        "📄 Vista previa",
        "🧮 Desviaciones",
        "🎯 Relevantes",
        "🤖 Informe IA",
        "💬 Preguntas",
        "⬇️ Descargas",
    ]
)

with tabs[0]:
    st.subheader("2) Vista previa de datos")
    st.dataframe(df_input, use_container_width=True)

    if pyg_df is not None or bal_df is not None:
        st.subheader("Ratios / KPIs")
        st.markdown(ratios_md)

with tabs[1]:
    st.subheader("3) Desviaciones calculadas")
    st.dataframe(df_calc, use_container_width=True)

    st.caption("Var% se calcula sobre Presupuesto. Si Presupuesto es 0, Var% se fuerza a 0 para estabilidad.")

with tabs[2]:
    st.subheader("4) Filas relevantes")
    st.write(f"Filas relevantes: **{len(df_relevant)}**")

    if df_relevant.empty:
        st.warning("No hay filas relevantes con los umbrales actuales. Baja el umbral de impacto o Var%.")
    else:
        st.dataframe(df_relevant, use_container_width=True)

with tabs[3]:
    st.subheader("5) Generar informe ejecutivo con IA")

    client = get_openai_client()
    if not client:
        st.warning("No hay API Key configurada. Ve a la barra lateral y añádela (temporal) o guárdala en Secrets.")
        st.stop()

    with st.expander("Ver tabla enviada a la IA"):
        st.text(df_to_table_text(df_relevant if not df_relevant.empty else df_calc, max_rows=80))

    if st.button("Generar informe", type="primary"):
        with st.spinner("Generando informe..."):
            tabla = df_to_table_text(df_relevant if not df_relevant.empty else df_calc, max_rows=80)
            prompt = resumen_ejecutivo_prompt(
                tabla,
                contexto={"criterios": criterios, "ratios_md": ratios_md},
            )
            resp = client.chat.completions.create(
                model=model,
                messages=[{"role": "user", "content": prompt}],
            )
            st.session_state["ai_report"] = resp.choices[0].message.content

    ai_report = st.session_state.get("ai_report", "")
    if ai_report:
        st.success("Informe generado.")
        st.markdown("### Informe")
        st.markdown(ai_report)

with tabs[4]:
    st.subheader("Preguntas sobre el informe / desviaciones")
    client = get_openai_client()
    if not client:
        st.warning("No hay API Key configurada.")
        st.stop()

    pregunta = st.text_input("Escribe tu pregunta (ej: “¿Qué partidas explican el mayor sobrecoste?”)")
    if st.button("Responder"):
        if not pregunta.strip():
            st.warning("Escribe una pregunta.")
        else:
            with st.spinner("Pensando..."):
                tabla = df_to_table_text(df_relevant if not df_relevant.empty else df_calc, max_rows=80)
                prompt = qa_prompt(
                    pregunta=pregunta,
                    tabla=tabla,
                    contexto={"criterios": criterios, "ratios_md": ratios_md},
                )
                resp = client.chat.completions.create(
                    model=model,
                    messages=[{"role": "user", "content": prompt}],
                )
                st.markdown(resp.choices[0].message.content)

with tabs[5]:
    st.subheader("Descargas")

    ai_report = st.session_state.get("ai_report", "")

    report_md = build_report_markdown(
        df_input=df_input,
        df_calc=df_calc,
        df_relevant=df_relevant,
        ai_report=ai_report,
        ratios_md=ratios_md,
        criterios=criterios,
    )

    st.download_button(
        "Descargar informe (.md)",
        data=to_txt_bytes(report_md),
        file_name="informe_copiloto_financiero.md",
        mime="text/markdown",
    )

    if ai_report:
        st.download_button(
            "Descargar informe IA (.txt)",
            data=to_txt_bytes(ai_report),
            file_name="informe_ia.txt",
            mime="text/plain",
        )

    excel_bytes = df_to_excel_bytes(
        {
            "Input": df_input,
            "Desviaciones": df_calc,
            "Relevantes": df_relevant,
        }
    )
    st.download_button(
        "Descargar tablas (Excel)",
        data=excel_bytes,
        file_name="tablas_copiloto_financiero.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )




