# streamlit_app.py
from __future__ import annotations

import io
from datetime import datetime
from typing import Optional

import pandas as pd
import streamlit as st

from analysis import (
    ColumnMapping,
    auto_map_columns,
    clean_dataframe,
    compute_variances,
    filter_relevant,
    kpis,
    table_text,
    to_excel_bytes,
)
from reporting import generate_report, answer_question


# -------------------------
# Page config + styling
# -------------------------
st.set_page_config(page_title="Copiloto Financiero", page_icon="📊", layout="wide")

CSS = """
<style>
.block-container { padding-top: 1.2rem; padding-bottom: 2rem; }
.section {
    border: 1px solid rgba(255,255,255,0.08);
    border-radius: 16px;
    padding: 18px;
    background: rgba(255,255,255,0.02);
}
.kpi-card {
    border: 1px solid rgba(255,255,255,0.08);
    border-radius: 14px;
    padding: 14px 16px;
    background: rgba(255,255,255,0.03);
}
.kpi-label { opacity: 0.75; font-size: 0.9rem; margin-bottom: 6px; }
.kpi-value { font-size: 1.35rem; font-weight: 800; }
.kpi-sub { opacity: 0.7; font-size: 0.85rem; margin-top: 4px; }
div.stButton > button { border-radius: 12px !important; padding: 0.65rem 0.9rem !important; }
[data-testid="stDataFrame"] { border-radius: 14px; overflow: hidden; }
.streamlit-expanderHeader { font-weight: 650; }
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)


def fmt_eur(x: float) -> str:
    try:
        return f"{x:,.0f} €".replace(",", "X").replace(".", ",").replace("X", ".")
    except Exception:
        return str(x)


def fmt_pct(x: float) -> str:
    try:
        return f"{x * 100:.2f}%"
    except Exception:
        return str(x)


def kpi_card(label: str, value: str, sub: str = "") -> None:
    st.markdown(
        f"""
        <div class="kpi-card">
            <div class="kpi-label">{label}</div>
            <div class="kpi-value">{value}</div>
            <div class="kpi-sub">{sub}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


# -------------------------
# Session state
# -------------------------
defaults = {
    "df_raw": None,
    "sheet_name": None,
    "df_selected": None,
    "df_clean": None,
    "df_var": None,
    "df_rel": None,
    "tabla_relevantes": "",
    "report_text": "",
    "qa_answer": "",
}
for k, v in defaults.items():
    if k not in st.session_state:
        st.session_state[k] = v


# -------------------------
# Header
# -------------------------
st.title("Copiloto Financiero")
st.caption("Análisis de desviaciones presupuestarias + informe ejecutivo con IA. Enfoque profesional y accionable.")


# -------------------------
# Sidebar
# -------------------------
with st.sidebar:
    st.header("Configuración")

    model = st.selectbox(
        "Modelo IA",
        ["gpt-4o-mini", "gpt-4.1-mini", "gpt-4o"],
        index=0,
        help="Recomendación: gpt-4o-mini para coste/velocidad; gpt-4o para máxima calidad.",
    )

    st.subheader("Relevancia")
    impacto_umbral = st.number_input("Umbral Impacto (€)", min_value=0.0, value=1000.0, step=100.0)
    var_pct_umbral = st.number_input("Umbral |Var%| (0.10 = 10%)", min_value=0.0, value=0.10, step=0.01)

    st.divider()
    st.subheader("Contexto (opcional)")
    contexto = st.text_area(
        "Contexto para la IA (ej.: mes, área, campañas, situación)",
        value="",
        placeholder="Ej.: Cierre mensual. Marketing incluye campaña de captación Q4. Ventas con estacionalidad.",
        height=110,
    )

    st.divider()
    st.caption("Consejo: usa el botón **Procesar** para fijar resultados y evitar recálculos por reruns.")


# -------------------------
# Tabs
# -------------------------
tab1, tab2, tab3, tab4 = st.tabs([
    "1) Cargar",
    "2) Análisis",
    "3) Informe IA",
    "4) Exportar",
])

# =========================
# TAB 1: Upload + mapping
# =========================
with tab1:
    st.markdown('<div class="section">', unsafe_allow_html=True)
    st.subheader("Subida de Excel")

    uploaded = st.file_uploader("Sube un Excel (.xlsx / .xlsm)", type=["xlsx", "xlsm"])

    if uploaded is not None:
        try:
            xls = pd.ExcelFile(io.BytesIO(uploaded.getvalue()))
            sheets = xls.sheet_names

            st.session_state.df_raw = xls
            st.session_state.sheet_name = sheets[0] if sheets else None

            st.success(f"Archivo cargado: {uploaded.name}")
            sheet = st.selectbox("Selecciona hoja", sheets, index=0 if sheets else 0)

            df_raw = pd.read_excel(xls, sheet_name=sheet)
            df_raw.columns = [str(c).strip() for c in df_raw.columns]
            st.session_state.df_selected = df_raw
            st.session_state.sheet_name = sheet

            st.write("Vista previa:")
            st.dataframe(df_raw.head(25), use_container_width=True)

        except Exception as e:
            st.error(f"No se pudo leer el Excel: {e}")
            st.session_state.df_selected = None

    if st.session_state.df_selected is None:
        st.info("Sube un Excel para continuar.")
        st.markdown("</div>", unsafe_allow_html=True)
    else:
        df_raw = st.session_state.df_selected
        auto = auto_map_columns(df_raw)

        st.subheader("Mapeo de columnas (auto + manual)")

        c1, c2, c3 = st.columns(3)
        with c1:
            cuenta_col = st.selectbox(
                "Cuenta",
                options=list(df_raw.columns),
                index=list(df_raw.columns).index(auto.get("Cuenta")) if auto.get("Cuenta") in list(df_raw.columns) else 0,
            )
        with c2:
            presupuesto_col = st.selectbox(
                "Presupuesto",
                options=list(df_raw.columns),
                index=list(df_raw.columns).index(auto.get("Presupuesto")) if auto.get("Presupuesto") in list(df_raw.columns) else 0,
            )
        with c3:
            real_col = st.selectbox(
                "Real",
                options=list(df_raw.columns),
                index=list(df_raw.columns).index(auto.get("Real")) if auto.get("Real") in list(df_raw.columns) else 0,
            )

        mapping = ColumnMapping(cuenta=cuenta_col, presupuesto=presupuesto_col, real=real_col)

        with st.form("process_form", border=False):
            st.write("Procesa con los umbrales actuales para generar el análisis.")
            submitted = st.form_submit_button("Procesar", type="primary", use_container_width=True)

        if submitted:
            try:
                df_clean = clean_dataframe(df_raw, mapping)
                df_var = compute_variances(df_clean)
                df_rel = filter_relevant(df_var, impacto_umbral, var_pct_umbral)
                tabla = table_text(df_rel, max_rows=30)

                st.session_state.df_clean = df_clean
                st.session_state.df_var = df_var
                st.session_state.df_rel = df_rel
                st.session_state.tabla_relevantes = tabla

                # Reset outputs
                st.session_state.report_text = ""
                st.session_state.qa_answer = ""

                st.success("Procesado correctamente. Ve a la pestaña 'Análisis'.")
            except Exception as e:
                st.error(f"Error procesando: {e}")

        st.markdown("</div>", unsafe_allow_html=True)


# =========================
# TAB 2: Analysis + charts
# =========================
with tab2:
    if st.session_state.df_var is None:
        st.info("Primero procesa un Excel en la pestaña 'Cargar'.")
    else:
        st.markdown('<div class="section">', unsafe_allow_html=True)
        df_var = st.session_state.df_var
        df_rel = st.session_state.df_rel

        st.subheader("KPIs ejecutivos")
        k = kpis(df_var)

        a, b, c, d = st.columns(4)
        with a:
            kpi_card("Total Presupuesto", fmt_eur(k["total_presupuesto"]))
        with b:
            kpi_card("Total Real", fmt_eur(k["total_real"]))
        with c:
            kpi_card("Total Var€", fmt_eur(k["total_var_eur"]), "Real - Presupuesto")
        with d:
            kpi_card("Total Var%", fmt_pct(k["total_var_pct"]), "Var€ / Presupuesto")

        st.divider()
        c1, c2 = st.columns([1.15, 1])

        with c1:
            st.subheader("Desviaciones calculadas")
            st.dataframe(df_var, use_container_width=True)

        with c2:
            st.subheader("Filas relevantes")
            st.write(f"Filas relevantes: **{len(df_rel)}**")
            st.dataframe(df_rel, use_container_width=True)

        st.divider()
        st.subheader("Gráficos")
        top = df_var.copy()
        top["Impacto"] = top["Var€"].abs()
        top = top.sort_values("Impacto", ascending=False).head(10)

        st.write("Top 10 por impacto absoluto (|Var€|):")
        st.bar_chart(top.set_index("Cuenta")["Impacto"])

        st.write("Var€ (con signo) para Top 10 por impacto:")
        st.bar_chart(top.set_index("Cuenta")["Var€"])

        with st.expander("Tabla que se enviará a la IA"):
            st.code(st.session_state.tabla_relevantes)

        st.markdown("</div>", unsafe_allow_html=True)


# =========================
# TAB 3: AI report + Q&A
# =========================
with tab3:
    if st.session_state.df_rel is None:
        st.info("Primero procesa un Excel en la pestaña 'Cargar'.")
    else:
        st.markdown('<div class="section">', unsafe_allow_html=True)
        st.subheader("Generar informe ejecutivo con IA")

        left, right = st.columns([1.05, 0.95])

        with left:
            with st.form("report_form", border=False):
                st.write("Genera un resumen ejecutivo basado SOLO en filas relevantes.")
                gen = st.form_submit_button("Generar informe", type="primary", use_container_width=True)

            if gen:
                try:
                    with st.spinner("Generando informe…"):
                        txt = generate_report(model, st.session_state.tabla_relevantes, contexto=contexto)
                    st.session_state.report_text = txt
                    st.success("Informe generado.")
                except Exception as e:
                    st.error(f"No se pudo generar el informe: {e}")

            if st.session_state.report_text:
                st.markdown("### Informe")
                st.write(st.session_state.report_text)

                st.download_button(
                    "Descargar informe (.txt)",
                    data=st.session_state.report_text.encode("utf-8"),
                    file_name=f"informe_{datetime.now().strftime('%Y%m%d_%H%M')}.txt",
                    mime="text/plain",
                    use_container_width=True,
                )

        with right:
            st.subheader("Q&A (guiadas + libre)")
            preguntas = [
                "¿Qué revisar primero?",
                "¿Qué desviación es más crítica y por qué?",
                "¿Qué desviaciones pueden afectar la rentabilidad a corto plazo?",
                "¿Qué dato adicional necesito para explicar mejor las desviaciones?",
                "Propón 3 acciones de control para el mes siguiente (sin inventar causas).",
            ]
            selected = st.selectbox("Pregunta guiada", preguntas)
            custom = st.text_input("Pregunta libre (opcional)", value="", placeholder="Ej.: ¿Qué explicaría el aumento de Marketing? (en hipótesis)")

            pregunta_final = custom.strip() if custom.strip() else selected

            with st.form("qa_form", border=False):
                ask = st.form_submit_button("Responder", use_container_width=True)

            if ask:
                try:
                    with st.spinner("Analizando…"):
                        ans = answer_question(model, st.session_state.tabla_relevantes, pregunta_final, contexto=contexto)
                    st.session_state.qa_answer = ans
                except Exception as e:
                    st.error(f"No se pudo responder: {e}")

            if st.session_state.qa_answer:
                st.markdown("### Respuesta")
                st.write(st.session_state.qa_answer)

        st.markdown("</div>", unsafe_allow_html=True)


# =========================
# TAB 4: Export
# =========================
with tab4:
    if st.session_state.df_var is None:
        st.info("Primero procesa un Excel en la pestaña 'Cargar'.")
    else:
        st.markdown('<div class="section">', unsafe_allow_html=True)
        st.subheader("Exportaciones")

        df_var = st.session_state.df_var
        df_rel = st.session_state.df_rel

        excel_bytes = to_excel_bytes(df_var, df_rel)
        st.download_button(
            "Descargar Excel con cálculos (Desviaciones + Relevantes)",
            data=excel_bytes,
            file_name=f"desviaciones_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            use_container_width=True,
        )

        st.markdown("</div>", unsafe_allow_html=True)




