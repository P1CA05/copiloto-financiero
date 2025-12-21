from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

from openai import OpenAI

import analysis
import prompts
import reporting


# ----------------------------
# Config / UI base
# ----------------------------
st.set_page_config(
    page_title="Copiloto Financiero",
    page_icon="📊",
    layout="wide",
)

CUSTOM_CSS = """
<style>
/* Fondo y tipografía */
.block-container { padding-top: 1.5rem; padding-bottom: 3rem; }
h1, h2, h3 { letter-spacing: -0.02em; }
div[data-testid="stMetricValue"] { font-size: 1.35rem; }

/* “Cards” suaves */
.card {
  border: 1px solid rgba(255,255,255,0.10);
  border-radius: 16px;
  padding: 16px;
  background: rgba(255,255,255,0.03);
}

/* Botones */
.stButton>button {
  border-radius: 12px;
  padding: 0.6rem 1rem;
}

/* Dataframes */
div[data-testid="stDataFrame"] { border-radius: 14px; overflow: hidden; }
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)


def get_openai_client() -> OpenAI | None:
    # Streamlit Cloud: se recomienda guardar OPENAI_API_KEY en Secrets
    api_key = None
    try:
        api_key = st.secrets.get("OPENAI_API_KEY", None)
    except Exception:
        api_key = None

    if not api_key:
        # Fallback: variable de entorno si existiera
        import os
        api_key = os.getenv("OPENAI_API_KEY")

    if not api_key:
        return None
    return OpenAI(api_key=api_key)


@st.cache_data(show_spinner=False)
def cached_budget_compute(file_bytes: bytes, impacto_umbral: float, varpct_umbral: float) -> analysis.BudgetAnalysisResult:
    df = analysis.load_excel(file_bytes)
    ok, errs = analysis.validate_budget_df(df)
    if not ok:
        raise ValueError(" | ".join(errs))
    return analysis.compute_budget_deviations(df, impacto_umbral=impacto_umbral, varpct_umbral=varpct_umbral)


def render_kpis(kpis: dict):
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Presupuesto", reporting.fmt_eur(kpis["total_presupuesto"]))
    c2.metric("Total Real", reporting.fmt_eur(kpis["total_real"]))
    c3.metric("Variación total", reporting.fmt_eur(kpis["total_var_eur"]))
    c4.metric("Variación % total", reporting.fmt_pct(kpis["total_var_pct"]))


def chart_top_devs(df_calc: pd.DataFrame, top_n: int = 10) -> alt.Chart:
    d = df_calc.copy()
    d = d.sort_values("Impacto", ascending=False).head(top_n)
    # Para gráfico: Var€ con signo
    base = alt.Chart(d).mark_bar().encode(
        x=alt.X("Var€:Q", title="Var€"),
        y=alt.Y("Cuenta:N", sort="-x", title="Cuenta"),
        tooltip=["Cuenta:N", "Presupuesto:Q", "Real:Q", "Var€:Q", "Var%:Q", "Impacto:Q"],
    ).properties(height=320)
    return base


def safe_float(x, default):
    try:
        return float(x)
    except Exception:
        return default


# ----------------------------
# Sidebar: configuración
# ----------------------------
st.sidebar.markdown("## ⚙️ Configuración")

model = st.sidebar.selectbox(
    "Modelo",
    options=["gpt-4o-mini", "gpt-4.1-mini", "gpt-4o"],
    index=0,
    help="Si alguno no estuviera disponible en tu cuenta, usa gpt-4o-mini.",
)

impacto_umbral = st.sidebar.number_input(
    "Umbral Impacto (€)",
    min_value=0.0,
    value=1000.0,
    step=100.0,
)

varpct_umbral = st.sidebar.number_input(
    "Umbral Var% (ej. 0.10 = 10%)",
    min_value=0.0,
    value=0.10,
    step=0.01,
    format="%.2f",
)

st.sidebar.markdown("---")
st.sidebar.caption("Tip: guarda la API en **App settings → Secrets** como `OPENAI_API_KEY`.")


# ----------------------------
# Header
# ----------------------------
st.markdown("## 📊 Copiloto Financiero")
st.caption("Análisis de desviaciones presupuestarias + Informe ejecutivo con IA + Extensión a otros documentos financieros.")


# ----------------------------
# Tabs principales
# ----------------------------
tab1, tab2, tab3, tab4 = st.tabs([
    "1) Subir documentos",
    "2) Presupuesto vs Real",
    "3) Informe IA y descarga",
    "4) Preguntas y mejoras",
])


# =========================================================
# TAB 1: Uploads
# =========================================================
with tab1:
    st.markdown("### 1) Subir documentos")
    st.write("Sube el Excel de **Presupuesto vs Real** (obligatorio). Opcionalmente, puedes subir otros documentos para análisis ampliado.")

    colA, colB = st.columns([1.2, 1])

    with colA:
        budget_file = st.file_uploader(
            "Excel Presupuesto vs Real (obligatorio)",
            type=["xlsx", "xlsm"],
            help="Columnas obligatorias: Cuenta, Presupuesto, Real",
            key="budget_file",
        )

        st.markdown("#### Documentos opcionales (para análisis ampliado)")
        pnl_file = st.file_uploader("P&L / Cuenta de Resultados (opcional)", type=["xlsx", "xlsm"], key="pnl_file")
        balance_file = st.file_uploader("Balance (opcional)", type=["xlsx", "xlsm"], key="balance_file")
        cashflow_file = st.file_uploader("Cash Flow (opcional)", type=["xlsx", "xlsm"], key="cashflow_file")
        invoices_file = st.file_uploader("Libro facturas / gastos (opcional)", type=["xlsx", "xlsm"], key="invoices_file")

    with colB:
        st.markdown('<div class="card">', unsafe_allow_html=True)
        st.markdown("#### Qué valor aporta a una empresa (resumen)")
        st.write(
            "- Reduce tiempo de cierre: identifica desviaciones relevantes automáticamente.\n"
            "- Mejora control: prioriza impacto (€) y variación (%).\n"
            "- Facilita decisiones: informe ejecutivo listo para Dirección.\n"
            "- Escala: admite documentos extra para análisis de rentabilidad, liquidez y eficiencia."
        )
        st.markdown("#### Documentos para máximo rendimiento")
        st.write(
            "- Presupuesto vs Real por cuentas (mensual).\n"
            "- P&L (mensual) para margen y estructura de costes.\n"
            "- Balance para liquidez/endeudamiento.\n"
            "- Cash Flow para caja real.\n"
            "- Mayor de gastos / facturas para explicar causas."
        )
        st.markdown("</div>", unsafe_allow_html=True)

    if budget_file is None:
        st.info("Sube el Excel de Presupuesto vs Real para habilitar el resto de pestañas.")


# =========================================================
# Procesamiento central (si hay budget)
# =========================================================
result: analysis.BudgetAnalysisResult | None = None
error_budget: str | None = None

if budget_file is not None:
    try:
        file_bytes = budget_file.getvalue()
        result = cached_budget_compute(file_bytes, impacto_umbral, varpct_umbral)
    except Exception as e:
        error_budget = f"{type(e).__name__}: {e}"


# =========================================================
# TAB 2: Presupuesto vs Real (preview + cálculos + relevantes)
# =========================================================
with tab2:
    st.markdown("### 2) Presupuesto vs Real")

    if budget_file is None:
        st.warning("Primero sube el Excel en la pestaña 1).")
    elif error_budget:
        st.error("No se pudo procesar el Excel.")
        st.code(error_budget)
    else:
        assert result is not None

        st.markdown("#### KPIs (visión global)")
        render_kpis(result.kpis)

        if result.notes:
            st.caption("Notas de calidad de datos:")
            for n in result.notes:
                st.write(f"- {n}")

        st.markdown("#### Vista previa de datos (original)")
        st.dataframe(result.raw_df.head(30), use_container_width=True)

        st.markdown("#### Desviaciones calculadas (preview)")
        df_calc_view = result.calc_df.copy()
        st.dataframe(df_calc_view.head(30), use_container_width=True)

        st.markdown("#### Top desviaciones por impacto")
        st.altair_chart(chart_top_devs(result.calc_df, top_n=12), use_container_width=True)

        st.markdown("#### Filas relevantes (según umbrales)")
        st.write(f"Filas relevantes: **{len(result.relevant_df)}**")
        st.dataframe(result.relevant_df, use_container_width=True)


# =========================================================
# TAB 3: Informe IA + descarga
# =========================================================
with tab3:
    st.markdown("### 3) Informe ejecutivo con IA + descarga")

    if budget_file is None:
        st.warning("Primero sube el Excel en la pestaña 1).")
    elif error_budget:
        st.error("No se pudo procesar el Excel, revisa columnas y formatos numéricos.")
        st.code(error_budget)
    else:
        assert result is not None

        client = get_openai_client()
        if client is None:
            st.warning("No hay API key configurada. La app funciona, pero no puede generar el informe con IA.")
            st.info("En Streamlit Cloud: **Manage app → Settings → Secrets** y añade:\n\n`OPENAI_API_KEY = \"tu_clave\"`")
        else:
            kpis_text = reporting.kpis_to_text(result.kpis)
            tabla_texto = analysis.dataframe_for_prompt(result.relevant_df, max_rows=30)

            with st.expander("Ver tabla enviada a la IA"):
                st.code(tabla_texto)

            col1, col2 = st.columns([1, 1])

            with col1:
                generate = st.button("🧠 Generar informe", type="primary")

            if "ai_report" not in st.session_state:
                st.session_state["ai_report"] = None

            if generate:
                with st.spinner("Generando informe..."):
                    prompt = prompts.resumen_ejecutivo_prompt(tabla_texto, kpis_text)
                    resp = client.chat.completions.create(
                        model=model,
                        messages=[{"role": "user", "content": prompt}],
                        temperature=0.2,
                    )
                    st.session_state["ai_report"] = resp.choices[0].message.content

            if st.session_state["ai_report"]:
                st.success("Informe generado.")

                st.markdown("#### Informe")
                st.write(st.session_state["ai_report"])

                report_text = reporting.build_downloadable_report(
                    ai_text=st.session_state["ai_report"],
                    df_relevant=result.relevant_df,
                    kpis_text=kpis_text,
                )

                st.download_button(
                    "⬇️ Descargar informe (.txt)",
                    data=report_text.encode("utf-8"),
                    file_name="informe_desviaciones.txt",
                    mime="text/plain",
                )


# =========================================================
# TAB 4: Q&A + mejoras + documentos extra
# =========================================================
with tab4:
    st.markdown("### 4) Preguntas (controller) + mejoras del producto")

    if budget_file is None:
        st.warning("Primero sube el Excel en la pestaña 1).")
    elif error_budget:
        st.error("No se pudo procesar el Excel.")
        st.code(error_budget)
    else:
        assert result is not None

        # 4.1 Q&A
        st.markdown("#### Pregunta libre sobre los datos (Q&A)")
        client = get_openai_client()

        contexto = []
        contexto.append("KPIs:\n" + reporting.kpis_to_text(result.kpis))
        contexto.append("\nRelevantes:\n" + analysis.dataframe_for_prompt(result.relevant_df, max_rows=30))
        contexto_text = "\n".join(contexto)

        q = st.text_input("Escribe una pregunta (ej.: “¿Por qué marketing sube tanto y qué reviso?”)")

        colq1, colq2 = st.columns([1, 2])
        with colq1:
            ask = st.button("Preguntar", disabled=(client is None or not q))

        if client is None:
            st.info("Para Q&A necesitas API key en Secrets: `OPENAI_API_KEY = \"...\"`")

        if ask and client is not None and q:
            with st.spinner("Analizando..."):
                prompt = prompts.qa_controller_prompt(contexto_text, q)
                resp = client.chat.completions.create(
                    model=model,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.2,
                )
                st.markdown("**Respuesta:**")
                st.write(resp.choices[0].message.content)

        st.markdown("---")

        # 4.2 Mejoras del producto (IA)
        st.markdown("#### Recomendaciones para aportar más valor (producto)")
        st.caption("Esto te genera un backlog de mejoras priorizadas. No rompe nada del flujo actual.")

        if "reco" not in st.session_state:
            st.session_state["reco"] = None

        gen_reco = st.button("Generar recomendaciones", disabled=(client is None))
        if gen_reco and client is not None:
            with st.spinner("Generando recomendaciones..."):
                prompt = prompts.recomendaciones_producto_prompt(contexto_text)
                resp = client.chat.completions.create(
                    model=model,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.3,
                )
                st.session_state["reco"] = resp.choices[0].message.content

        if st.session_state["reco"]:
            st.write(st.session_state["reco"])

        st.markdown("---")

        # 4.3 Documentos extra (cargados en tab1) -> validación suave + preview
        st.markdown("#### Documentos financieros adicionales (opcional)")

        # Recupera desde session uploader (tab1)
        pnl_file = st.session_state.get("pnl_file")
        balance_file = st.session_state.get("balance_file")
        cashflow_file = st.session_state.get("cashflow_file")
        invoices_file = st.session_state.get("invoices_file")

        def show_optional(name: str, f, kind: str):
            if f is None:
                st.caption(f"- {name}: no subido.")
                return
            df, notes = analysis.try_load_financial_statement(f.getvalue(), kind=kind)
            if notes:
                st.warning(" | ".join(notes))
            if df is not None:
                st.success(f"{name}: cargado correctamente.")
                st.dataframe(df.head(25), use_container_width=True)

        show_optional("P&L / Cuenta de Resultados", pnl_file, "pnl")
        show_optional("Balance", balance_file, "balance")
        show_optional("Cash Flow", cashflow_file, "cashflow")
        show_optional("Libro facturas / gastos", invoices_file, "invoices")

        st.info(
            "Siguiente salto de valor (cuando me digas la empresa):\n"
            "- Estandarizar plantillas por ERP/asesoría.\n"
            "- Detección de anomalías (picos por proveedor, duplicados, partidas mal imputadas).\n"
            "- Cohortes y tendencias (últimos 6-12 meses).\n"
            "- KPI pack por sector (margen, CAC, OPEX ratio, liquidez, endeudamiento).\n"
            "- Explicación automática (con facturas/mayor) manteniendo 'no inventar'."
        )



