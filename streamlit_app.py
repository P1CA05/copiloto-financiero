from __future__ import annotations

import os
import io
import pandas as pd
import streamlit as st
import matplotlib.pyplot as plt

from openai import OpenAI

from analysis import (
    normalize_columns,
    auto_map_columns,
    validate_and_clean,
    compute_deviations,
    select_relevant,
    pareto_summary,
)
from prompts import resumen_ejecutivo_prompt, preguntas_recomendadas_prompt
from reporting import df_to_excel_bytes, text_to_txt_bytes, text_to_pdf_bytes


# -------------------------
# Config UI
# -------------------------
st.set_page_config(page_title="Copiloto Financiero", page_icon="📊", layout="wide")

st.title("📊 Copiloto Financiero")
st.caption("Análisis de desviaciones presupuestarias + informe ejecutivo con IA (modo estricto).")


# -------------------------
# Helpers
# -------------------------
def money(x: float) -> str:
    try:
        return f"{x:,.0f} €".replace(",", ".")
    except Exception:
        return str(x)

def pct(x: float) -> str:
    try:
        return f"{x*100:.1f}%"
    except Exception:
        return str(x)

def get_openai_client() -> OpenAI | None:
    # Streamlit Cloud secrets: st.secrets["OPENAI_API_KEY"]
    key = None
    try:
        key = st.secrets.get("OPENAI_API_KEY", None)
    except Exception:
        key = None

    if not key:
        key = os.getenv("OPENAI_API_KEY")

    if not key:
        return None

    return OpenAI(api_key=key)

def safe_ai_call(client: OpenAI, model: str, prompt: str) -> str:
    # Chat Completions compatible con openai>=1.x
    resp = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.2,
    )
    return resp.choices[0].message.content.strip()


# -------------------------
# Sidebar
# -------------------------
st.sidebar.header("⚙️ Configuración")

model = st.sidebar.selectbox("Modelo", ["gpt-4o-mini", "gpt-4.1-mini"], index=0)

st.sidebar.subheader("Criterios de relevancia")
umbral_impacto = st.sidebar.number_input("Umbral Impacto (€)", min_value=0.0, value=1000.0, step=100.0)
umbral_var_pct = st.sidebar.number_input("Umbral Var% (ej. 0.10 = 10%)", min_value=0.0, value=0.10, step=0.01, format="%.2f")

st.sidebar.subheader("Opciones de análisis")
agrupar_cuentas = st.sidebar.checkbox("Agrupar cuentas duplicadas (suma Presupuesto/Real)", value=True)
top_n_ai = st.sidebar.slider("Máx. filas enviadas a IA (top por impacto)", min_value=5, max_value=80, value=30)

st.sidebar.subheader("IA")
client = get_openai_client()
if client is None:
    st.sidebar.warning("No detecto OPENAI_API_KEY. La app funcionará sin IA (modo fallback).")
else:
    st.sidebar.success("API Key detectada (Secrets/ENV).")

contexto_extra = st.sidebar.text_area("Contexto opcional (no se inventa nada)", placeholder="Ej: Campaña nueva en marketing, contratación temporal, etc.")


# -------------------------
# Session state init
# -------------------------
if "report_text" not in st.session_state:
    st.session_state.report_text = ""
if "qa_text" not in st.session_state:
    st.session_state.qa_text = ""
if "df_raw" not in st.session_state:
    st.session_state.df_raw = None
if "df_calc" not in st.session_state:
    st.session_state.df_calc = None
if "df_rel" not in st.session_state:
    st.session_state.df_rel = None


# -------------------------
# Tabs
# -------------------------
tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
    "1) Subir Excel",
    "2) Vista previa",
    "3) Desviaciones",
    "4) Relevantes",
    "5) Informe IA",
    "6) Preguntas",
])

# -------------------------
# 1) Upload
# -------------------------
with tab1:
    st.subheader("1) Sube tu Excel")
    st.write("Formato mínimo: columnas **Cuenta, Presupuesto, Real**. Se admiten .xlsx y .xlsm.")

    uploaded = st.file_uploader("Selecciona archivo", type=["xlsx", "xlsm"])

    col_left, col_right = st.columns([1, 1])

    with col_left:
        st.info("Consejo: si tu Excel tiene varias hojas, podrás elegir cuál leer.")
    with col_right:
        if st.button("Cargar datos de ejemplo"):
            df_demo = pd.DataFrame({
                "Cuenta": ["Ventas", "Marketing", "Personal", "Alquiler", "Viajes", "Servicios externos"],
                "Presupuesto": [120000, 15000, 38000, 8000, 1800, 6000],
                "Real": [110000, 25000, 40000, 8000, 3000, 9000],
            })
            st.session_state.df_raw = df_demo
            st.success("Datos de ejemplo cargados.")
            st.rerun()

    if uploaded is not None:
        # Leer Excel: si tiene varias hojas, elegir
        xls = pd.ExcelFile(uploaded)
        sheet = st.selectbox("Hoja", xls.sheet_names, index=0)
        df = pd.read_excel(uploaded, sheet_name=sheet)
        df = normalize_columns(df)
        st.session_state.df_raw = df
        st.success(f"Archivo cargado. Hoja: {sheet}. Filas: {len(df)}")
        st.rerun()


# -------------------------
# 2) Preview + mapping + validation
# -------------------------
with tab2:
    st.subheader("2) Vista previa de datos + validación")

    df_raw = st.session_state.df_raw
    if df_raw is None:
        st.warning("Sube un Excel o carga datos de ejemplo en la pestaña 1.")
    else:
        st.write("Vista previa:")
        st.dataframe(df_raw.head(20), use_container_width=True)

        st.markdown("### Mapeo de columnas")
        auto = auto_map_columns(df_raw)
        cols = list(df_raw.columns)

        c1, c2, c3 = st.columns(3)
        with c1:
            cuenta_col = st.selectbox("Cuenta", options=cols, index=cols.index(auto.get("Cuenta", cols[0])) if auto.get("Cuenta") in cols else 0)
        with c2:
            presu_col = st.selectbox("Presupuesto", options=cols, index=cols.index(auto.get("Presupuesto", cols[0])) if auto.get("Presupuesto") in cols else 0)
        with c3:
            real_col = st.selectbox("Real", options=cols, index=cols.index(auto.get("Real", cols[0])) if auto.get("Real") in cols else 0)

        colmap = {"Cuenta": cuenta_col, "Presupuesto": presu_col, "Real": real_col}

        df_clean, ok_msgs, warn_msgs = validate_and_clean(df_raw, colmap)

        st.markdown("### Checklist")
        if ok_msgs:
            st.success("OK:\n- " + "\n- ".join(ok_msgs))
        if warn_msgs:
            st.warning("Avisos:\n- " + "\n- ".join(warn_msgs))

        if warn_msgs:
            st.stop()

        # Guardar limpio como "raw canonical"
        if agrupar_cuentas:
            df_grouped = df_clean.groupby("Cuenta", as_index=False)[["Presupuesto", "Real"]].sum()
            st.info("Agrupación activada: se han sumado cuentas duplicadas.")
            st.session_state.df_raw = df_grouped
        else:
            st.session_state.df_raw = df_clean

        st.success("Validación OK. Puedes ir a la pestaña 3.")


# -------------------------
# 3) Deviations + charts
# -------------------------
with tab3:
    st.subheader("3) Desviaciones calculadas")

    df_raw = st.session_state.df_raw
    if df_raw is None:
        st.warning("Necesitas cargar datos primero.")
    else:
        df_calc = compute_deviations(df_raw)

        # KPIs
        neto = float(df_calc["Var€"].sum())
        total_impacto = float(df_calc["Impacto"].sum())

        k1, k2, k3 = st.columns(3)
        k1.metric("Impacto neto (suma Var€)", money(neto))
        k2.metric("Impacto total (suma |Var€|)", money(total_impacto))
        k3.metric("Nº filas", str(len(df_calc)))

        st.session_state.df_calc = df_calc

        st.dataframe(
            df_calc.style.format({"Presupuesto": money, "Real": money, "Var€": money, "Var%": pct, "Impacto": money}),
            use_container_width=True
        )

        st.markdown("### Gráficos")
        top = df_calc.sort_values("Impacto", ascending=False).head(10)

        fig = plt.figure()
        plt.barh(top["Cuenta"][::-1], top["Var€"][::-1])
        plt.title("Top 10 desviaciones por Var€ (signo)")
        st.pyplot(fig, clear_figure=True)

        fig2 = plt.figure()
        plt.barh(top["Cuenta"][::-1], top["Impacto"][::-1])
        plt.title("Top 10 por Impacto (|Var€|)")
        st.pyplot(fig2, clear_figure=True)


# -------------------------
# 4) Relevant + Pareto + filters
# -------------------------
with tab4:
    st.subheader("4) Filas relevantes")

    df_calc = st.session_state.df_calc
    if df_calc is None:
        st.warning("Primero calcula desviaciones en la pestaña 3.")
    else:
        df_rel = select_relevant(df_calc, umbral_impacto=umbral_impacto, umbral_var_pct=umbral_var_pct)
        st.session_state.df_rel = df_rel

        st.write(f"Filas relevantes: **{len(df_rel)}**")

        # Filtros
        c1, c2 = st.columns(2)
        with c1:
            modo = st.radio("Filtro", ["Todas", "Solo sobregasto (Var€>0)", "Solo ahorro/menor gasto (Var€<0)"], horizontal=True)
        with c2:
            query = st.text_input("Buscar por Cuenta", placeholder="Ej: Marketing")

        view = df_rel.copy()
        if modo == "Solo sobregasto (Var€>0)":
            view = view[view["Var€"] > 0]
        elif modo == "Solo ahorro/menor gasto (Var€<0)":
            view = view[view["Var€"] < 0]

        if query.strip():
            view = view[view["Cuenta"].str.contains(query.strip(), case=False, na=False)]

        st.dataframe(
            view.style.format({"Presupuesto": money, "Real": money, "Var€": money, "Var%": pct, "Impacto": money}),
            use_container_width=True
        )

        # Pareto
        st.markdown("### Pareto (80/20)")
        p = pareto_summary(df_rel)
        st.info(f"Top 80% del impacto explicado por **{p['top80_count']}** cuentas. Share aprox: **{p['top80_share']*100:.1f}%**")
        if p["top80_accounts"]:
            st.write("Cuentas:", ", ".join(p["top80_accounts"]))


# -------------------------
# 5) AI Report + downloads
# -------------------------
with tab5:
    st.subheader("5) Generar informe ejecutivo con IA")

    df_rel = st.session_state.df_rel
    df_calc = st.session_state.df_calc
    df_raw = st.session_state.df_raw

    if df_rel is None or df_calc is None or df_raw is None:
        st.warning("Necesitas cargar datos, calcular desviaciones y seleccionar relevantes.")
    else:
        # Tabla enviada a IA (limitada)
        df_send = df_rel.head(top_n_ai).copy()
        tabla_texto = df_send.to_string(index=False)

        with st.expander("Ver tabla enviada a la IA"):
            st.code(tabla_texto)

        # Fallback determinista (si no hay IA)
        def fallback_report() -> str:
            if df_rel.empty:
                return "HECHO: No hay filas relevantes con los umbrales actuales.\nSiguiente paso: baja umbrales o revisa la calidad del dataset."
            top5 = df_rel.head(5)
            lines = ["Resumen Ejecutivo de Desviaciones Presupuestarias (sin IA)"]
            for _, r in top5.iterrows():
                lines.append(
                    f"HECHO: {r['Cuenta']} tiene Var€={money(float(r['Var€']))} (Var%={pct(float(r['Var%']) if pd.notna(r['Var%']) else 0)}), Impacto={money(float(r['Impacto']))}. "
                    f"Siguiente paso: validar motivo interno (dato no disponible en el Excel)."
                )
            return "\n".join(lines)

        if st.button("🧠 Generar informe"):
            if client is None:
                st.session_state.report_text = fallback_report()
                st.success("Informe generado (fallback sin IA).")
            else:
                prompt = resumen_ejecutivo_prompt(tabla_texto, contexto_extra=contexto_extra)
                try:
                    out = safe_ai_call(client, model=model, prompt=prompt)
                    st.session_state.report_text = out
                    st.success("Informe generado.")
                except Exception as e:
                    st.session_state.report_text = fallback_report()
                    st.error(f"Falló la IA. Se generó informe fallback. Detalle: {type(e).__name__}: {e}")

        if st.session_state.report_text:
            st.markdown("### 📌 Informe")
            st.write(st.session_state.report_text)

            # Exportables
            c1, c2, c3 = st.columns(3)
            with c1:
                st.download_button(
                    "Descargar informe (.txt)",
                    data=text_to_txt_bytes(st.session_state.report_text),
                    file_name="informe_ejecutivo.txt",
                    mime="text/plain",
                )
            with c2:
                pdf_bytes = text_to_pdf_bytes(
                    title="Resumen Ejecutivo de Desviaciones Presupuestarias",
                    subtitle=f"Umbral Impacto: {money(umbral_impacto)} | Umbral Var%: {pct(umbral_var_pct)} | Modelo: {model}",
                    text=st.session_state.report_text,
                )
                st.download_button(
                    "Descargar informe (.pdf)",
                    data=pdf_bytes,
                    file_name="informe_ejecutivo.pdf",
                    mime="application/pdf",
                )
            with c3:
                excel_bytes = df_to_excel_bytes(
                    df_raw=df_raw,
                    df_calc=df_calc,
                    df_rel=df_rel,
                    report_text=st.session_state.report_text,
                )
                st.download_button(
                    "Descargar paquete (.xlsx)",
                    data=excel_bytes,
                    file_name="salida_copiloto_financiero.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )


# -------------------------
# 6) Q&A (preguntas) - siempre visible
# -------------------------
with tab6:
    st.subheader("6) Preguntas (para dirección / análisis)")

    df_rel = st.session_state.df_rel

    preguntas_base = [
        "¿Qué revisar primero?",
        "¿Dónde está el mayor impacto y por qué podría ser crítico?",
        "¿Qué partidas explican el 80% del impacto?",
        "¿Qué acciones inmediatas propondrías sin inventar causas?",
        "Redacta un mensaje breve para dirección con los 3 puntos clave.",
        "¿Qué datos faltan para explicar las desviaciones con certeza?",
        "¿Qué preguntas harías a Marketing/Operaciones/RRHH para aclarar?",
    ]

    st.write("Estas preguntas aparecen siempre. Si además hay filas relevantes, podemos generar preguntas automáticas basadas en la tabla.")

    colA, colB = st.columns([2, 1])
    with colA:
        q = st.selectbox("Pregunta", preguntas_base)
    with colB:
        if st.button("Responder"):
            if df_rel is None or df_rel.empty:
                st.session_state.qa_text = (
                    "DATO INSUFICIENTE: No hay filas relevantes cargadas. "
                    "Siguiente paso: sube un Excel y revisa la pestaña 4."
                )
            else:
                # Si hay IA: generar preguntas/acciones recomendadas
                df_send = df_rel.head(top_n_ai).copy()
                tabla_texto = df_send.to_string(index=False)

                if client is None:
                    st.session_state.qa_text = (
                        "HECHO: Las 2-3 cuentas con mayor impacto son las prioritarias.\n"
                        "Siguiente paso: validar con responsables (no hay contexto de causas en el Excel).\n"
                        "DATO INSUFICIENTE: sin información de drivers (campañas, headcount, proveedores), no se puede concluir causa."
                    )
                else:
                    # Para preguntas “genéricas”, usamos un prompt de preguntas recomendadas,
                    # y para la pregunta seleccionada, usamos el prompt del resumen.
                    try:
                        # Respuesta breve: reutilizamos el prompt del resumen para mantener “modo estricto”
                        prompt = resumen_ejecutivo_prompt(tabla_texto, contexto_extra=contexto_extra)
                        out = safe_ai_call(client, model=model, prompt=prompt)
                        st.session_state.qa_text = f"Pregunta: {q}\n\n{out}"
                    except Exception as e:
                        st.session_state.qa_text = f"Error al responder con IA: {type(e).__name__}: {e}"

    if st.session_state.qa_text:
        st.markdown("### Respuesta")
        st.write(st.session_state.qa_text)

    st.markdown("### Generar preguntas recomendadas + acciones (automático)")
    if st.button("Generar preguntas y acciones recomendadas"):
        if df_rel is None or df_rel.empty:
            st.warning("No hay filas relevantes todavía.")
        else:
            df_send = df_rel.head(top_n_ai).copy()
            tabla_texto = df_send.to_string(index=False)
            if client is None:
                st.session_state.qa_text = (
                    "HECHO: Prioriza las partidas de mayor impacto.\n"
                    "Preguntas: ¿Qué cambió vs presupuesto? ¿Hubo eventos puntuales? ¿Cambios de precio/proveedor?\n"
                    "Acciones: pedir desglose, validar facturas, revisar hipótesis de ventas/campañas."
                )
            else:
                try:
                    prompt = preguntas_recomendadas_prompt(tabla_texto)
                    out = safe_ai_call(client, model=model, prompt=prompt)
                    st.session_state.qa_text = out
                except Exception as e:
                    st.error(f"No se pudo generar: {type(e).__name__}: {e}")


