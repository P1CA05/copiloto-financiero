import os
from io import BytesIO
import pandas as pd
import streamlit as st

from openai import OpenAI

# PDF
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas


# -----------------------------
# Configuración Streamlit
# -----------------------------
st.set_page_config(
    page_title="Copiloto Financiero",
    page_icon="📊",
    layout="wide"
)


# -----------------------------
# Utilidades
# -----------------------------
def normalizar_columnas(df: pd.DataFrame) -> pd.DataFrame:
    """
    Normaliza nombres de columnas (trim, minúsculas, sin espacios extra).
    No cambia el contenido, solo el nombre de columnas.
    """
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]
    return df


def detectar_y_mapear_columnas(df: pd.DataFrame) -> dict:
    """
    Busca columnas requeridas aunque el usuario haya escrito variantes comunes.
    Requeridas lógicas: Cuenta, Presupuesto, Real
    Devuelve mapping { "Cuenta": col_real, "Presupuesto": col_real, "Real": col_real }
    Lanza ValueError si no encuentra.
    """
    cols = list(df.columns)

    # Diccionario de sinónimos / variantes
    candidatos = {
        "Cuenta": ["Cuenta", "Concepto", "Partida", "Categoria", "Categoría", "Cuenta contable"],
        "Presupuesto": ["Presupuesto", "Budget", "Previsto", "Plan", "Presupuestado"],
        "Real": ["Real", "Actual", "Ejecutado", "Gastado", "Ingresado"],
    }

    mapping = {}
    for key, opciones in candidatos.items():
        found = None
        for opt in opciones:
            if opt in cols:
                found = opt
                break
        if not found:
            # Intento “case-insensitive”
            lower_map = {c.lower(): c for c in cols}
            for opt in opciones:
                if opt.lower() in lower_map:
                    found = lower_map[opt.lower()]
                    break

        if not found:
            raise ValueError(
                f"Falta la columna '{key}'. Columnas detectadas: {cols}. "
                f"Necesitas (al menos): Cuenta, Presupuesto, Real."
            )

        mapping[key] = found

    return mapping


def convertir_numerico_robusto(s: pd.Series) -> pd.Series:
    """
    Convierte a numérico soportando:
    - separadores de miles
    - coma decimal
    - símbolos tipo €
    """
    # Convertimos a string
    x = s.astype(str).str.strip()

    # Quitamos símbolos comunes
    x = x.str.replace("€", "", regex=False)
    x = x.str.replace("$", "", regex=False)

    # Si hay coma decimal, la pasamos a punto; y quitamos separadores de miles.
    # Ejemplos:
    # "12.345,67" -> "12345.67"
    # "12,345.67" -> "12345.67" (caso rarísimo mezclado; intentamos no romper)
    # Estrategia:
    # - si contiene "," y "." y la coma aparece después del punto -> formato europeo
    def _fix(v: str) -> str:
        if v.count(",") > 0 and v.count(".") > 0:
            if v.rfind(",") > v.rfind("."):
                v = v.replace(".", "")
                v = v.replace(",", ".")
            else:
                v = v.replace(",", "")
        else:
            # solo comas: asumimos coma decimal y quitamos puntos de miles
            if v.count(",") > 0:
                v = v.replace(".", "")
                v = v.replace(",", ".")
        return v

    x = x.apply(_fix)

    # Finalmente, a numérico
    return pd.to_numeric(x, errors="coerce")


def calcular_desviaciones(df: pd.DataFrame, col_cuenta: str, col_pres: str, col_real: str) -> pd.DataFrame:
    """
    Devuelve df con:
    - Cuenta (texto)
    - Presupuesto (num)
    - Real (num)
    - Var€ = Real - Presupuesto
    - Var% = Var€ / Presupuesto (si Presupuesto==0 -> NaN)
    - Impacto = abs(Var€)
    """
    out = df[[col_cuenta, col_pres, col_real]].copy()
    out = out.rename(columns={col_cuenta: "Cuenta", col_pres: "Presupuesto", col_real: "Real"})

    out["Presupuesto"] = convertir_numerico_robusto(out["Presupuesto"])
    out["Real"] = convertir_numerico_robusto(out["Real"])

    # Eliminamos filas sin Cuenta
    out["Cuenta"] = out["Cuenta"].astype(str).str.strip()
    out = out[out["Cuenta"].ne("")].copy()

    # Calculamos
    out["Var€"] = out["Real"] - out["Presupuesto"]

    # Evitar división por 0
    out["Var%"] = out.apply(
        lambda r: (r["Var€"] / r["Presupuesto"]) if pd.notna(r["Presupuesto"]) and r["Presupuesto"] != 0 else float("nan"),
        axis=1
    )

    out["Impacto"] = out["Var€"].abs()

    return out


def filtrar_relevantes(df_calc: pd.DataFrame, umbral_impacto: float, umbral_var_pct: float) -> pd.DataFrame:
    """
    Relevante si:
      Impacto >= umbral_impacto  OR  abs(Var%) >= umbral_var_pct
    """
    mask = (df_calc["Impacto"] >= umbral_impacto) | (df_calc["Var%"].abs() >= umbral_var_pct)
    return df_calc[mask].copy()


def resumen_ejecutivo_prompt(tabla: str) -> str:
    """
    Prompt “estable” y no técnico, con límites claros para no inventar causas.
    """
    return f"""
Actúa como un controller financiero senior especializado en pymes.

Objetivo:
Explicar a dirección las desviaciones presupuestarias más relevantes del mes.

Contexto:
Se te proporciona una tabla con desviaciones ya calculadas y seleccionadas como relevantes.

Límites:
- No inventes cifras ni causas.
- Si una causa es una hipótesis, indícalo explícitamente.
- Si faltan datos para explicar el porqué, dilo claramente.

Formato:
- Título: "Resumen Ejecutivo de Desviaciones Presupuestarias"
- Máximo 5 bullets claros.
- Lenguaje no técnico.
- En cada bullet, incluye: cuenta, desviación (Var€), desviación % (Var%) y una interpretación prudente.
- Cierra con "Próximos pasos" (1 bullet) con acciones sugeridas.

Datos:
{tabla}
""".strip()


def generar_informe_con_openai(client: OpenAI, model: str, tabla_texto: str) -> str:
    prompt = resumen_ejecutivo_prompt(tabla_texto)

    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "user", "content": prompt}
        ],
        temperature=0.2
    )

    return resp.choices[0].message.content.strip()


def texto_a_pdf_bytes(titulo: str, texto: str) -> bytes:
    """
    Genera un PDF simple (A4) desde texto.
    """
    buffer = BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    width, height = A4

    x = 50
    y = height - 60

    c.setFont("Helvetica-Bold", 14)
    c.drawString(x, y, titulo)
    y -= 30
    c.setFont("Helvetica", 10)

    max_chars = 110

    for linea in texto.split("\n"):
        if y < 60:
            c.showPage()
            c.setFont("Helvetica", 10)
            y = height - 60

        # troceo si es larga
        while len(linea) > max_chars:
            c.drawString(x, y, linea[:max_chars])
            linea = linea[max_chars:]
            y -= 14
            if y < 60:
                c.showPage()
                c.setFont("Helvetica", 10)
                y = height - 60

        c.drawString(x, y, linea)
        y -= 14

    c.save()
    pdf = buffer.getvalue()
    buffer.close()
    return pdf


def formatear_tabla_para_ia(df_relevante: pd.DataFrame) -> str:
    """
    Crea una tabla de texto limpia para enviar al modelo.
    """
    df = df_relevante.copy()

    # Redondeos para mejor lectura
    df["Var%"] = df["Var%"].round(4)
    df["Var€"] = df["Var€"].round(2)
    df["Impacto"] = df["Impacto"].round(2)

    # Orden por impacto (desc)
    df = df.sort_values("Impacto", ascending=False)

    return df.to_string(index=False)


# -----------------------------
# Sidebar: configuración
# -----------------------------
st.sidebar.title("Configuración")

model = st.sidebar.selectbox(
    "Modelo",
    options=["gpt-4o-mini", "gpt-4.1-mini", "gpt-4.1"],
    index=0
)

st.sidebar.subheader("Criterios de relevancia")
umbral_impacto = st.sidebar.number_input("Umbral Impacto (€)", min_value=0.0, value=1000.0, step=100.0)
umbral_var_pct = st.sidebar.number_input("Umbral Var% (ej. 0.10 = 10%)", min_value=0.0, value=0.10, step=0.01, format="%.2f")

st.sidebar.caption("Relevante si Impacto ≥ umbral o |Var%| ≥ umbral.")

# API Key desde Secrets (Streamlit Cloud) o env var (local)
api_key = st.secrets.get("OPENAI_API_KEY", os.getenv("OPENAI_API_KEY"))


# -----------------------------
# UI principal
# -----------------------------
st.title("📊 Copiloto Financiero")
st.write("Análisis de desviaciones presupuestarias y generación de informe ejecutivo con IA.")

st.markdown("## 1) Sube tu Excel")
uploaded = st.file_uploader(
    "Sube un Excel (.xlsx / .xlsm) con columnas: Cuenta, Presupuesto, Real",
    type=["xlsx", "xlsm"]
)

if not uploaded:
    st.info("Sube un Excel para empezar. Si quieres, crea uno con 3 columnas: Cuenta | Presupuesto | Real.")
    st.stop()

# Leer Excel
try:
    # Intento: primera hoja por defecto
    df_raw = pd.read_excel(uploaded)
    df_raw = normalizar_columnas(df_raw)
except Exception as e:
    st.error(f"No se pudo leer el Excel: {type(e).__name__}: {e}")
    st.stop()

# Mapeo columnas
try:
    mapping = detectar_y_mapear_columnas(df_raw)
except ValueError as e:
    st.error(str(e))
    st.stop()

col_cuenta = mapping["Cuenta"]
col_pres = mapping["Presupuesto"]
col_real = mapping["Real"]

# Preview
st.markdown("## 2) Vista previa de datos")
st.dataframe(df_raw[[col_cuenta, col_pres, col_real]].head(50), use_container_width=True)

# Calcular desviaciones
st.markdown("## 3) Desviaciones calculadas (preview)")
df_calc = calcular_desviaciones(df_raw, col_cuenta, col_pres, col_real)

# Mostramos preview
st.dataframe(df_calc.head(50), use_container_width=True)

# Filas relevantes
st.markdown("## 4) Filas relevantes")
df_relevante = filtrar_relevantes(df_calc, umbral_impacto=umbral_impacto, umbral_var_pct=umbral_var_pct)

st.write(f"Filas relevantes: **{len(df_relevante)}**")

if len(df_relevante) == 0:
    st.warning("No hay filas relevantes con los umbrales actuales. Prueba a bajar los umbrales.")
    st.stop()

st.dataframe(
    df_relevante.sort_values("Impacto", ascending=False).head(200),
    use_container_width=True
)

# Preparar tabla para IA
tabla_texto = formatear_tabla_para_ia(df_relevante)

with st.expander("Ver tabla enviada a la IA"):
    st.code(tabla_texto[:8000])  # Evitar pantallas infinitas


# Informe IA
st.markdown("## 5) Generar informe ejecutivo con IA")

if not api_key:
    st.error("Falta OPENAI_API_KEY. Añádela en Secrets (Streamlit Cloud) o como variable de entorno.")
    st.stop()

client = OpenAI(api_key=api_key)

if "informe_texto" not in st.session_state:
    st.session_state["informe_texto"] = ""

col1, col2 = st.columns([1, 2])

with col1:
    generar = st.button("🧠 Generar informe", type="primary")

with col2:
    st.caption("Consejo: si el informe no se genera, revisa Secrets y que el modelo seleccionado esté disponible en tu cuenta.")

if generar:
    with st.spinner("Generando informe (puede tardar unos segundos)..."):
        try:
            informe = generar_informe_con_openai(client, model=model, tabla_texto=tabla_texto)
            st.session_state["informe_texto"] = informe
            st.success("Informe generado.")
        except Exception as e:
            st.error(f"Error al llamar a la IA: {type(e).__name__}: {e}")

# Mostrar informe + descargas
informe_texto = st.session_state.get("informe_texto", "").strip()

if informe_texto:
    st.markdown("---")
    st.markdown("## 📌 Informe")
    st.write(informe_texto)

    # Descargar TXT
    st.download_button(
        "⬇️ Descargar informe (.txt)",
        data=informe_texto.encode("utf-8"),
        file_name="informe_desviaciones.txt",
        mime="text/plain"
    )

    # Descargar PDF
    pdf_bytes = texto_a_pdf_bytes(
        "Resumen Ejecutivo de Desviaciones Presupuestarias",
        informe_texto
    )

    st.download_button(
        "⬇️ Descargar informe (.pdf)",
        data=pdf_bytes,
        file_name="informe_desviaciones.pdf",
        mime="application/pdf"
    )
else:
    st.info("Pulsa **Generar informe** para crear el resumen ejecutivo con IA.")

