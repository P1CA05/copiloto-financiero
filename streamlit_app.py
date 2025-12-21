from __future__ import annotations

import os
from datetime import datetime
from typing import Optional, Dict

import pandas as pd
import plotly.express as px
import streamlit as st
from openai import OpenAI

from analysis import (
    load_excel,
    normalize_main_df,
    compute_variances,
    filter_relevant,
    top_drivers,
    concentration_8020,
    detect_recurrence_from_history,
    heatmap_by_centro,
    build_data_quality,
)
from prompts import prompt_informe_ejecutivo
from reporting import build_pdf_report, build_txt_report


# --------------------------
# UI / Theme
# --------------------------
st.set_page_config(
    page_title="Copiloto Financiero",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

CUSTOM_CSS = """
<style>
.block-container { padding-top: 1.2rem; }
h1, h2, h3 { letter-spacing: -0.02em; }
.small-muted { color: #9CA3AF; font-size: 0.9rem; }
.kpi-card { background: #0b1220; border: 1px solid #1f2937; padding: 12px; border-radius: 14px; }
.section { background: #0b1220; border: 1px solid #1f2937; padding: 16px; border-radius: 14px; }
hr { border: none; border-top: 1px solid #1f2937; margin: 18px 0; }
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)


# --------------------------
# Helpers
# --------------------------
def get_client() -> OpenAI:
    # Streamlit Cloud: st.secrets["OPENAI_API_KEY"]
    # Local: env var OPENAI_API_KEY
    api_key = None
    if "OPENAI_API_KEY" in st.secrets:
        api_key = st.secrets["OPENAI_API_KEY"]
    else:
        api_key = os.getenv("OPENAI_API_KEY")

    if not api_key:
        raise RuntimeError("Falta la API key. Configura OPENAI_API_KEY en Secrets (Streamlit) o variable de entorno.")
    return OpenAI(api_key=api_key)


def fmt_eur(x: float) -> str:
    try:
        return f"{x:,.0f} €".replace(",", "X").replace(".", ",").replace("X", ".")
    except Exception:
        return str(x)


def fmt_pct(x: float) -> str:
    if pd.isna(x):
        return "n/a"
    return f"{x*100:.2f}%".replace(".", ",")


@st.cache_data(show_spinner=False)
def parse_main_excel(file_bytes: bytes, sheet: Optional[str] = None):
    df = load_excel(file_bytes, sheet_name=sheet)
    df_norm, warnings = normalize_main_df(df)
    df_var = compute_variances(df_norm)
    return df_norm, df_var, warnings


@st.cache_data(show_spinner=False)
def parse_history_excel(file_bytes: bytes, sheet: Optional[str] = None):
    df = load_excel(file_bytes, sheet_name=sheet)
    return df


def build_top_text(df_top: pd.DataFrame) -> str:
    if df_top.empty:
        return "No hay desviaciones relevantes con los umbrales actuales."
    lines = []
    for _, r in df_top.iterrows():
        lines.append(
            f"- {r['Cuenta']}: Var€={fmt_eur(r['Var€'])}, Var%={fmt_pct(r['Var%'])}, Impacto={fmt_eur(r['Impacto'])}"
        )
    return "\n".join(lines)


def build_alerts_text(alerts: Dict[str, object], recurrence_df: Optional[pd.DataFrame]) -> str:
    lines = []
    # 80/20
    lines.append(
        f"- Concentración 80/20: las {alerts['n_top']} principales desviaciones explican ~{alerts['pct_impacto_top']*100:.1f}% del impacto (sobre {alerts['n_total']} desviaciones relevantes)."
    )
    if recurrence_df is not None and not recurrence_df.empty:
        lines.append("- Recurrencia (histórico): hay cuentas fuera de tolerancia de forma repetida (ver tabla).")
    return "\n".join(lines)


def data_quality_text(warnings, notes) -> str:
    parts = []
    if warnings:
        parts.append("Advertencias:")
        parts.extend([f"- {w}" for w in warnings])
    if notes:
        parts.append("Notas:")
        parts.extend([f"- {n}" for n in notes])
    return "\n".join(parts) if parts else "Sin incidencias relevantes."


# --------------------------
# Sidebar config
# --------------------------
st.sidebar.markdown("## ⚙️ Configuración")
model = st.sidebar.selectbox("Modelo", ["gpt-4o-mini", "gpt-4.1-mini"], index=0)

st.sidebar.markdown("## 🎯 Criterios de relevancia")
umbral_impacto = st.sidebar.number_input("Umbral Impacto (€)", min_value=0.0, value=1000.0, step=100.0)
umbral_varpct = st.sidebar.number_input("Umbral Var% (ej. 0.10 = 10%)", min_value=0.0, value=0.10, step=0.01, format="%.2f")

st.sidebar.markdown("## 🧠 IA")
empresa = st.sidebar.text_input("Nombre empresa (opcional)", value="")
periodo = st.sidebar.text_input("Periodo (opcional)", value="Mes actual")
max_top = st.sidebar.slider("Top desviaciones a mostrar", 3, 12, 8)

st.sidebar.markdown("---")
st.sidebar.markdown('<div class="small-muted">Consejo: añade también histórico (12 meses) y mayor contable para un diagnóstico más sólido.</div>', unsafe_allow_html=True)


# --------------------------
# Main header
# --------------------------
st.markdown("# 📊 Copiloto Financiero")
st.markdown('<div class="small-muted">Análisis profesional de desviaciones presupuestarias y generación de informe ejecutivo con IA (sin inventar causas).</div>', unsafe_allow_html=True)
st.markdown("---")


# --------------------------
# Step 1: Upload files
# --------------------------
st.markdown("## 1) Subida de documentos")

colA, colB = st.columns([2, 1], gap="large")
with colA:
    main_file = st.file_uploader(
        "Excel principal (obligatorio): columnas mínimas Cuenta | Presupuesto | Real (xlsx/xlsm)",
        type=["xlsx", "xlsm"],
        key="main_file",
    )

with colB:
    history_file = st.file_uploader(
        "Histórico (opcional): Periodo | Cuenta | Presupuesto | Real (xlsx/xlsm)",
        type=["xlsx", "xlsm"],
        key="history_file",
    )

st.markdown("---")


# --------------------------
# Guard state for “no infinite reruns”
# --------------------------
if "computed" not in st.session_state:
    st.session_state.computed = False
if "generated_report" not in st.session_state:
    st.session_state.generated_report = False
if "informe" not in st.session_state:
    st.session_state.informe = ""


# --------------------------
# Compute button
# --------------------------
st.markdown("## 2) Vista previa y cálculo")
compute_clicked = st.button("Calcular desviaciones", type="primary", use_container_width=True)

if compute_clicked:
    st.session_state.computed = False
    st.session_state.generated_report = False
    st.session_state.informe = ""

if main_file is None:
    st.info("Sube el Excel principal para comenzar.")
    st.stop()

# Parse main
try:
    df_main, df_var, warnings = parse_main_excel(main_file.getvalue())
except Exception as e:
    st.error(f"Error leyendo el Excel principal: {e}")
    st.stop()

if compute_clicked or st.session_state.computed:
    st.session_state.computed = True

    # Compute relevant
    df_relev = filter_relevant(df_var, umbral_impacto=umbral_impacto, umbral_var_pct=umbral_varpct)
    df_top = top_drivers(df_relev, top_n=max_top)
    conc = concentration_8020(df_relev)

    dq = build_data_quality(df_main, df_var)

    # Optional history recurrence
    recurrence_df = None
    recurrence_err = None
    if history_file is not None:
        try:
            df_hist = parse_history_excel(history_file.getvalue())
            recurrence_df = detect_recurrence_from_history(df_hist, umbral_impacto, umbral_varpct, min_repeats=2)
        except Exception as e:
            recurrence_err = str(e)

    # KPI row
    k1, k2, k3, k4 = st.columns(4, gap="medium")
    with k1:
        st.markdown('<div class="kpi-card">', unsafe_allow_html=True)
        st.markdown("**Filas totales**")
        st.markdown(f"{len(df_main)}")
        st.markdown("</div>", unsafe_allow_html=True)
    with k2:
        st.markdown('<div class="kpi-card">', unsafe_allow_html=True)
        st.markdown("**Relevantes**")
        st.markdown(f"{len(df_relev)}")
        st.markdown("</div>", unsafe_allow_html=True)
    with k3:
        st.markdown('<div class="kpi-card">', unsafe_allow_html=True)
        st.markdown("**Impacto total relevante**")
        st.markdown(f"{fmt_eur(df_relev['Impacto'].sum()) if not df_relev.empty else '0 €'}")
        st.markdown("</div>", unsafe_allow_html=True)
    with k4:
        st.markdown('<div class="kpi-card">', unsafe_allow_html=True)
        st.markdown("**Concentración (Top → ~80%)**")
        st.markdown(f"{conc['n_top']} / {conc['n_total']}")
        st.markdown("</div>", unsafe_allow_html=True)

    st.markdown("### 2.1 Vista previa (datos originales)")
    st.dataframe(df_main.head(50), use_container_width=True)

    st.markdown("### 2.2 Desviaciones calculadas (preview)")
    show_cols = [c for c in ["Cuenta", "Centro", "Presupuesto", "Real", "Var€", "Var%", "Impacto"] if c in df_var.columns]
    st.dataframe(df_var[show_cols].head(50), use_container_width=True)

    st.markdown("### 2.3 Filas relevantes")
    st.caption("Criterio: relevante si Impacto ≥ umbral o |Var%| ≥ umbral.")
    st.dataframe(df_relev[show_cols].head(200), use_container_width=True)

    st.markdown("### 2.4 Top drivers y concentración")
    left, right = st.columns([1, 1], gap="large")
    with left:
        st.markdown("**Top desviaciones (por impacto)**")
        st.dataframe(df_top[show_cols], use_container_width=True)
    with right:
        st.markdown("**Gráfico impacto (Top)**")
        if not df_top.empty:
            fig = px.bar(df_top, x="Cuenta", y="Impacto")
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("Sin datos relevantes con los umbrales actuales.")

    st.markdown("### 2.5 Vistas avanzadas")
    c1, c2 = st.columns(2, gap="large")

    with c1:
        st.markdown("**Heatmap por Centro (si aplica)**")
        hm = heatmap_by_centro(df_var)
        if hm is None:
            st.info("No se detectó columna Centro/Departamento en el Excel principal.")
        else:
            st.dataframe(hm, use_container_width=True)
            fig2 = px.bar(hm.reset_index(), x="Centro", y="Var€")
            st.plotly_chart(fig2, use_container_width=True)

    with c2:
        st.markdown("**Recurrencia (si subes histórico)**")
        if history_file is None:
            st.info("Sube un histórico para detectar desviaciones repetidas.")
        elif recurrence_err:
            st.warning(f"No se pudo procesar el histórico: {recurrence_err}")
        else:
            if recurrence_df is None or recurrence_df.empty:
                st.success("No se detectaron cuentas recurrentes fuera de tolerancia (con los umbrales actuales).")
            else:
                st.dataframe(recurrence_df, use_container_width=True)

    st.markdown("### 2.6 Calidad de datos")
    st.text(data_quality_text(dq.warnings, dq.notes))

    st.markdown("---")

    # --------------------------
    # Step 3: Generate AI report
    # --------------------------
    st.markdown("## 3) Generar informe ejecutivo con IA")

    # Preparar textos contexto
    top_text = build_top_text(df_top)
    alertas_texto = build_alerts_text(conc, recurrence_df)

    kpis_texto = "\n".join([
        f"- Filas totales: {len(df_main)}",
        f"- Filas relevantes: {len(df_relev)} (umbral impacto={umbral_impacto}, umbral var%={umbral_varpct})",
        f"- Impacto total relevante: {fmt_eur(df_relev['Impacto'].sum()) if not df_relev.empty else '0 €'}",
        f"- Concentración: {conc['n_top']} principales -> ~{conc['pct_impacto_top']*100:.1f}% del impacto",
    ])

    contexto = {
        "empresa": empresa.strip() or "la empresa",
        "periodo": periodo.strip() or "el periodo analizado",
        "top_desviaciones_texto": top_text,
        "alertas_texto": alertas_texto,
        "kpis_texto": kpis_texto,
        "data_quality_texto": data_quality_text(dq.warnings, dq.notes),
    }

    with st.expander("Ver tabla (top) y contexto que se envía a la IA"):
        st.write("**Top desviaciones (texto):**")
        st.code(top_text)
        st.write("**Alertas (texto):**")
        st.code(alertas_texto)
        st.write("**KPIs:**")
        st.code(kpis_texto)
        st.write("**Calidad de datos:**")
        st.code(contexto["data_quality_texto"])

    gen = st.button("Generar informe", use_container_width=True)

    if gen:
        st.session_state.generated_report = False
        st.session_state.informe = ""

        try:
            client = get_client()
            prompt = prompt_informe_ejecutivo(contexto)

            with st.spinner("Generando informe con IA..."):
                resp = client.chat.completions.create(
                    model=model,
                    messages=[
                        {"role": "user", "content": prompt}
                    ],
                    temperature=0.2,
                )

            informe = resp.choices[0].message.content.strip()
            st.session_state.informe = informe
            st.session_state.generated_report = True

        except Exception as e:
            st.error(f"Error al generar el informe con IA: {e}")

    if st.session_state.informe:
        st.success("Informe generado.")
        st.markdown("### 3.1 Informe")
        st.markdown(st.session_state.informe)

        # Descargas
        colD1, colD2 = st.columns(2, gap="medium")
        with colD1:
            st.download_button(
                "Descargar informe (.txt)",
                data=build_txt_report(st.session_state.informe),
                file_name=f"informe_desviaciones_{datetime.now().strftime('%Y%m%d_%H%M')}.txt",
                mime="text/plain",
                use_container_width=True,
            )

        with colD2:
            pdf_bytes = build_pdf_report(
                titulo="Resumen Ejecutivo de Desviaciones Presupuestarias",
                informe_md=st.session_state.informe,
                top_df=df_top,
                relevantes_df=df_relev,
                alertas_texto=alertas_texto,
            )
            st.download_button(
                "Descargar informe (.pdf)",
                data=pdf_bytes,
                file_name=f"informe_desviaciones_{datetime.now().strftime('%Y%m%d_%H%M')}.pdf",
                mime="application/pdf",
                use_container_width=True,
            )

    st.markdown("---")

    # --------------------------
    # Step 4: “Copiloto” de preguntas (modo QA)
    # --------------------------
    st.markdown("## 4) Preguntas rápidas (copiloto)")
    st.markdown('<div class="small-muted">Puedes preguntar cosas concretas usando el mismo contexto (sin inventar causas).</div>', unsafe_allow_html=True)

    preset = [
        "¿Qué revisar primero?",
        "¿Qué cuentas explican la mayor parte del impacto?",
        "¿Qué datos faltan para explicar las desviaciones principales?",
        "¿Qué acciones tomarías en las 2 próximas semanas?",
        "¿Qué partidas parecen recurrentes (si hay histórico)?",
    ]
    q_col1, q_col2 = st.columns([1, 2], gap="medium")

    with q_col1:
        sel = st.selectbox("Preguntas predefinidas", preset, index=0)
    with q_col2:
        free = st.text_input("O escribe tu pregunta", value="")

    ask = st.button("Responder", use_container_width=True)

    if ask:
        q = free.strip() if free.strip() else sel
        try:
            client = get_client()
            prompt = f"""
Actúa como controller financiero senior.

Reglas:
- No inventes causas. Si no se puede concluir, dilo y pide el dato.
- Respuesta breve y accionable (máx 10 líneas).

Contexto:
{contexto['kpis_texto']}

Top desviaciones:
{contexto['top_desviaciones_texto']}

Alertas:
{contexto['alertas_texto']}

Pregunta:
{q}
""".strip()

            with st.spinner("Pensando..."):
                resp = client.chat.completions.create(
                    model=model,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.2,
                )
            st.markdown("### Respuesta")
            st.write(resp.choices[0].message.content.strip())
        except Exception as e:
            st.error(f"Error respondiendo: {e}")




