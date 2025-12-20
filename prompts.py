def informe_ejecutivo_prompt(contexto: str) -> str:
    return f"""
Actúa como un controller financiero senior especializado en pymes.

Objetivo:
Generar un informe ejecutivo profesional para dirección (no técnico), basado solo en los datos aportados.

Reglas:
- No inventes cifras ni causas.
- Si propones una causa, indícala como hipótesis.
- Si faltan datos, especifica exactamente cuáles y para qué sirven.
- Enfócate en decisiones y próximos pasos.

Estructura obligatoria:
1) Resumen ejecutivo (máximo 6 bullets, prioriza por impacto)
2) Principales drivers (Top 3-5 cuentas y por qué importan)
3) Riesgos y recomendaciones (acciones concretas)
4) Datos faltantes / evidencias a solicitar (checklist breve)

Contexto y datos:
{contexto}
""".strip()


def qa_prompt(pregunta: str, contexto: str) -> str:
    return f"""
Actúa como un controller financiero senior. Responde de forma breve y accionable.

Reglas:
- Usa los números del contexto.
- Si no se puede responder con el contexto, dilo y pide el dato exacto.

Pregunta:
{pregunta}

Contexto:
{contexto}
""".strip()



