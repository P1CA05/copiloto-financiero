def resumen_ejecutivo_prompt(tabla: str) -> str:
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
- Sé claro, directo y orientado a acción.

Formato:
Devuelve un resumen ejecutivo con un título y máximo 5 bullets claros, lenguaje no técnico.
Incluye, si aplica, 1-2 acciones recomendadas y qué dato falta para confirmar hipótesis.

Datos (tabla):
{tabla}
""".strip()


def respuesta_pregunta_prompt(pregunta: str, tabla: str) -> str:
    return f"""
Actúa como un controller financiero senior especializado en pymes.

Dispones de una tabla con desviaciones presupuestarias relevantes (ya filtradas).
Responde a la pregunta con rigor y sin inventar datos.

Reglas:
- Si la tabla no permite responder, dilo y pide el dato exacto que falta.
- Si propones una causa, márcala como hipótesis.
- Usa cifras concretas de la tabla cuando puedas.
- Respuesta breve y útil para dirección.

Pregunta:
{pregunta}

Tabla:
{tabla}
""".strip()


