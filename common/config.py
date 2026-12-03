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

MODELO = "openai/gpt-oss-20b"


def crear_llm() -> ChatGroq:
    # reasoning_effort="low": con el valor por defecto, gpt-oss-20b a veces razona hasta agotar los
    # tokens de salida y devuelve una respuesta vacía. Además gasta muchos menos tokens.
    return ChatGroq(api_key=os.getenv("GROQ_API_KEY"), model=MODELO, temperature=0.0,
                    max_retries=5, reasoning_effort="low")
