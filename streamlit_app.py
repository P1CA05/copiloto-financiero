from __future__ import annotations

import os
from datetime import datetime
from typing import Optional, List

import streamlit as st
import pandas as pd
from openai import OpenAI

from fin_analysis import (
    detect_sheet_names, load_excel, map_columns, full_pipeline,
    compare_months
)
from prompts import informe_ejecutivo_prompt, qa_prompt
from reporting import build_excel_bytes, build_pdf_bytes


# --------------------
# Config
# --------------------
st.set_page_config(page_title="Copiloto Financiero", page_icon="📊", layout="wide")
st.title("📊 Copiloto Financiero (versión profesional)")
st.caption("Motor financiero robusto + informe ejecutivo con IA + exports (Excel/PDF).")


# --------------------
# Key / OpenAI
# --------------------
def get_api_key() -> Optional[str]:
    if "OPENAI_API_KEY" in st.secrets:
        return st.secrets["OPENAI_API_KEY"]
    return os.getenv("OPENAI_API_KEY")

@st.cache_resource
def get_client(api_key: str) -> OpenAI:
    return OpenAI(api_key=api_key)

def call_llm(client: OpenAI, model: str, prompt: str) -> str:
    resp = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.2
    )
    return resp.choices[0].message.content.strip()


api_key = get_api_key()
if not api_key:
    st.error(
        "No hay API key configurada.\n\n"
        "Streamlit Cloud → Manage app → Settings → Secrets:\n"
        'OPENAI_API_KEY = "sk-..."'
    )
    st.stop()

client = get_client(api_key)


# --------------------
# Sidebar profesional
# --------------------
with st.sidebar:
    st.header("⚙️ Configuración")
    model = st.selectbox("Modelo", ["gpt-4o-mini", "gpt-4.1-mini", "gpt-4o"], index=0)

    st.subheader("Umbrales por tipo")
    st.caption("Reglas distintas para Ingresos y Gastos (lectura profesional).")

    st.markdown("**Gastos/Costes**")
    umbral_gasto_imp = st.number_input("Impacto mínimo (€) - Gastos", min_value=0.0, value=1000.0, step=100.0)
    umbral_gasto_pct = st.number_input("Var% mínimo - Gastos", min_value=0.0, value=0.10, step=0.01)

    st.markdown("**Ingresos/Ventas**")
    umbral_ing_imp = st.number_input("Impacto mínimo (€) - Ingresos", min_value=0.0, value=1500.0, step=100.0)
    umbral_ing_pct = st.number_input("Var% mínimo - Ingresos", min_value=0.0, value=0.05, step=0.01)

    st.divider()
    st.subheader("Debug")
    show_debug = st.toggle("Mostrar panel debug", value=False)


# --------------------
# Estado
# --------------------
if "result" not in st.session_state:
    st.session_state.result = None
if "informe" not in st.session_state:
    st.session_state.informe = ""
if "qa_history" not in st.session_state:
    st.session_state.qa_history = []  # list of (q,a)


# --------------------
# 1) Excel actual
# --------------------
st.header("1) Subir Excel (mes actual)")
uploaded = st.file_uploader("Excel (.xlsx/.xlsm)", type=["xlsx", "xlsm"], key="current")

if not uploaded:
    st.info("Sube un Excel real con columnas (o equivalentes): Cuenta/Concepto, Presupuesto/Budget, Real/Actual.")
    st.stop()

# hojas
try:
    # ojo: detect_sheet_names consume el stream, por eso pedimos al usuario el sheet usando recarga con read.
    # hacemos un truco: guardamos bytes
    file_bytes = uploaded.getvalue()
    class _Tmp:
        def __init__(self, b): self._b=b
        def read(self): return self._b
    tmp = _Tmp(file_bytes)
    sheets = detect_sheet_names(tmp)
except Exception as e:
    st.error(f"No se pudieron leer las hojas del Excel: {e}")
    st.stop()

sheet = st.selectbox("Selecciona la hoja", sheets, index=0)

# cargar df
try:
    tmp2 = _Tmp(file_bytes)
    df0 = load_excel(tmp2, sheet_name=sheet)
    df_mapped, colmap = map_columns(df0)
except Exception as e:
    st.error(f"Error leyendo/mapeando Excel: {e}")
    st.stop()


# --------------------
# 2) Comparativo opcional
# --------------------
st.header("2) (Opcional) Subir Excel mes anterior para comparativo")
uploaded_prev = st.file_uploader("Excel mes anterior (opcional)", type=["xlsx", "xlsm"], key="prev")

df_prev_calc = None
comparativo_df = None

if uploaded_prev:
    try:
        prev_bytes = uploaded_prev.getvalue()
        tmp_prev = _Tmp(prev_bytes)
        sheets_prev = detect_sheet_names(tmp_prev)
        sheet_prev = st.selectbox("Hoja (mes anterior)", sheets_prev, index=0)

        tmp_prev2 = _Tmp(prev_bytes)
        df_prev0 = load_excel(tmp_prev2, sheet_name=sheet_prev)
        df_prev_mapped, _ = map_columns(df_prev0)

        # pipeline parcial (solo para tener df_calc)
        from fin_analysis import add_tipo, compute
        df_prev_calc = compute(add_tipo(df_prev_mapped))
    except Exception as e:
        st.warning(f"No se pudo preparar el comparativo: {e}")
        df_prev_calc = None


# --------------------
# 3) Pipeline profesional
# --------------------
result = full_pipeline(
    df_mapped,
    umbral_gasto_imp, umbral_gasto_pct,
    umbral_ing_imp, umbral_ing_pct
)
st.session_state.result = result

# comparativo
if df_prev_calc is not None:
    comparativo_df = compare_months(result.df_calc, df_prev_calc)


# --------------------
# UI: Resumen KPI + tablas
# --------------------
st.header("3) Resumen ejecutivo (KPIs)")
k = result.kpis
c1, c2, c3, c4 = st.columns(4)
c1.metric("Total Presupuesto", f"{k.total_presupuesto:,.2f} €")
c2.metric("Total Real", f"{k.total_real:,.2f} €")
c3.metric("Desviación neta (€)", f"{k.var_eur_neta:,.2f} €")
c4.metric("Desviación neta (%)", f"{k.var_pct_neta:.2%}")

st.caption(f"Nº cuentas: {k.n_cuentas} | Nº relevantes: {k.n_relevantes}")

st.header("4) Vista previa y cálculos")
tab1, tab2, tab3, tab4 = st.tabs(["Datos (normalizados)", "Calculado", "Relevantes", "Auditoría"])

with tab1:
    st.dataframe(result.df_raw, use_container_width=True)

with tab2:
    st.dataframe(result.df_calc, use_container_width=True)

with tab3:
    st.dataframe(result.df_relevante, use_container_width=True)

with tab4:
    st.dataframe(result.auditoria_df, use_container_width=True)

if comparativo_df is not None:
    st.header("5) Comparativo vs mes anterior")
    st.dataframe(comparativo_df, use_container_width=True)

if show_debug:
    st.subheader("Debug: contexto enviado a IA")
    st.code(result.contexto_texto)


# --------------------
# 6) IA: Informe + Q&A con memoria
# --------------------
st.header("6) Informe ejecutivo con IA")
colA, colB = st.columns([1, 1])

with colA:
    if st.button("Generar informe (IA)", type="primary"):
        prompt = informe_ejecutivo_prompt(result.contexto_texto)
        try:
            st.session_state.informe = call_llm(client, model, prompt)
            st.success("Informe generado.")
        except Exception as e:
            st.error(f"Error al generar informe: {e}")

    if st.session_state.informe:
        st.subheader("📌 Informe")
        st.write(st.session_state.informe)

with colB:
    st.subheader("Preguntas rápidas (IA)")
    preguntas_guiadas = [
        "¿Qué revisar primero y por qué?",
        "Top 3 desviaciones desfavorables por impacto y acción recomendada",
        "¿Qué outliers hay y cómo validarlos?",
        "¿Qué datos faltan para confirmar las hipótesis principales?",
        "¿Qué recortes/ajustes propondrías sin afectar operación?"
    ]
    pq = st.selectbox("Selecciona una pregunta", preguntas_guiadas, index=0)
    if st.button("Responder", key="qa_btn"):
        contexto = result.contexto_texto
        if comparativo_df is not None:
            contexto += "\n\nComparativo vs mes anterior (resumen):\n" + comparativo_df.head(10).to_string(index=False)

        prompt = qa_prompt(pq, contexto)
        try:
            ans = call_llm(client, model, prompt)
            st.session_state.qa_history.append((pq, ans))
        except Exception as e:
            st.error(f"Error en Q&A: {e}")

    if st.session_state.qa_history:
        st.markdown("**Historial Q&A**")
        for q, a in st.session_state.qa_history[-5:]:
            st.markdown(f"**Q:** {q}")
            st.write(a)

st.divider()


# --------------------
# 7) Descargas profesionales (Excel + PDF)
# --------------------
st.header("7) Descargas")

# Excel con pestañas
sheets = {
    "Raw_normalizado": result.df_raw,
    "Calculado": result.df_calc,
    "Relevantes": result.df_relevante,
    "Auditoria": result.auditoria_df,
}
if comparativo_df is not None:
    sheets["Comparativo"] = comparativo_df

excel_bytes = build_excel_bytes(sheets)
st.download_button(
    "Descargar resultados (Excel)",
    data=excel_bytes,
    file_name="copiloto_financiero_resultados.xlsx",
    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)

# PDF del informe (si existe)
if st.session_state.informe:
    today = datetime.now().strftime("%Y-%m-%d")
    subtitle = f"Generado: {today} | Modelo: {model} | Relevantes: {k.n_relevantes}"
    pdf_bytes = build_pdf_bytes(
        title="Informe Ejecutivo - Copiloto Financiero",
        subtitle=subtitle,
        body_text=st.session_state.informe
    )
    st.download_button(
        "Descargar informe (PDF)",
        data=pdf_bytes,
        file_name="informe_ejecutivo.pdf",
        mime="application/pdf"
    )
else:
    st.info("Genera el informe con IA para habilitar la descarga en PDF.")


st.caption("Recomendación: no subas ni guardes nunca la API key en GitHub. Usa Secrets de Streamlit Cloud.")



