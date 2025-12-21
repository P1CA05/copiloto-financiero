from __future__ import annotations

from typing import Dict, Optional


def resumen_ejecutivo_prompt(tabla: str, contexto: Optional[Dict] = None) -> str:
    """
    tabla: texto tabular con columnas Cuenta, Presupuesto, Real, Var€, Var%, Impacto (idealmente).
    contexto: dict opcional con info (periodo, moneda, criterios, ratios).
    """
    contexto = contexto or {}

    criterios = contexto.get("criterios", {})
    ratios_md = contexto.get("ratios_md", "")

    prompt = f"""
Actúa como un controller financiero senior especializado en pymes.

Objetivo:
Explicar a dirección las desviaciones presupuestarias más relevantes del mes de forma ejecutiva y accionable.

Reglas estrictas:
- No inventes cifras.
- No inventes causas como si fueran hechos: si propones una causa, debe quedar como hipótesis ("posible", "podría", "a validar").
- Si faltan datos para concluir, dilo explícitamente.
- No uses lenguaje excesivamente técnico.

Contexto disponible:
- Criterios de relevancia: {criterios}
- Ratios/KPIs (si existen): 
{ratios_md}

Datos (desviaciones relevantes):
{tabla}

Formato de salida (obligatorio):
1) Título corto (1 línea)
2) Máximo 6 bullets con:
   - Qué ha pasado (con cifra)
   - Qué implica (impacto operativo o financiero)
   - Qué revisar / siguiente paso (acción concreta)
3) Cierra con "Datos adicionales recomendados" (máx 3 puntos) indicando qué documento/variable pedirías para confirmar hipótesis.
"""
    return prompt.strip()


def qa_prompt(pregunta: str, tabla: str, contexto: Optional[Dict] = None) -> str:
    contexto = contexto or {}
    criterios = contexto.get("criterios", {})
    ratios_md = contexto.get("ratios_md", "")

    prompt = f"""
Eres un controller financiero senior. Responde con claridad y concisión.

Reglas:
- No inventes cifras ni hechos.
- Si no se puede responder con la información dada, di qué falta.
- Si das causas, deben ser hipótesis.

Criterios: {criterios}
Ratios/KPIs (si existen):
{ratios_md}

Tabla de desviaciones relevantes:
{tabla}

Pregunta del usuario:
{pregunta}

Formato:
- Respuesta en 5-10 líneas
- Luego: "Para confirmarlo, revisaría:" con 2-4 puntos.
"""
    return prompt.strip()






