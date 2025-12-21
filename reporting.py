# reporting.py
from __future__ import annotations

import os
from typing import Optional

import streamlit as st
from openai import OpenAI

from prompts import prompt_resumen_ejecutivo, prompt_qa


def get_client() -> OpenAI:
    key = None
    if "OPENAI_API_KEY" in st.secrets:
        key = st.secrets["OPENAI_API_KEY"]
    if not key:
        key = os.getenv("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("Falta OPENAI_API_KEY en Secrets (Streamlit Cloud) o variable de entorno.")
    return OpenAI(api_key=key)


def generate_report(model: str, tabla_relevantes: str, contexto: str = "") -> str:
    client = get_client()
    prompt = prompt_resumen_ejecutivo(tabla_relevantes, contexto=contexto)
    resp = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.2,
    )
    return resp.choices[0].message.content.strip()


def answer_question(model: str, tabla_relevantes: str, pregunta: str, contexto: str = "") -> str:
    client = get_client()
    prompt = prompt_qa(tabla_relevantes, pregunta, contexto=contexto)
    resp = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.2,
    )
    return resp.choices[0].message.content.strip()

