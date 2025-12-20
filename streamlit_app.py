from __future__ import annotations

import os
from typing import Optional, List

import pandas as pd
import streamlit as st
from openai import OpenAI

from fin_analysis import validate_and_load_excel, run_full_analysis
from prompts import resumen_ejecutivo_prompt, respuesta_pregunta_prompt


# -------------------------
# Config general
# -------------------------
st.set_page_config(
    page_title="Copiloto Financiero",
    page_icon="📊",
    layout="wide",
)

st.title("📊 Copiloto Financiero")
st.caption("Análisis de desviaciones presupuestarias y generación de informe ejecutivo con IA.")


# -------------------------
# Utilidades OpenAI
# -------------------------
def get_api_key() -> Optional[str]:
    """
    Prioridad:
    1) st.secrets["OPENAI_API_KEY"]  (Streamlit Cloud)
    2) env var OPENAI_API_KEY       (local)
    """
    if "OPENAI_API_KEY" in st.secrets:
        return st.secrets["OPENAI_API_KEY"]
    return os.getenv("OPENAI_API_KEY")


@st.cache_resource
def get_client(api_key: str) -> OpenAI:
    return OpenAI(api_key=api_key)


def call_llm(client: OpenAI, model: str, prompt: str) -> str:
    # Chat Completions (válido con OpenAI Python 1.x)
    resp = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.2,
    )
    return resp.choices[0].message.content.strip()


# -------------------------
# Sidebar Config
# -------------------------
with st.sidebar:
    st.header("⚙️ Configuración")
    model = st.selectbox("Modelo", ["gpt-4o-mini", "gpt-4.1-mini", "gpt-4o"], index=0)

    st.subheader("Criterios de relevancia")
    umbral_impacto = st.number_input("Umbral Impacto (€)", min_value=0.0, value=1000.0, step=100.0, format="%.2f")
    umbral_varpct = st.number_input("Umbral Var% (ej. 0.10 = 10%)", min_value=0.0, value=0.10, step=0.01, format="%.2f")

    st.caption("Se considera relevante si Impacto ≥ umbral o |Var%| ≥ umbral.")


# -------------------------
# API Key check
# -------------------------
api_key = get_api_key()
if not api_key:
    st.error(
        "No hay API key configurada.\n\n"
        "En Streamlit Cloud: Manage app → Settings → Secrets y añade:\n"
        "OPENAI_API_KEY = \"tu_clave\""
    )
    st.stop()

client = get_client(api_key)


# -------------------------
# Estado (session)
# -------------------------
if "analysis_done" not in st.session_state:
    st.session_state.analysis_done = False
if "result" not in st.session_state:
    st.session_state.result = None
if "informe" not in st.session_state:
    st.session_state.informe = ""
if "last_file_name" not in st.session_state:
    st.session_state.last_file_name = None


# -------------------------
# Paso 1: Subida Excel
# -------------------------
st.header("1) Sube tu Excel")
st.write("Sube un Excel (.xlsx / .xlsm) con columnas: **Cuenta, Presupuesto, Real**")

uploaded = st.file_uploader("Sube tu archivo", type=["xlsx", "xlsm"])

if uploaded is None:
    st.info("Sube un Excel para empezar. Si quieres, crea uno con 3 columnas: Cuenta | Presupuesto | Real.")
    st.stop()


# Si sube un archivo nuevo, reinicia el estado del análisis e informe
if st.session_state.last_file_name != uploaded.name:
    st.session_state.analysis_done = False
    st.session_state.result = None
    st.session_state.informe = ""
    st.session_state.last_file_name = uploaded.name


# -------------------------
# Cargar y analizar
# -------------------------
try:
    df_raw = validate_and_load_excel(uploaded)
except Exception as e:
    st.error(f"No se pudo leer/validar el Excel: {e}")
    st.stop()

# Ejecuta análisis (puede ser costoso) con caché simple por contenido
# Nota: streamlit no cachea UploadedFile directo, pero ya reiniciamos por nombre.
result = run_full_analysis(df_raw, umbral_impacto, umbral_varpct)

st.session_state.analysis_done = True
st.session_state.result = result


# -------------------------
# Vista de datos / tablas
# -------------------------
st.header("2) Vista previa de datos")
st.dataframe(result.df_raw, use_container_width=True)

colA, colB = st.columns(2)

with colA:
    st.header("3) Desviaciones calculadas (preview)")
    st.dataframe(result.df_calc.head(50), use_container_width=True)

with colB:
    st.header("4) Filas relevantes")
    st.write(f"Filas relevantes: **{len(result.df_relevante)}**")
    st.dataframe(result.df_relevante, use_container_width=True)

with st.expander("Ver tabla enviada a la IA (texto)"):
    st.code(result.tabla_texto)


# -------------------------
# Bloque de preguntas (guiadas + libre)
# -------------------------
st.header("5) Preguntas y diagnóstico (IA)")

preguntas_guiadas: List[str] = [
    "¿Qué revisar primero?",
    "¿Qué desviaciones son más críticas por impacto?",
    "¿Qué desviaciones tienen mayor porcentaje relativo?",
    "¿Qué hipótesis podrían explicar la caída/subida más relevante?",
    "¿Qué acciones concretas recomiendas para el próximo mes?"
]

c1, c2 = st.columns([1, 1])

with c1:
    st.subheader("Preguntas guiadas")
    preg = st.selectbox("Selecciona una", preguntas_guiadas, index=0)
    if st.button("Responder (guiada)", type="primary"):
        prompt = respuesta_pregunta_prompt(preg, result.tabla_texto)
        try:
            ans = call_llm(client, model, prompt)
            st.success("Respuesta generada.")
            st.write(ans)
        except Exception as e:
            st.error(f"Error llamando a la IA: {e}")

with c2:
    st.subheader("Pregunta libre")
    free_q = st.text_input("Escribe tu pregunta")
    if st.button("Responder (libre)"):
        if not free_q.strip():
            st.warning("Escribe una pregunta antes de enviar.")
        else:
            prompt = respuesta_pregunta_prompt(free_q.strip(), result.tabla_texto)
            try:
                ans = call_llm(client, model, prompt)
                st.success("Respuesta generada.")
                st.write(ans)
            except Exception as e:
                st.error(f"Error llamando a la IA: {e}")


# -------------------------
# Informe ejecutivo con IA + Descarga
# -------------------------
st.header("6) Generar informe ejecutivo con IA")

if st.button("Generar informe", type="primary"):
    prompt = resumen_ejecutivo_prompt(result.tabla_texto)
    try:
        informe = call_llm(client, model, prompt)
        st.session_state.informe = informe
        st.success("Informe generado.")
    except Exception as e:
        st.error(f"Error generando informe: {e}")

if st.session_state.informe:
    st.subheader("📌 Informe")
    st.write(st.session_state.informe)

    st.download_button(
        label="Descargar informe (.txt)",
        data=st.session_state.informe.encode("utf-8"),
        file_name="informe_ejecutivo.txt",
        mime="text/plain"
    )
else:
    st.info("Pulsa “Generar informe” para obtener el resumen ejecutivo.")



