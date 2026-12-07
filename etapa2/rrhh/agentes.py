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

import ast
import json
import re
import sys
import time

from groq import APIStatusError, RateLimitError
from langchain.agents import create_agent

from common.agent_utils import evidencias_de_tools, pasos_para_la_app, resultados_de_tools
from common.agent_utils import pasos_con_resultados
from common.config import crear_llm
from common.trazabilidad import registrar, error_publico
from etapa2.rrhh.tools import (buscar_en_manual, consultar_empleados, empleados_en_riesgo,
                               factores_de_renuncia, invocar, probabilidad_empleado,
                               simular_escenario)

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
- Probabilidad y datos de un empleado identificado por número -> probabilidad_empleado.
  No presentes importancia global como contribución individual.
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
- En escenarios, informá población activa, umbral, cantidad antes/después y transiciones
  exactamente como las devuelve la herramienta. No llames "renuncias evitadas" a una
  diferencia de probabilidades esperadas. Distinguí +10% de sueldo bruto de +10 puntos
  de sueldo contra el mercado.
- La importancia por permutación mide aporte predictivo GLOBAL, no contribución al riesgo
  de un empleado. Para una persona, separá sus valores observados de los factores globales.
  Si no hay atribución individual calculada, decilo; no afirmes qué variable explica cuánto
  de su probabilidad. No confundas asociación del modelo con causalidad.
- En políticas, conservá las restricciones de elegibilidad y excepciones que cambien la
  respuesta; citá la sección del manual (por ejemplo, "según la sección 2.1").
  Cada tema requiere evidencia propia: no traslades rutas del portal, plazos ni montos
  de una sección vecina a otra. Si recibís FUENTES PRECONSULTADAS, respondé solo con
  ellas y buscá más únicamente si falta información. No sustituyas datos faltantes
  por una regla plausible.
- Empezá por la conclusión de negocio; evitá prefijos como "RRHH:" y tecnicismos innecesarios."""

# medium: el agente usa tools (con low, gpt-oss arma mal el nombre de la tool; ver DECISIONES.md)
agente_rrhh = create_agent(
    model=crear_llm(esfuerzo="medium"),
    tools=[buscar_en_manual, consultar_empleados, empleados_en_riesgo, factores_de_renuncia,
           probabilidad_empleado, simular_escenario],
    system_prompt=PROMPT_RRHH,
)


def detalle_con_resultados(resultado) -> list[dict]:
    """Como pasos_para_la_app, pero suma lo que devolvió cada tool (recortado), para que en la
    app se vea de dónde salió cada número: los fragmentos del manual, el SQL, el escenario.
    Los resultados se asocian por tool_call_id, no por orden de llegada."""
    return pasos_con_resultados(resultado)


def _ficha_individual(resultado, indice=-1) -> str | None:
    """Evita convertir importancias globales en explicaciones individuales inventadas."""
    mensajes = [contenido for nombre, contenido in resultados_de_tools(resultado)
                if nombre == "probabilidad_empleado"]
    if not mensajes:
        return None
    contenido = mensajes[indice]
    try:
        datos = json.loads(contenido) if isinstance(contenido, str) else contenido
    except (ValueError, TypeError):
        try:
            datos = ast.literal_eval(contenido)
        except (ValueError, SyntaxError, TypeError):
            return "No pude verificar la probabilidad individual con la herramienta."
    if not isinstance(datos, dict):
        return "No pude verificar la probabilidad individual con la herramienta."
    if "error" in datos:
        return datos["error"]
    persona = datos["datos_observados"]
    riesgo = "por encima" if datos["probabilidad_pct"] >= datos["umbral_pct"] else "por debajo"
    return (f"El empleado {datos['id_empleado']} tiene una probabilidad estimada de "
            f"renuncia de **{datos['probabilidad_pct']:g}%**, {riesgo} del umbral "
            f"de {datos['umbral_pct']:g}%.\n\n"
            f"Datos observados: sueldo {persona['sueldo_vs_mercado_pct']:+g}% frente al "
            f"mercado, satisfacción con el clima {persona['satisfaccion_clima']:g}/5, "
            f"{persona['meses_sin_aumento']} meses sin aumento, "
            f"{persona['horas_extra_mes']:g} horas extra por mes y "
            f"{persona['antiguedad_anios']:g} años de antigüedad.\n\n"
            "En el modelo general pesan especialmente " +
            ", ".join(datos["factores_globales"][:3]) +
            ". **No hay una atribución individual calculada** que permita afirmar "
            "cuánto aportó cada factor a esta probabilidad. Es una estimación, "
            "no una certeza ni una explicación causal.")


def _respuesta_escenario(resultado) -> str | None:
    """Conserva población, umbral y transiciones exactas de la simulación."""
    usadas = resultados_de_tools(resultado)
    escenarios = [str(contenido) for nombre, contenido in usadas if nombre == "simular_escenario"]
    if not escenarios:
        return None
    if any(not escenario.startswith("Escenario:") for escenario in escenarios):
        return "No pude verificar la simulación de RRHH con la herramienta."
    escenario = "\n\n".join(escenarios)
    mensajes_factores = [str(contenido) for nombre, contenido in usadas if nombre == "factores_de_renuncia"]
    if not mensajes_factores:
        return escenario
    factores = "\n".join(mensajes_factores).splitlines()
    if not factores or not factores[0].startswith("Modelo:"):
        return escenario
    principales = [linea for linea in factores[1:] if re.match(r"\d+\.", linea)][:5]
    return ("Factores con mayor aporte predictivo global (no efectos causales):\n\n" +
            "\n".join(f"- {linea}" for linea in principales) +
            "\n\nSimulación sobre empleados activos:\n\n" + escenario)


def _respuesta_sql(resultado) -> str | None:
    """No permite que el agente exterior reinterprete cifras del agente SQL."""
    mensajes = [contenido for nombre, contenido in resultados_de_tools(resultado)
                if nombre == "consultar_empleados"]
    if not mensajes:
        return None
    respuestas = []
    for mensaje in mensajes:
        contenido = str(mensaje)
        if "SQL:" not in contenido:
            return "No pude verificar la consulta de empleados con SQL."
        respuestas.append(contenido.split("SQL:", 1)[0].strip())
    return "\n\n".join(respuestas)


def _respuesta_factores(resultado) -> str | None:
    """Resume el ranking global desde la tool, sin inventar aportes locales."""
    usadas = resultados_de_tools(resultado)
    mensajes = [contenido for nombre, contenido in usadas
                if nombre == "factores_de_renuncia"]
    if not mensajes:
        return None
    lineas = "\n".join(str(m) for m in mensajes).splitlines()
    if not lineas or not lineas[0].startswith("Modelo:"):
        return "No pude verificar los factores del modelo de RRHH."
    principales = [linea for linea in lineas[1:] if re.match(r"\d+\.", linea)][:5]
    return ("Factores con mayor aporte predictivo global según el modelo:\n\n" +
            "\n".join(f"- {linea}" for linea in principales) +
            "\n\nLa importancia mide cuánto empeora la predicción al mezclar una variable; "
            "no es una contribución individual ni demuestra causalidad.")


def responder(pregunta: str) -> dict:
    """Punto de entrada del área de RRHH (lo usa el orquestador de la etapa 2).

    Devuelve {"respuesta": str, "detalle": [{"titulo": str, "contenido": str}]}.
    """
    inicio = time.perf_counter()
    try:
        respuesta, resultado = invocar(agente_rrhh, pregunta)
    except (RateLimitError, APIStatusError) as error:
        registrar("especialista_error", agente="rrhh", **error_publico(error))
        # Límite de Groq: mensaje claro en vez de la traza de Python (igual que en la etapa 1)
        return {"respuesta": "Se agotó el cupo de tokens de Groq. Probá de nuevo en unos minutos o "
                             "cambiá el modelo con GROQ_MODELO en el .env (ver CLAUDE.md).",
                "detalle": [{"titulo": "Error de Groq", "contenido": str(error)[:500]}], "estado": "error"}
    segundos = time.perf_counter() - inicio
    detalle = detalle_con_resultados(resultado) + [
        {"titulo": "Tiempo de respuesta (agente de RRHH)", "contenido": f"{segundos:.1f} s"}]
    usadas = resultados_de_tools(resultado)
    nombres = {nombre for nombre, _ in usadas}
    # Conservar cada bloque calculado, no elegir uno descartando los restantes.
    bloques = [_ficha_individual(resultado, i) for i in range(sum(
        nombre == "probabilidad_empleado" for nombre, _ in usadas))]
    bloques += [_respuesta_escenario(resultado), _respuesta_sql(resultado)]
    if "simular_escenario" not in nombres:
        bloques.append(_respuesta_factores(resultado))
    if "buscar_en_manual" in nombres or not any(bloques):
        bloques.append(sin_marcas_de_cita(respuesta))
    texto = "\n\n".join(bloque for bloque in bloques if bloque)
    evidencias = evidencias_de_tools(resultado)
    error = any(e["estado"] == "error" or (e["herramienta"] == "consultar_empleados" and
                    "SQL:" not in str(e["contenido"])) for e in evidencias)
    return {"respuesta": vosear(texto),
            "detalle": detalle, "estado": "error" if error else "ok" if usadas else "pendiente",
            "evidencias": evidencias}


def vosear(texto: str) -> str:
    """Corrige tuteo frecuente en respuestas; no altera cifras ni fuentes."""
    cambios = {"puedes": "podés", "debes": "debés", "tienes": "tenés",
               "necesitas": "necesitás", "presenta": "presentá"}

    def reemplazar(match):
        nuevo = cambios[match.group().lower()]
        return nuevo.capitalize() if match.group()[0].isupper() else nuevo

    return re.sub(r"\b(?:puedes|debes|tienes|necesitas|presenta)\b",
                  reemplazar, texto, flags=re.IGNORECASE)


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
