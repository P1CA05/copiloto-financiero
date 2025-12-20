import os
from google.colab import userdata

os.environ["OPENAI_API_KEY"] = userdata.get("OPENAI_API_KEY")

print("✅ API key cargada correctamente")

!pip -q install openai pandas
print("OK: librerías instaladas")
from openai import OpenAI
client = OpenAI()
import os
import getpass

key = getpass.getpass("Pega tu OPENAI_API_KEY (no se verá al escribir): ")
os.environ["OPENAI_API_KEY"] = key

print("OK: API key cargada (no mostrada)")
def resumen_ejecutivo_prompt(tabla):
    return f"""
Actúa como un controller financiero senior especializado en pymes.

Objetivo:
Explicar a dirección las desviaciones presupuestarias más relevantes del mes.

Contexto:
Se te proporciona una tabla con desviaciones ya calculadas y seleccionadas como relevantes.

Límites:
- No inventes cifras ni causas.
- Si una causa es una hipótesis, indícalo.
- Si faltan datos, dilo explícitamente.

Formato:
Devuelve un resumen ejecutivo en máximo 5 bullets claros, lenguaje no técnico.

Datos:
{tabla}
"""
print("OK: prompt definido")
import pandas as pd
from openai import OpenAI

# Crear cliente (toma la key desde OPENAI_API_KEY)
client = OpenAI()

# Datos simulados (como si vinieran de Excel)
data = [
    {"Cuenta": "Marketing", "Real": 25000, "Presupuesto": 15000, "Var€": 10000, "Var%": 0.66},
    {"Cuenta": "Personal", "Real": 40000, "Presupuesto": 38000, "Var€": 2000, "Var%": 0.05},
    {"Cuenta": "Viajes", "Real": 3000, "Presupuesto": 1800, "Var€": 1200, "Var%": 0.66}
]

# Tabla a texto
df = pd.DataFrame(data)
tabla_texto = df.to_string(index=False)

# Construir prompt
prompt = resumen_ejecutivo_prompt(tabla_texto)

# Llamar a la IA
response = client.chat.completions.create(
    model="gpt-4o-mini",
    messages=[{"role": "user", "content": prompt}],
)

# Imprimir resultado
print(response.choices[0].message.content)

from google.colab import files

uploaded = files.upload()

import pandas as pd

df = pd.read_excel("presupuestomensualprueba.xlsm")
df.head()
df["Var€"] = df["Real"] - df["Presupuesto"]
df["Var%"] = df["Var€"] / df["Presupuesto"]

df["Impacto"] = df["Var€"].abs()

df_relevante = df[
    (df["Impacto"] >= 1000) | (df["Var%"].abs() >= 0.10)
]

tabla_texto = df_relevante.to_string(index=False)

from openai import OpenAI

# 1. Crear cliente (usa la API key ya cargada en el entorno)
client = OpenAI()

# 2. Comprobaciones básicas (para que no falle en silencio)
print("Filas relevantes detectadas:", len(df_relevante))

if len(df_relevante) == 0:
    print("⚠️ No hay desviaciones relevantes con los criterios actuales.")
else:
    # 3. Construir el prompt con la tabla
    prompt = resumen_ejecutivo_prompt(tabla_texto)

    # 4. Llamada a la IA
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "user", "content": prompt}
        ]
    )

    # 5. Imprimir el informe
    print("\n📊 RESUMEN EJECUTIVO\n")
    print(response.choices[0].message.content)

def qa_prompt(tabla, pregunta_usuario):
    return f"""
Eres un controller financiero senior. Responde SOLO usando los datos proporcionados.

Datos disponibles:
- La tabla contiene desviaciones ya calculadas y filtradas como relevantes.
- NO tienes acceso al Excel completo ni a más cuentas.

Reglas:
- No inventes cifras ni causas.
- Si una causa es una hipótesis, indícalo.
- Si faltan datos para responder, dilo y sugiere qué dato faltaría.
- No recalcules nada fuera de la tabla.

Formato:
- Respuesta clara, en español, orientada a dirección.
- Máximo 8 bullets.
- Si procede, incluye una sección final: "Qué revisaría mañana (3 puntos)".

Tabla de desviaciones relevantes:
{tabla}

Pregunta:
{pregunta_usuario}
"""
PREGUNTAS_GUIADAS = {
    "1) Qué revisar primero": "¿Qué partidas debería revisar primero la dirección y por qué? Prioriza impacto y riesgo.",
    "2) Qué explica el resultado": "¿Qué desviaciones explican principalmente el resultado del mes? Máximo 5 puntos.",
    "3) Dónde está el sobrecoste": "¿Dónde se concentra el mayor sobrecoste y qué sugiere esto? Sé prudente.",
    "4) Qué va mejor de lo previsto": "¿Qué partidas van mejor que presupuesto y cuál es su impacto positivo?",
    "5) Banderas rojas": "¿Ves alguna desviación especialmente anómala o preocupante? Explica por qué.",
    "6) Acciones recomendadas": "Propón acciones prudentes a considerar para las principales desviaciones. Indica qué requiere validación.",
    "7) Riesgos": "¿Qué riesgos financieros pueden desprenderse de estas desviaciones? Distingue confirmados vs potenciales.",
    "8) Resumen para CEO": "Resume esto para un CEO en 5 bullets máximos, lenguaje no técnico.",
    "9) Qué seguir el próximo mes": "¿Qué partidas deberían seguirse el próximo mes y por qué?",
    "10) Limitaciones": "¿Qué limitaciones tiene este análisis y qué datos faltan para ser concluyente?"
}
from openai import OpenAI

client = OpenAI()

def preguntar_copiloto(pregunta_texto):
    # Asegura que existe tabla_texto
    global tabla_texto
    if "tabla_texto" not in globals() or not tabla_texto.strip():
        raise ValueError("tabla_texto no existe o está vacío. Asegúrate de ejecutar la celda que lo crea.")

    prompt = qa_prompt(tabla_texto, pregunta_texto)

    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[{"role": "user", "content": prompt}]
    )

    return response.choices[0].message.content
  from ipywidgets import Dropdown, Button, Output
from IPython.display import display

dropdown = Dropdown(
    options=list(PREGUNTAS_GUIADAS.keys()),
    description='Pregunta:',
    layout={'width': '600px'}
)

boton = Button(description="Responder", button_style='primary')
salida = Output()

def on_click(b):
    with salida:
        salida.clear_output()
        try:
            pregunta = PREGUNTAS_GUIADAS[dropdown.value]
            print("Pregunta:", dropdown.value)
            print("-" * 60)
            print("Pensando... (puede tardar 5-15s)")
            print("-" * 60)

            # Llamada a la IA
            respuesta = preguntar_copiloto(pregunta)

            # Mostrar respuesta
            salida.clear_output()
            print("Pregunta:", dropdown.value)
            print("-" * 60)
            print(respuesta)

        except Exception as e:
            # Mostrar el error real (antes estaba oculto)
            print("❌ Error dentro del botón:")
            print(type(e).__name__, ":", str(e))

boton.on_click(on_click)

display(dropdown, boton, salida)

def pregunta_libre(texto):
    return preguntar_copiloto(texto)

# Ejemplo:
# print(pregunta_libre("¿Es preocupante que marketing haya subido tanto?"))
print("Filas relevantes:", len(df_relevante))
display(df_relevante.head(10))
print("\nPreview tabla_texto:\n", tabla_texto[:400])

