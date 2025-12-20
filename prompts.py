def resumen_ejecutivo_prompt(tabla: str, contexto_extra: str = "") -> str:
    return f"""
Actúa como un controller financiero senior especializado en pymes.

Objetivo:
Explicar a dirección las desviaciones presupuestarias más relevantes del periodo.

Contexto:
Se te proporciona una tabla con desviaciones YA calculadas y seleccionadas como relevantes.
{("Contexto adicional aportado por el usuario:\n" + contexto_extra) if contexto_extra else ""}

Reglas estrictas:
- No inventes cifras ni causas.
- Si propones una causa, debe etiquetarse como HIPÓTESIS.
- Si faltan datos para concluir, dilo explícitamente (DATO INSUFICIENTE).
- Usa lenguaje no técnico y orientado a decisiones.

Formato:
Devuelve un resumen ejecutivo en máximo 6 bullets.
Cada bullet debe comenzar con:
- HECHO:
- HIPÓTESIS:
- DATO INSUFICIENTE:
y, si aplica, incluye una acción sugerida tipo “Siguiente paso: ...”.

Datos:
{tabla}
""".strip()


def preguntas_recomendadas_prompt(tabla: str) -> str:
    return f"""
Eres un controller financiero. Con la tabla de desviaciones relevantes, genera:
1) 8 preguntas concretas para investigar causas (sin inventar).
2) 5 acciones recomendadas de control / seguimiento.
No uses jerga. Responde en lista numerada.

Tabla:
{tabla}
""".strip()
