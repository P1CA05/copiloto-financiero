from __future__ import annotations

import os
import io
import time
import pandas as pd
import streamlit as st
import matplotlib.pyplot as plt

from openai import OpenAI

from analysis import (
    normalize_columns,
    auto_map_columns,
    validate_and_clean,
    group_accounts,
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

# Debug opcional (si quieres ver que NO hay bucle, descomenta)
# st.sidebar.write("Run:", time.time())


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
    resp = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.2,
    )
    return resp.choices[0].message.content.strip()

def fallback_report(df_rel: pd.DataFrame) -> str:
    if df_rel is None or df_rel.empty:
        return "DATO INSUFICIENTE: No hay filas relevantes con los umbrales actuales.\nSiguiente paso: baja umbrales o revisa el dataset."
    top = df_rel.head(5)
    lines = ["Resumen Ejecutivo de Desviaciones Presupuestarias (sin IA)"]
    for _, r in top.iterrows():
        varpct = float(r["Var%"]) if pd.notna(r["Var%"]) else 0.0
        lines.append(
            f"HECHO: {r['Cuenta']} tiene Var€={money(float(r['Var€']))} (Var%={pct(varpct)}), Impacto={money(float(r['Impacto']))}. "
            f"Siguiente paso: pedir desglose/explicación al responsable (dato no está en el Excel)."
        )
    return "\n".join(lines)

@st.cache_data(show_spinner=False)
def read_excel_cached(file_bytes: bytes, sheet_name: str) -> pd.DataFrame:
    bio = io.BytesIO(file_bytes)
    df = pd.read_excel(bio, sheet_name=sheet_name)
    return normalize_columns(df)

@st.cache_data(show_spinner=False)
def compute_cached(df: pd.DataFrame) -> pd.DataFrame:
    return compute_deviations(df)


# -------------------------
# Sidebar
# -------------------------
st.sidebar.header("⚙️ Configuración")

model = st.sidebar.selectbox("Modelo", ["gpt-4o-mini", "gpt-4.1-mini"], index=0)

st.sidebar.subheader("Criterios de relevancia")
umbral_impacto = st.sidebar.number_input("Umbral Impacto (€)", min_value=0.0, value=1000.0, step=100.0)
umbral_var_pct = st.sidebar.number_input("Umbral Var% (ej. 0.10 = 10%)", min_value=0.0, value=0.10, step=0.01, format="%.2f")

st.sidebar.subheader("Opciones")
agrupar = st.sidebar.checkbox("Agrupar cuentas duplicadas", value=True)
top_n_ai = st.sidebar.slider("Máx. filas enviadas a IA (Top impacto)", 5, 80, 30)

st.sidebar.subheader("IA")
client = get_openai_client()
if client is None:
    st.sidebar.warning("No detecto OPENAI_API_KEY. La app funcionará en fallback sin IA.")
else:
    st.sidebar.success("API Key detectada (Secrets/ENV).")

contexto_extra = st.sidebar.text_area("Contexto opcional", placeholder="Ej: campaña nueva, subida de costes, etc.")


# -------------------------
# Session state init
# -------------------------
for key, default in [
    ("df_raw", None),
    ("df_clean", None),
    ("df_calc", None),
    ("df_rel", None),
    ("report_text", ""),
    ("qa_text", ""),
    ("excel_file_bytes", None),
    ("excel_sheet", None),
]:
    if key not in st.session_state:
        st.session_state[key] = default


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
# 1) Upload (SIN rerun)
# -------------------------
with tab1:
    st.subheader("1) Subir Excel")
    st.write("Formato mínimo: **Cuenta, Presupuesto, Real**. Admite varias hojas.")

    uploaded = st.file_uploader("Selecciona archivo", type=["xlsx", "xlsm"])

    c1, c2 = st.columns([1, 1])

    with c1:
        st.info("Si el Excel tiene varias hojas, elige una y pulsa Confirmar carga.")
    with c2:
        if st.button("Cargar datos de ejemplo"):
            df_demo = pd.DataFrame({
                "Cuenta": ["Ventas", "Marketing", "Personal", "Alquiler", "Viajes", "Servicios externos"],
                "Presupuesto": [120000, 15000, 38000, 8000, 1800, 6000],
                "Real": [110000, 25000, 40000, 8000, 3000, 9000],
            })
            st.session_state.df_raw = df_demo
            st.session_state.df_clean = None
            st.session_state.df_calc = None
            st.session_state.df_rel = None
            st.session_state.report_text = ""
            st.session_state.qa_text = ""
            st.success("Datos de ejemplo cargados. Ve a 'Vista previa'.")

    if uploaded is not None:
        # Guardamos bytes en session_state para cache + selección de hoja
        file_bytes = uploaded.getvalue()
        st.session_state.excel_file_bytes = file_bytes

        # Leemos nombres de hojas (sin cache)
        xls = pd.ExcelFile(io.BytesIO(file_bytes))
        sheet_names = xls.sheet_names

        with st.form("upload_form"):
            sheet = st.selectbox("Hoja", sheet_names, index=0)
            submitted = st.form_submit_button("Confirmar carga")

        if submitted:
            df = read_excel_cached(file_bytes, sheet)
            st.session_state.df_raw = df
            st.session_state.excel_sheet = sheet
            # Reset downstream
            st.session_state.df_clean = None
            st.session_state.df_calc = None
            st.session_state.df_rel = None
            st.session_state.report_text = ""
            st.session_state.qa_text = ""
            st.success(f"Excel cargado. Hoja: {sheet}. Filas: {len(df)}")


# -------------------------
# 2) Preview + mapping + validation
# -------------------------
with tab2:
    st.subheader("2) Vista previa + validación")
    df_raw = st.session_state.df_raw

    if df_raw is None:
        st.warning("Sube un Excel o carga datos de ejemplo en la pestaña 1.")
    else:
        st.write("Vista previa (primeras 20 filas):")
        st.dataframe(df_raw.head(20), use_container_width=True)

        st.markdown("### Mapeo de columnas")
        auto = auto_map_columns(df_raw)
        cols = list(df_raw.columns)

        # si no hay cols (raro), cortamos
        if not cols:
            st.error("El Excel no tiene columnas detectables.")
            st.stop()

        def idx(colname, fallback=0):
            return cols.index(colname) if colname in cols else fallback

        with st.form("mapping_form"):
            cc1, cc2, cc3 = st.columns(3)
            with cc1:
                cuenta_col = st.selectbox("Cuenta", options=cols, index=idx(auto.get("Cuenta", ""), 0))
            with cc2:
                presu_col = st.selectbox("Presupuesto", options=cols, index=idx(auto.get("Presupuesto", ""), 0))
            with cc3:
                real_col = st.selectbox("Real", options=cols, index=idx(auto.get("Real", ""), 0))

            submitted = st.form_submit_button("Validar y continuar")

        if submitted:
            colmap = {"Cuenta": cuenta_col, "Presupuesto": presu_col, "Real": real_col}
            df_clean, ok_msgs, warn_msgs = validate_and_clean(df_raw, colmap)

            st.markdown("### Checklist")
            if ok_msgs:
                st.success("OK:\n- " + "\n- ".join(ok_msgs))
            if warn_msgs:
                st.warning("Avisos:\n- " + "\n- ".join(warn_msgs))

            if warn_msgs:
                st.stop()

            if agrupar:
                df_clean = group_accounts(df_clean)
                st.info("Agrupación activada: se han sumado cuentas duplicadas.")

            st.session_state.df_clean = df_clean
            st.success("Validación OK. Ya puedes ir a 'Desviaciones'.")


# -------------------------
# 3) Deviations + charts
# -------------------------
with tab3:
    st.subheader("3) Desviaciones calculadas")
    df_clean = st.session_state.df_clean

    if df_clean is None:
        st.warning("Primero valida el Excel en la pestaña 2.")
    else:
        df_calc = compute_cached(df_clean)
        st.session_state.df_calc = df_calc

        neto = float(df_calc["Var€"].sum())
        total_impacto = float(df_calc["Impacto"].sum())

        k1, k2, k3 = st.columns(3)
        k1.metric("Impacto neto (Σ Var€)", money(neto))
        k2.metric("Impacto total (Σ |Var€|)", money(total_impacto))
        k3.metric("Nº cuentas", str(len(df_calc)))

        st.dataframe(
            df_calc.style.format({"Presupuesto": money, "Real": money, "Var€": money, "Var%": pct, "Impacto": money}),
            use_container_width=True
        )

        st.markdown("### Gráficos (Top 10)")
        top = df_calc.sort_values("Impacto", ascending=False).head(10)

        fig1 = plt.figure()
        plt.barh(top["Cuenta"][::-1], top["Var€"][::-1])
        plt.title("Top 10 desviaciones por Var€ (con signo)")
        st.pyplot(fig1, clear_figure=True)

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
        if df_rel.empty:
            st.info("No hay relevantes con estos umbrales. Baja umbrales.")
            st.stop()

        f1, f2 = st.columns(2)
        with f1:
            modo = st.radio("Filtro", ["Todas", "Solo sobregasto (Var€>0)", "Solo ahorro/menor gasto (Var€<0)"], horizontal=True)
        with f2:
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

        st.markdown("### Pareto 80/20")
        p = pareto_summary(df_rel)
        st.info(f"Top 80% del impacto explicado por **{p['top80_count']}** cuentas. Share: **{p['top80_share']*100:.1f}%**")
        if p["top80_accounts"]:
            st.write("Cuentas:", ", ".join(p["top80_accounts"]))


# -------------------------
# 5) AI Report + downloads
# -------------------------
with tab5:
    st.subheader("5) Informe ejecutivo (IA + fallback)")
    df_rel = st.session_state.df_rel
    df_calc = st.session_state.df_calc
    df_clean = st.session_state.df_clean

    if df_rel is None or df_calc is None or df_clean is None:
        st.warning("Completa las pestañas 2, 3 y 4 primero.")
    else:
        df_send = df_rel.head(top_n_ai).copy()
        tabla_texto = df_send.to_string(index=False)

        with st.expander("Ver tabla enviada a IA"):
            st.code(tabla_texto)

        if st.button("🧠 Generar informe", type="primary"):
            if client is None:
                st.session_state.report_text = fallback_report(df_rel)
                st.success("Informe generado (fallback sin IA).")
            else:
                prompt = resumen_ejecutivo_prompt(tabla_texto, contexto_extra=contexto_extra)
                with st.spinner("Generando con IA..."):
                    try:
                        out = safe_ai_call(client, model=model, prompt=prompt)
                        st.session_state.report_text = out
                        st.success("Informe generado.")
                    except Exception as e:
                        st.session_state.report_text = fallback_report(df_rel)
                        st.error(f"Falló la IA. Se generó fallback. Detalle: {type(e).__name__}: {e}")

        if st.session_state.report_text:
            st.markdown("### 📌 Informe")
            st.write(st.session_state.report_text)

            c1, c2, c3 = st.columns(3)
            with c1:
                st.download_button(
                    "Descargar TXT",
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
                    "Descargar PDF",
                    data=pdf_bytes,
                    file_name="informe_ejecutivo.pdf",
                    mime="application/pdf",
                )
            with c3:
                excel_bytes = df_to_excel_bytes(
                    df_raw=df_clean,
                    df_calc=df_calc,
                    df_rel=df_rel,
                    report_text=st.session_state.report_text,
                )
                st.download_button(
                    "Descargar paquete Excel",
                    data=excel_bytes,
                    file_name="salida_copiloto_financiero.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
        else:
            st.info("Pulsa 'Generar informe' para obtener el resumen.")


# -------------------------
# 6) Preguntas (siempre visibles)
# -------------------------
with tab6:
    st.subheader("6) Preguntas y acciones recomendadas")

    preguntas_base = [
        "¿Qué revisar primero con el equipo?",
        "¿Qué cuentas explican la mayor parte del impacto?",
        "¿Qué datos faltan para explicar las desviaciones con certeza?",
        "¿Qué mensaje breve enviarías a dirección?",
        "¿Qué acciones de control propones para el mes siguiente?",
    ]

    q = st.selectbox("Pregunta", preguntas_base)

    if st.button("Responder", type="primary"):
        df_rel = st.session_state.df_rel
        if df_rel is None or df_rel.empty:
            st.session_state.qa_text = (
                "DATO INSUFICIENTE: No hay filas relevantes cargadas.\n"
                "Siguiente paso: sube un Excel y completa la pestaña 4."
            )
        else:
            tabla_texto = df_rel.head(top_n_ai).to_string(index=False)

            if client is None:
                st.session_state.qa_text = (
                    "HECHO: Prioriza las cuentas con mayor impacto.\n"
                    "DATO INSUFICIENTE: Sin información adicional (drivers), no se puede concluir la causa.\n"
                    "Siguiente paso: pedir desglose y contexto al responsable del área."
                )
            else:
                try:
                    prompt = resumen_ejecutivo_prompt(tabla_texto, contexto_extra=contexto_extra)
                    out = safe_ai_call(client, model=model, prompt=prompt)
                    st.session_state.qa_text = f"Pregunta: {q}\n\n{out}"
                except Exception as e:
                    st.session_state.qa_text = f"Error al responder con IA: {type(e).__name__}: {e}"

    st.markdown("### Respuesta")
    if st.session_state.qa_text:
        st.write(st.session_state.qa_text)
    else:
        st.info("Selecciona una pregunta y pulsa 'Responder'.")

    st.divider()
    st.markdown("### Generar preguntas y acciones recomendadas (automático)")

    if st.button("Generar preguntas + acciones"):
        df_rel = st.session_state.df_rel
        if df_rel is None or df_rel.empty:
            st.warning("No hay filas relevantes todavía.")
        else:
            tabla_texto = df_rel.head(top_n_ai).to_string(index=False)
            if client is None:
                st.session_state.qa_text = (
                    "Preguntas sugeridas:\n"
                    "1) ¿Qué cambió vs presupuesto?\n"
                    "2) ¿Hubo eventos puntuales?\n"
                    "3) ¿Cambios de proveedor/precio?\n\n"
                    "Acciones:\n"
                    "1) Pedir desglose\n"
                    "2) Validar facturas\n"
                    "3) Control de aprobaciones\n"
                )
            else:
                try:
                    prompt = preguntas_recomendadas_prompt(tabla_texto)
                    out = safe_ai_call(client, model=model, prompt=prompt)
                    st.session_state.qa_text = out
                except Exception as e:
                    st.error(f"No se pudo generar: {type(e).__name__}: {e}")



