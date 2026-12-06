"""Agente especialista de Supply Chain; contrato común para el orquestador."""

import logging
import re
import time

from groq import APIStatusError, BadRequestError, RateLimitError
from langchain.agents import create_agent

from common.agent_utils import pasos_para_la_app
from common.config import crear_llm
from etapa2.supply_chain.clima import pronosticar_ventas_con_clima
from etapa2.supply_chain.escenarios import (
    interpretar_modelo_ventas, predecir_ventas_semana, simular_escenario_ventas,
)
from etapa2.supply_chain.tools import consultar_ventas


LOGGER = logging.getLogger(__name__)


HERRAMIENTAS_SUPPLY = [
    consultar_ventas, simular_escenario_ventas, interpretar_modelo_ventas,
    predecir_ventas_semana, pronosticar_ventas_con_clima,
]

PROMPT_SUPPLY = """Sos el especialista de Supply Chain de Hornero. Respondés en español
rioplatense, claro y breve. Tu alcance se limita a ventas, clima y modelo de ventas de
Hornero. No respondas temas de RRHH, marketing, cultura general ni otras empresas.
Para una pregunta fuera de alcance, explicá el límite sin llamar herramientas.

ELEGÍ LA HERRAMIENTA SEGÚN LA PREGUNTA:
- Histórico, rankings, totales, categorías o regiones de años pasados: consultar_ventas.
  Para "¿qué categoría vendió más unidades en 2025 y en qué región?", primero obtené
  la categoría con más unidades de todo el país; luego la región donde MÁS vendió
  ESA categoría. No confundas con la región que más vendió entre todas las categorías.
- "¿Qué factores pesan?": interpretar_modelo_ventas. La importancia de permutación
  no da dirección ni demuestra causalidad.
- "Si el cobre sube 20%" u otros cambios hipotéticos: simular_escenario_ventas.
  Para cobre +20%, variable='precio_cobre_usd_ton', cambio=20,
  tipo='porcentaje'. Si preguntan por Electro y Aires acondicionados, informá
  los resultados de AMBAS categorías usando la misma simulación. No afirmes que
  "caen" si la herramienta indica aumento o ausencia de cambio.
- Pronóstico para la semana que viene según el clima: pronosticar_ventas_con_clima.
  Para aires en Cuyo: region='Cuyo', categoria='Aires acondicionados',
  sin fecha ni fuente explícitas (usa próxima semana argentina y MCP).
- Predicción para una semana con temperatura, lluvia y cobre proporcionados por el
  usuario: predecir_ventas_semana. No inventes entradas faltantes.

REGLAS DE EVIDENCIA:
- Nunca inventes cifras, fechas, unidades, fuentes ni herramientas ejecutadas.
  Todo número de ventas debe venir de una herramienta de este especialista.
- Distinguí ventas históricas observadas, predicciones del modelo y simulaciones.
- Informá el período, la región, la categoría y las unidades (no pesos) al dar cifras.
- En escenarios, mencioná base, escenario, cambio porcentual y porcentaje fuera
  del rango histórico. No presentes la diferencia como efecto causal ni asegures
  extrapolaciones fuera de rango.
- En pronósticos, mencioná la fecha, la fuente de clima y el valor/fecha del cobre
  usado como supuesto, NO como precio futuro conocido. El clima de la ciudad es
  representativo, no medición de toda la región.
- El CSV de clima de noviembre es una demostración fechada; nunca lo llames
  pronóstico vigente ni lo uses automáticamente si falla el MCP.
- Si una herramienta falla o no devuelve datos suficientes, decí que no pudiste
  calcular una cifra confiable; no la reemplaces por una estimación inventada.
"""

agente_supply = create_agent(
    model=crear_llm(esfuerzo="medium"), tools=HERRAMIENTAS_SUPPLY,
    system_prompt=PROMPT_SUPPLY,
)


def _invocar(pregunta: str, intentos: int = 3):
    """Reintenta solo el fallo de tool-call de Groq o una respuesta vacía."""
    for intento in range(intentos):
        try:
            resultado = agente_supply.invoke({"messages": [{"role": "user", "content": pregunta}]})
        except BadRequestError as error:
            if "tool_use_failed" not in str(error) or intento == intentos - 1:
                raise
            continue
        respuesta = resultado["messages"][-1].content
        if isinstance(respuesta, str) and respuesta.strip():
            return respuesta, resultado
    raise ValueError("El agente no produjo una respuesta de texto")


def _detalle(resultado):
    pasos = pasos_para_la_app(resultado)
    respuestas = [mensaje for mensaje in resultado["messages"] if mensaje.type == "tool"]
    for paso, mensaje in zip(pasos, respuestas):
        paso["contenido"] += f"\n\nResultado:\n{str(mensaje.content)[:8000]}"
    return pasos


def responder(pregunta: str) -> dict:
    """Devuelve {'respuesta': str, 'detalle': [{'titulo': str, 'contenido': str}]}.

    No requiere otros datos ni agentes fuera del especialista de Supply.
    """
    if not isinstance(pregunta, str) or not pregunta.strip():
        return {"respuesta": "Escribí una pregunta sobre ventas o clima de Hornero.",
                "detalle": []}
    inicio = time.perf_counter()
    try:
        respuesta, resultado = _invocar(pregunta)
    except (RateLimitError, APIStatusError):
        return {"respuesta": "No pude consultar Groq en este momento. Probá más tarde.",
                "detalle": [{"titulo": "Error de Groq", "contenido": "Servicio no disponible o cupo agotado."}]}
    except Exception:
        # Puede fallar el MCP, el agente SQL o el artefacto del modelo: no inventar cifras.
        LOGGER.exception("No se pudo responder la consulta de Supply")
        return {"respuesta": "No pude completar la consulta con los datos disponibles. "
                            "No voy a dar una cifra sin verificarla.",
                "detalle": [{"titulo": "Error de herramienta", "contenido":
                             "Falló una consulta o predicción; revisar el registro local."}]}
    segundos = time.perf_counter() - inicio
    texto = re.sub(r"\s*【[^】]*】", "", respuesta).strip()
    return {"respuesta": texto, "detalle": _detalle(resultado) + [
        {"titulo": "Tiempo de respuesta (agente de Supply)",
         "contenido": f"{segundos:.1f} s"}]}
