def prompt_informe_ejecutivo(contexto: dict) -> str:
    """
    Genera el prompt para IA usando SOLO datos. No inventar causas.
    """
    empresa = contexto.get("empresa", "la empresa")
    periodo = contexto.get("periodo", "el periodo analizado")
    top = contexto.get("top_desviaciones_texto", "")
    alertas = contexto.get("alertas_texto", "")
    resumen_kpis = contexto.get("kpis_texto", "")
    data_quality = contexto.get("data_quality_texto", "")

    prompt = f"""
Actúa como un controller financiero senior especializado en pymes.

Objetivo:
Redactar un informe ejecutivo breve y profesional para dirección sobre desviaciones presupuestarias de {empresa} en {periodo}.

Restricciones (muy importante):
- No inventes causas ni cifras.
- Si una causa es una hipótesis, indícalo explícitamente como "hipótesis".
- Si faltan datos para explicar una desviación, dilo y propón qué dato/documento revisar.
- Mantén lenguaje claro, no excesivamente técnico.

Formato de salida (obligatorio):
1) Resumen ejecutivo (máximo 6 bullets, claros y directos).
2) Top desviaciones (máximo 8 bullets, cada uno con: cuenta, desviación € y %, lectura rápida).
3) Alertas (máximo 6 bullets): recurrencia, concentración 80/20, riesgos de caja si aplica.
4) Acciones recomendadas (máximo 8 bullets) con enfoque práctico: qué revisar, con quién, qué decisión puede derivarse.
5) Preguntas clave para cerrar el análisis (5 preguntas).

Contexto y KPIs:
{resumen_kpis}

Calidad y limitaciones de datos:
{data_quality}

Top desviaciones detectadas:
{top}

Alertas / patrones:
{alertas}
""".strip()

    return prompt






