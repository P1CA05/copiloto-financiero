# streamlit_app.py
from __future__ import annotations

import io
import os
from datetime import datetime

import pandas as pd
import streamlit as st
from openai import OpenAI

from analysis import (
    auto_map_columns,
    compute_variances,
    filter_relevant,
    kpi_summary,
    normalize_columns,
    to_table_text,
    validate_and_clean,
)
from prompts import resumen_ejecutivo_prompt, qa_prompt


# -----------------------------
# Config UI
# -----------------------------
st.set_page_config(
    page_title="Copiloto Financiero",
    page_icon="📊",
    layout="wide",
)

st.title("📊 Copiloto Financiero")
st.caption("Análisis de desviaciones presupuestarias y generación de informe ejecutivo con IA.")


# -----------------------------
# Helpers
# -----------------------------
def get_openai_client() -> OpenAI:
    """
    En Streamlit Cloud: define OPENAI_API_KEY en App settings -> Secrets como:
    OPENAI_API_KEY = "sk-..."
    """
    key = None

    # 1) Streamlit secrets
    if "OPENAI_API_KEY" in st.secrets:
        key = st.secrets["OPENAI_API_KEY"]

    # 2) Env var fallback
    if not key:
        key = os.getenv("OPENAI_API_KEY")

    if not key:
        raise RuntimeError(
            "No se encontró OPENAI_API_KEY. Ve a Streamlit Cloud -> App settings -> Secrets y añádela."
        )

    return OpenAI(api_key=key)


@st.cache_data(show_spinner=False)
def read_excel(file_bytes: bytes, filename: str) -> pd.DataFrame:
    return pd.read_excel(io.BytesIO(file_bytes))


@st.cache_data(show_spinner=False)
def compute_all(df_raw: pd.DataFrame, mapping: dict, impacto: float, var_pct: float):
    df_clean = validate_and_clean(df_raw, mapping)
    df_var = compute_variances(df_clean)
    df_rel = filter_relevant(df_var, impacto, var_pct)
    kpis = kpi_summary(df_var)
    tabla_texto = to_table_text(df_rel, max_rows=30)
    return df_clean, df_var, df_rel, kpis, tabla_texto


def fmt_eur(x: float) -> str:
    try:
        return f"{x:,.0f} €".replace(",", "X").replace(".", ",").replace("X", ".")
    except Exception:
        return str(x)


def fmt_pct(x: float) -> str:
    try:
        return f"{x*100:.2f}%"
    except Exception:
        return str(x)


def make_excel_download(df_var: pd.DataFrame, df_rel: pd.DataFrame) -> bytes:
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df_var.to_excel(writer, index=False, sheet_name="Desviaciones")
        df_rel.to_excel(writer, index=False, sheet_name="Relevantes")
    return output.getvalue()


# -----------------------------
# Sidebar config
# -----------------------------
with st.sidebar:
    st.header("⚙️ Configuración")

    model = st.selectbox(
        "Modelo",
        options=["gpt-4o-mini", "gpt-4.1-mini", "gpt-4o"],
        index=0,
        help="Elige el modelo. gpt-4o-mini suele ser el mejor equilibrio coste/velocidad.",
    )

    st.subheader("Criterios de relevancia")
    impacto_umbral = st.number_input("Umbral Impacto (€)", min_value=0.0, value=1000.0, step=100.0)
    var_pct_umbral = st.number_input("Umbral Var% (ej. 0.10 = 10%)", min_value=0.0, value=0.10, step=0.01)

    st.caption("Se considera relevante si Impacto ≥ umbral o |Var%| ≥ umbral.")


# -----------------------------
# Step 1: Upload
# -----------------------------
st.header("1) Sube tu Excel")
st.write("Sube un Excel (.xlsx / .xlsm) con columnas tipo: **Cuenta, Presupuesto, Real** (o equivalentes).")

uploaded = st.file_uploader("Archivo Excel", type=["xlsx", "xlsm"], accept_multiple_files=False)

if not uploaded:
    st.info("Sube un Excel para empezar. Si quieres, crea uno con 3 columnas: Cuenta | Presupuesto | Real.")
    st.stop()

file_bytes = uploaded.getvalue()
df_raw = read_excel(file_bytes, uploaded.name)

# -----------------------------
# Step 2: Column mapping
# -----------------------------
st.header("2) Vista previa y mapeo de columnas")

auto_mapping = auto_map_columns(df_raw)
cols_norm = normalize_columns(list(df_raw.columns))

st.subheader("Vista previa de datos (raw)")
st.dataframe(df_raw.head(20), use_container_width=True)

st.subheader("Mapeo de columnas")
st.write("He intentado mapear automáticamente. Si algo no cuadra, ajusta manualmente:")

col1, col2, col3 = st.columns(3)

with col1:
    cuenta_col = st.selectbox(
        "Columna -> Cuenta",
        options=list(df_raw.columns),
        index=list(df_raw.columns).index(auto_mapping.get("Cuenta")) if auto_mapping.get("Cuenta") in list(df_raw.columns) else 0,
    )
with col2:
    presupuesto_col = st.selectbox(
        "Columna -> Presupuesto",
        options=list(df_raw.columns),
        index=list(df_raw.columns).index(auto_mapping.get("Presupuesto")) if auto_mapping.get("Presupuesto") in list(df_raw.columns) else 0,
    )
with col3:
    real_col = st.selectbox(
        "Columna -> Real",
        options=list(df_raw.columns),
        index=list(df_raw.columns).index(auto_mapping.get("Real")) if auto_mapping.get("Real") in list(df_raw.columns) else 0,
    )

mapping = {"Cuenta": cuenta_col, "Presupuesto": presupuesto_col, "Real": real_col}

# -----------------------------
# Step 3: Compute
# -----------------------------
st.header("3) Desviaciones calculadas")

try:
    df_clean, df_var, df_rel, kpis, tabla_texto = compute_all(df_raw, mapping, impacto_umbral, var_pct_umbral)
except Exception as e:
    st.error(f"Error procesando el Excel: {e}")
    st.stop()

k1, k2, k3, k4 = st.columns(4)
k1.metric("Total Presupuesto", fmt_eur(kpis["Total Presupuesto"]))
k2.metric("Total Real", fmt_eur(kpis["Total Real"]))
k3.metric("Total Var€", fmt_eur(kpis["Total Var€"]))
k4.metric("Total Var%", fmt_pct(kpis["Total Var%"]))

st.subheader("Tabla con desviaciones (preview)")
st.dataframe(df_var.head(50), use_container_width=True)

st.subheader("Gráfico: Top impactos (Var€ absoluta)")
top = df_var.copy()
top["Impacto"] = top["Var€"].abs()
top = top.sort_values("Impacto", ascending=False).head(10)
st.bar_chart(top.set_index("Cuenta")["Impacto"])

# -----------------------------
# Step 4: Relevant
# -----------------------------
st.header("4) Filas relevantes")

st.write(f"Filas relevantes: **{len(df_rel)}**")
st.dataframe(df_rel, use_container_width=True)

with st.expander("Ver tabla enviada a la IA"):
    st.code(tabla_texto)

excel_bytes = make_excel_download(df_var, df_rel)
st.download_button(
    "Descargar Excel con cálculos",
    data=excel_bytes,
    file_name=f"desviaciones_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx",
    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
)

# -----------------------------
# Step 5: IA - Report + Q&A
# -----------------------------
st.header("5) Generar informe ejecutivo con IA")

# Persistencia en session_state para que no “se borre” por reruns
if "report_text" not in st.session_state:
    st.session_state.report_text = ""
if "qa_answer" not in st.session_state:
    st.session_state.qa_answer = ""

colA, colB = st.columns([1, 1])

with colA:
    st.subheader("Informe ejecutivo")
    if st.button("Generar informe", type="primary", use_container_width=True):
        try:
            client = get_openai_client()
            prompt = resumen_ejecutivo_prompt(tabla_texto)

            with st.spinner("Generando informe…"):
                resp = client.chat.completions.create(
                    model=model,
                    messages=[
                        {"role": "user", "content": prompt}
                    ],
                    temperature=0.2,
                )
            st.session_state.report_text = resp.choices[0].message.content.strip()
            st.success("Informe generado.")
        except Exception as e:
            st.error(f"No se pudo generar el informe: {e}")

    if st.session_state.report_text:
        st.markdown("### 📌 Informe")
        st.write(st.session_state.report_text)

        st.download_button(
            "Descargar informe (.txt)",
            data=st.session_state.report_text.encode("utf-8"),
            file_name=f"informe_{datetime.now().strftime('%Y%m%d_%H%M')}.txt",
            mime="text/plain",
        )

with colB:
    st.subheader("Preguntas guiadas (Q&A)")

    preguntas = [
        "¿Qué revisar primero?",
        "¿Qué desviación es más crítica y por qué?",
        "¿Qué desviaciones pueden estar afectando a la rentabilidad a corto plazo?",
        "¿Qué dato adicional necesito para explicar mejor la caída/subida?",
        "Propón 3 acciones de control para el mes que viene (sin inventar causas).",
    ]

    selected = st.selectbox("Selecciona una pregunta", preguntas)
    custom = st.text_input("O escribe una pregunta libre (opcional)", value="", placeholder="Ej.: ¿Es preocupante que Marketing haya subido tanto?")

    pregunta_final = custom.strip() if custom.strip() else selected

    if st.button("Responder", use_container_width=True):
        try:
            client = get_openai_client()
            prompt = qa_prompt(tabla_texto, pregunta_final)
            with st.spinner("Pensando…"):
                resp = client.chat.completions.create(
                    model=model,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.2,
                )
            st.session_state.qa_answer = resp.choices[0].message.content.strip()
        except Exception as e:
            st.error(f"No se pudo responder: {e}")

    if st.session_state.qa_answer:
        st.markdown("### Respuesta")
        st.write(st.session_state.qa_answer)



