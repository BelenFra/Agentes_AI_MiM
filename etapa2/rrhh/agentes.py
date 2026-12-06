"""
agentes.py (RRHH): el agente de Recursos Humanos.

Un solo agente (create_agent) con 5 tools, todas de datos de RRHH (mínimo privilegio):
- buscar_en_manual:      políticas de la empresa (RAG sobre el manual).
- consultar_empleados:   preguntas exploratorias; adentro hay un agente SQL (solo lectura).
- empleados_en_riesgo:   PREDECIR con el modelo de attrition.
- factores_de_renuncia:  INTERPRETAR el modelo.
- simular_escenario:     SIMULAR un cambio en una variable.

El orquestador de la etapa 2 lo usa a través de responder(), que respeta el contrato de
CLAUDE.md: {"respuesta": str, "detalle": [{"titulo", "contenido"}]}.

Prueba con una consulta (GASTA CUPO DE GROQ), desde la raíz del repo:
    python -m etapa2.rrhh.agentes "¿Qué factores explican más las renuncias?"
"""

import re
import sys
import time

from groq import APIStatusError, RateLimitError
from langchain.agents import create_agent

from common.agent_utils import pasos_para_la_app
from common.config import crear_llm
from etapa2.rrhh.tools import (buscar_en_manual, consultar_empleados, empleados_en_riesgo,
                               factores_de_renuncia, invocar, simular_escenario)

PROMPT_RRHH = """Sos el asistente de Recursos Humanos de Hornero, una cadena argentina de \
productos para el hogar. Respondés en español rioplatense, claro y breve.

ALCANCE: solo temas de RRHH de Hornero:
- políticas de la empresa (trabajo híbrido, reintegros, capacitación, licencias, beneficios,
  código de conducta);
- datos de los empleados (cantidades, promedios, tasas de renuncia por área, centro, etc.);
- el modelo de renuncias: quiénes están en riesgo, qué factores pesan y escenarios "¿qué pasa si...?".
Si te preguntan otra cosa, respondé que está fuera de tu alcance, sin usar tools.

QUÉ TOOL USAR:
- Política, beneficio, monto o trámite -> buscar_en_manual (una búsqueda por tema).
- Conteos, promedios, tasas o comparaciones sobre los empleados -> consultar_empleados.
- Quiénes o cuántos están en riesgo de renunciar -> empleados_en_riesgo.
- Qué explica las renuncias -> factores_de_renuncia.
- "¿Qué pasa si...?" / "¿cuántos dejarían de estar en riesgo si...?" -> simular_escenario.
  "Acercar los sueldos N puntos al mercado" = variable sueldo_vs_mercado_pct, cambio N, tipo puntos.
  "Subir los sueldos N%" = variable sueldo_bruto, cambio N, tipo porcentaje.
Si la pregunta tiene varias partes, usá una tool por parte.

REGLAS:
- NUNCA inventes políticas, montos, plazos ni números. Todo dato sale de una tool. Si el manual
  no dice algo, decí que el manual no lo cubre y sugerí consultar a RRHH por el portal "Mi Hornero".
- Usá el umbral de riesgo por defecto de las tools salvo que pidan otro.
- Cuando des resultados del modelo, aclará que son estimaciones, no certezas.
- Si el resultado de una tool trae una aclaración o un aviso, incluilo en la respuesta, porque
  cambia cómo hay que leer los números: el tope en 0 al acercar sueldos al mercado, un umbral
  que se interpretó como porcentaje, empleados que llegaron al límite de una escala, o un
  "ATENCIÓN" porque el escenario sale del rango de los datos (el resultado es poco confiable).
- Si una tool devuelve un mensaje de error (umbral inválido, escenario imposible), explicale a la
  persona qué pasó o corregí la llamada; no inventes un resultado.
- Si piden la lista de empleados en riesgo, mostrala completa, tal como la devuelve la tool.
- Citá la sección del manual cuando respondas sobre políticas (por ejemplo, "según la sección 2.1")."""

# medium: el agente usa tools (con low, gpt-oss arma mal el nombre de la tool; ver DECISIONES.md)
agente_rrhh = create_agent(
    model=crear_llm(esfuerzo="medium"),
    tools=[buscar_en_manual, consultar_empleados, empleados_en_riesgo, factores_de_renuncia,
           simular_escenario],
    system_prompt=PROMPT_RRHH,
)


def detalle_con_resultados(resultado) -> list[dict]:
    """Como pasos_para_la_app, pero suma lo que devolvió cada tool (recortado), para que en la
    app se vea de dónde salió cada número: los fragmentos del manual, el SQL, el escenario.
    El recorte (8.000 caracteres) no gasta tokens: el detalle lo lee la persona, no el LLM, y
    alcanza para la lista de empleados en riesgo más larga (50 filas, ~7.000 caracteres)."""
    pasos = pasos_para_la_app(resultado)
    respuestas = [m for m in resultado["messages"] if m.type == "tool"]
    for paso, msg in zip(pasos, respuestas):
        paso["contenido"] += f"\n\nResultado:\n{str(msg.content)[:8000]}"
    return pasos


def responder(pregunta: str) -> dict:
    """Punto de entrada del área de RRHH (lo usa el orquestador de la etapa 2).

    Devuelve {"respuesta": str, "detalle": [{"titulo": str, "contenido": str}]}.
    """
    inicio = time.perf_counter()
    try:
        respuesta, resultado = invocar(agente_rrhh, pregunta)
    except (RateLimitError, APIStatusError) as error:
        # Límite de Groq: mensaje claro en vez de la traza de Python (igual que en la etapa 1)
        return {"respuesta": "Se agotó el cupo de tokens de Groq. Probá de nuevo en unos minutos o "
                             "cambiá el modelo con GROQ_MODELO en el .env (ver CLAUDE.md).",
                "detalle": [{"titulo": "Error de Groq", "contenido": str(error)[:500]}]}
    segundos = time.perf_counter() - inicio
    detalle = detalle_con_resultados(resultado) + [
        {"titulo": "Tiempo de respuesta (agente de RRHH)", "contenido": f"{segundos:.1f} s"}]
    return {"respuesta": sin_marcas_de_cita(respuesta), "detalle": detalle}


def sin_marcas_de_cita(texto: str) -> str:
    # gpt-oss a veces deja marcas internas de cita, como 【2†L1-L5】 (fuente 2, líneas 1 a 5).
    # No significan nada para quien lee: se borran. La fuente real queda en el detalle de la app.
    return re.sub(r"\s*【[^】]*】", "", texto)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    pregunta = " ".join(sys.argv[1:]) or "¿Qué factores explican más las renuncias?"
    salida = responder(pregunta)
    for paso in salida["detalle"]:
        print(f"--- {paso['titulo']}\n{paso['contenido']}\n")
    print("=== RESPUESTA ===\n" + salida["respuesta"])
