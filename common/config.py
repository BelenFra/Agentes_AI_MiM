"""
config.py: configuración compartida por todas las áreas (marketing, rrhh, supply_chain).

- Carga el .env de la raíz del repo (GROQ_API_KEY).
- Define dónde están los datos.
- Crea el LLM siempre con la misma configuración.

Uso:
    from common.config import RUTA_DATOS, crear_llm
    llm = crear_llm()
"""

import os
from pathlib import Path

from dotenv import load_dotenv
from langchain_groq import ChatGroq

# Raíz del repo (common/ está un nivel abajo)
RAIZ = Path(__file__).parent.parent
load_dotenv(RAIZ / ".env")

# Carpeta con los datos del TP (datos/etapa1 y datos/etapa2). Solo lectura.
RUTA_DATOS = RAIZ / "datos"

# Modelo por defecto. Si se agota el cupo diario de Groq, se puede cambiar SIN tocar el código
# agregando al .env la línea GROQ_MODELO=openai/gpt-oss-120b (Groq cuenta el cupo por modelo).
# Usar solo modelos gpt-oss: reasoning_effort no existe en los demás.
MODELO = os.getenv("GROQ_MODELO", "openai/gpt-oss-20b")


def crear_llm(esfuerzo: str = "low", temperatura: float = 0.0) -> ChatGroq:
    # esfuerzo = reasoning_effort de gpt-oss-20b ("low", "medium" o "high").
    # "low" (por defecto): gasta menos tokens y evita que el modelo razone hasta agotar la salida.
    # "medium": más lento, pero con prompts largos y varias tools "low" a veces arma mal el nombre
    # de la tool (error 400 "tool_use_failed" de Groq). Lo usan los agentes de marketing.
    # max_tokens=4096: el razonamiento cuenta como salida. Con el límite por defecto (2048), "medium"
    # a veces gasta todo razonando y devuelve una respuesta vacía. No subirlo más: el plan gratis de
    # Groq permite 8000 tokens por minuto y cuenta prompt + max_tokens en cada pedido.
    # temperatura: 0 por defecto; el estratega usa 0,2 y el redactor 0,5 (ver etapa1/agentes.py).
    return ChatGroq(api_key=os.getenv("GROQ_API_KEY"), model=MODELO, temperature=temperatura,
                    # max_retries=5: ante un 429 por tokens por minuto, la librería espera y
                    # reintenta. Con 1, las consultas de la etapa 1 (5 a 7 llamadas seguidas)
                    # cortaban con error (probado el 2026-12-06). Un 429 por cupo diario no se
                    # arregla esperando: ese error se muestra igual, solo tarda un poco más.
                    # Los scripts de medición de tests/ apagan los reintentos por su cuenta.
                    max_retries=5, request_timeout=60,
                    reasoning_effort=esfuerzo, max_tokens=4096)
