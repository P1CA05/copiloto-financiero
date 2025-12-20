# prompts.py
from __future__ import annotations


def resumen_ejecutivo_prompt(tabla: str) -> str:
    return f"""
Actúa como un controller financiero senior especializado en pymes.

Objetivo:
Explicar a dirección las desviaciones presupuestarias más relevantes del mes, de forma clara y accionable.

Contexto:
Se te proporciona una tabla con desviaciones ya calculadas y seleccionadas como relevantes.

Reglas críticas:
- No inventes cifras: usa solo los datos de la tabla.
- No inventes causas. Si propones una causa, debe marcarse explícitamente como hipótesis.
- Si faltan datos para concluir, dilo explícitamente.
- Mantén un lenguaje no técnico, orientado a dirección.

Formato:
Devuelve un resumen ejecutivo en máximo 5 bullets.
Cada bullet debe incluir:
(1) qué pasó (con cifra),
(2) por qué importa (impacto),
(3) qué revisar (próximo paso).

Tabla:
{tabla}
""".strip()


def qa_prompt(tabla: str, pregunta: str) -> str:
    return f"""
Actúa como un controller financiero senior.

Reglas:
- No inventes datos ni causas.
- Si planteas una explicación, márcala como HIPÓTESIS.
- Responde en 6-10 líneas máximo, tono profesional y directo.
- Si falta información, indica qué dato faltaría para confirmarlo.

Tabla (desviaciones relevantes):
{tabla}

Pregunta del usuario:
{pregunta}
""".strip()




