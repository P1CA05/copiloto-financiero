import os
import pandas as pd
import streamlit as st

# OpenAI (SDK nuevo)
from openai import OpenAI

# ---------------------------
# Config general Streamlit
# ---------------------------
st.set_page_config(
    page_title="Copiloto Financiero",
    page_icon="📊",
    layout="wide",
)

st.title("📊 Copiloto Financiero")
st.caption("Análisis de desviaciones presupuestarias y generación de informe ejecutivo con IA.")

# ---------------------------
# Helpers
# ---------------------------

def get_openai_client() -> OpenAI:
    """
    Obtiene la API key desde Streamlit Secrets o variable de entorno.
    Streamlit Cloud usa st.secrets.
    Local: export OPENAI_API_KEY=...
    """
    api_key = None

    # 1) Streamlit Cloud Secrets
    if "OPENAI_API_KEY" in st.secrets:
        api_key = st.secrets["OPENAI_API_KEY"]

    # 2) Variable de entorno (local)
    if not api_key:
        api_key = os.getenv("OPENAI_API_KEY")

    if not api_key:
        st.error("No se ha encontrado OPENAI_API_KEY. Configúrala en Secrets (Streamlit Cloud) o como variable de entorno.")
        st.stop()

    return OpenAI(api_key=api_key)


def resumen_ejecutivo_prompt(tabla_texto: str) -> str:
    return f"""
Actúa como un controller financiero senior especializado en pymes.

Objetivo:
Explicar a dirección las desviaciones presupuestarias más relevantes del mes usando la tabla.

Contexto:
Se te proporciona una tabla con desviaciones ya calculadas y seleccionadas como relevantes.

Límites:
- No inventes cifras ni causas.
- Si una causa es una hipótesis, indícalo.
- Si faltan datos, dilo explícitamente.

Formato:
Devuelve un resumen ejecutivo en máximo 5 bullets claros, lenguaje no técnico.
Incluye: (1) qué ha pasado, (2) impacto, (3) hipótesis probable, (4) qué comprobar primero.

Datos (tabla):
{tabla_texto}
""".strip()


def compute_variances(df: pd.DataFrame) -> pd.DataFrame:
    """
    Espera columnas: Cuenta, Presupuesto, Real
    Devuelve df con Var€, Var%, Impacto
    """
    df = df.copy()

    # Normaliza nombres comunes
    cols = {c.lower().strip(): c for c in df.columns}
    required = ["cuenta", "presupuesto", "real"]
    missing = [r for r in required if r not in cols]
    if missing:
        raise ValueError(f"Faltan columnas obligatorias: {missing}. Necesitas: Cuenta, Presupuesto, Real")

    # Renombrado canónico
    df = df.rename(columns={
        cols["cuenta"]: "Cuenta",
        cols["presupuesto"]: "Presupuesto",
        cols["real"]: "Real"
    })

    # Limpieza numérica (por si vienen como texto con comas, € etc.)
    for c in ["Presupuesto", "Real"]:
        df[c] = (
            df[c]
            .astype(str)
            .str.replace("€", "", regex=False)
            .str.replace(".", "", regex=False)     # miles tipo 12.000
            .str.replace(",", ".", regex=False)    # decimales europeos
        )
        df[c] = pd.to_numeric(df[c], errors="coerce")

    df["Var€"] = df["Real"] - df["Presupuesto"]
    df["Var%"] = df["Var€"] / df["Presupuesto"]
    df["Impacto"] = df["Var€"].abs()

    return df


def filter_relevant(df: pd.DataFrame, umbral_impacto: float, umbral_var_pct: float) -> pd.DataFrame:
    df = df.copy()
    df["Var%"] = df["Var%"].fillna(0)
    return df[(df["Impacto"] >= umbral_impacto) | (df["Var%"].abs() >= umbral_var_pct)]


def call_ai(client: OpenAI, prompt: str, model: str) -> str:
    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "user", "content": prompt}
        ],
        temperature=0.2
    )
    return resp.choices[0].message.content


# ---------------------------
# UI - Inputs
# ---------------------------

with st.sidebar:
    st.header("⚙️ Configuración")

    model = st.selectbox(
        "Modelo",
        options=[
            "gpt-4o-mini",
            "gpt-4o"
        ],
        index=0
    )

    st.subheader("Criterios de relevancia")
    umbral_impacto = st.number_input("Umbral Impacto (€)", min_value=0.0, value=1000.0, step=100.0)
    umbral_var_pct = st.number_input("Umbral Var% (ej. 0.10 = 10%)", min_value=0.0, value=0.10, step=0.01)

    st.caption("Se considera relevante si Impacto ≥ umbral o |Var%| ≥ umbral.")

st.markdown("### 1) Sube tu Excel")
uploaded = st.file_uploader("Sube un Excel (.xlsx / .xlsm) con columnas: Cuenta, Presupuesto, Real", type=["xlsx", "xlsm"])

if uploaded is None:
    st.info("Sube un Excel para empezar. Si quieres, puedes crear uno con 3 columnas: Cuenta | Presupuesto | Real.")
    st.stop()

# ---------------------------
# Carga Excel
# ---------------------------
try:
    # Si no sabes el nombre de hoja, lo más robusto es dejarlo por defecto (primera hoja).
    df_raw = pd.read_excel(uploaded)
except Exception as e:
    st.error(f"No se pudo leer el Excel: {e}")
    st.stop()

st.markdown("### 2) Vista previa de datos")
st.dataframe(df_raw.head(20), use_container_width=True)

# ---------------------------
# Cálculo + relevancia
# ---------------------------
try:
    df_calc = compute_variances(df_raw)
    df_rel = filter_relevant(df_calc, umbral_impacto=umbral_impacto, umbral_var_pct=umbral_var_pct)
except Exception as e:
    st.error(str(e))
    st.stop()

colA, colB = st.columns(2)
with colA:
    st.markdown("### 3) Desviaciones calculadas (preview)")
    st.dataframe(df_calc.head(50), use_container_width=True)

with colB:
    st.markdown("### 4) Filas relevantes")
    st.write(f"Filas relevantes: **{len(df_rel)}**")
    st.dataframe(df_rel, use_container_width=True)

if len(df_rel) == 0:
    st.warning("No hay filas relevantes con estos umbrales. Baja el umbral de impacto o el umbral de Var%.")
    st.stop()

# ---------------------------
# Generación de informe IA
# ---------------------------
st.markdown("### 5) Generar informe ejecutivo con IA")

# Convertimos a texto “limpio” para el prompt
tabla_texto = df_rel[["Cuenta", "Presupuesto", "Real", "Var€", "Var%", "Impacto"]].to_string(index=False)

with st.expander("Ver tabla enviada a la IA"):
    st.code(tabla_texto)

generar = st.button("🧠 Generar informe", type="primary")

if generar:
    with st.spinner("Generando informe (puede tardar unos segundos)..."):
        client = get_openai_client()
        prompt = resumen_ejecutivo_prompt(tabla_texto)

        try:
            informe = call_ai(client, prompt=prompt, model=model)
        except Exception as e:
            st.error(f"Error llamando a OpenAI: {e}")
            st.stop()

    st.success("Informe generado.")
    st.markdown("### 📌 Informe")
    st.write(informe)

    st.download_button(
        "⬇️ Descargar informe (.txt)",
        data=informe,
        file_name="informe_ejecutivo.txt",
        mime="text/plain"
    )
