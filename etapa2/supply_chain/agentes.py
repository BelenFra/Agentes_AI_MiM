"""Agente especialista de Supply Chain; contrato común para el orquestador."""

import logging
import ast
import json
import re
import time
from types import SimpleNamespace

from groq import APIStatusError, BadRequestError, RateLimitError
from langchain.agents import create_agent

from common.agent_utils import pasos_para_la_app, resultados_de_tools
from common.config import crear_llm
from etapa2.supply_chain.clima import pronosticar_ventas_con_clima
from etapa2.supply_chain.escenarios import (
    interpretar_modelo_ventas, predecir_ventas_semana, simular_escenario_ventas,
)
from etapa2.supply_chain.tools import CATEGORIAS_VENTAS, consultar_ventas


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


def _invocar(pregunta: str, intentos: int = 2):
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


def _datos_tool(resultado, nombre):
    """Lee el resultado estructurado de una tool; no acepta texto libre como dato."""
    for nombre_tool, contenido in reversed(resultados_de_tools(resultado)):
        if nombre_tool != nombre:
            continue
        if isinstance(contenido, dict):
            datos = contenido
        else:
            try:
                datos = json.loads(contenido)
            except (ValueError, TypeError):
                try:
                    datos = ast.literal_eval(contenido)
                except (ValueError, SyntaxError, TypeError):
                    return None
        return datos if isinstance(datos, dict) else None
    return None


def _resumen_escenario(resultado):
    """Presenta la salida calculada de la tool sin reinterpretar rangos con el LLM."""
    resultados = []
    for nombre, contenido in resultados_de_tools(resultado):
        if nombre != "simular_escenario_ventas":
            continue
        try:
            datos_tool = json.loads(contenido) if isinstance(contenido, str) else contenido
        except (ValueError, TypeError):
            try:
                datos_tool = ast.literal_eval(contenido)
            except (ValueError, SyntaxError, TypeError):
                return None
        if not isinstance(datos_tool, dict) or not isinstance(datos_tool.get("categorias"), dict):
            return None
        resultados.append(datos_tool)
    if not resultados:
        return None
    datos = dict(resultados[0])
    datos["categorias"] = dict(resultados[0]["categorias"])
    for otro in resultados[1:]:
        if any(otro.get(clave) != datos.get(clave) for clave in
               ("variable", "cambio", "tipo", "periodo", "semanas", "rango_historico")):
            return None
        repetidas = datos["categorias"].keys() & otro["categorias"].keys()
        if any(datos["categorias"][categoria] != otro["categorias"][categoria]
               for categoria in repetidas):
            return None
        if not repetidas:
            datos["filas"] += otro["filas"]
            datos["filas_fuera_de_rango"] += otro["filas_fuera_de_rango"]
        datos["categorias"].update(otro["categorias"])
    datos["porcentaje_fuera_de_rango"] = round(
        100 * datos["filas_fuera_de_rango"] / datos["filas"], 1) if datos["filas"] else 0
    if datos and isinstance(datos.get("categorias"), dict):
        lineas = [f"Simulación de {datos['variable']} ({datos['cambio']:+g} "
                  f"{'%' if datos['tipo'] == 'porcentaje' else 'puntos'}), "
                  f"sobre {datos['semanas']} semanas de {datos['periodo']}.", "",
                  "| Categoría | Base predicha (unidades) | Escenario (unidades) | Diferencia | Cambio |",
                  "|---|---:|---:|---:|---:|"]
        for nombre, cifras in datos["categorias"].items():
            lineas.append(f"| {nombre} | {cifras['unidades_base']:,.0f} | "
                          f"{cifras['unidades_escenario']:,.0f} | "
                          f"{cifras['diferencia_unidades']:+,.0f} | "
                          f"{cifras['cambio_pct']:+.2f}% |")
        lineas += ["", "Se cambiaron solo los valores de la variable del escenario; "
                   "clima, región, categoría y demás variables se mantuvieron constantes. "
                   "Es una comparación de predicciones, no un efecto causal.",
                   f"{datos['filas_fuera_de_rango']} de {datos['filas']} observaciones "
                   f"({datos['porcentaje_fuera_de_rango']:g}%) quedan fuera del rango histórico "
                   f"{datos['rango_historico'][0]:g}–{datos['rango_historico'][1]:g}; "
                   "esas extrapolaciones son inciertas." if datos["filas_fuera_de_rango"] else
                   "Ninguna observación queda fuera del rango histórico de la variable simulada."]
        return "\n".join(lineas)
    return None


def _resumen_pronostico(resultado):
    """Muestra fecha, clima, cobre y predicción directamente desde la tool MCP."""
    datos = _datos_tool(resultado, "pronosticar_ventas_con_clima")
    if not datos or not isinstance(datos.get("clima"), dict) or not isinstance(
            datos.get("supuesto_cobre"), dict):
        return None
    clima, cobre = datos["clima"], datos["supuesto_cobre"]
    return (f"Para {datos['categoria']} en {datos['region']}, se estiman "
            f"**{datos['unidades_predichas']:,.0f} unidades** entre el "
            f"{datos['semana']} y el {datos['fin_semana']}.\n\n"
            f"El pronóstico meteorológico de {clima['ciudad']} "
            f"({clima['fuente']}) indica {clima['temperatura_media_c']:g} °C de media y "
            f"{clima['lluvia_mm']:g} mm de lluvia para la semana. "
            f"Para el cobre se supuso el último precio observado: "
            f"{cobre['precio_usd_ton']:,.0f} USD/ton del {cobre['fecha_ultimo_dato']}; "
            "no es un pronóstico del cobre. La ciudad representa a la región y la "
            "estimación de ventas no es una garantía.")


def _resumen_prediccion(resultado):
    """La predicción puntual conserva las entradas y la salida real del modelo."""
    datos = _datos_tool(resultado, "predecir_ventas_semana")
    if not datos or "unidades_predichas" not in datos:
        return None
    texto = (f"Para la semana del {datos['semana']}, en {datos['region']} y para "
             f"{datos['categoria']}, el modelo estima "
             f"**{datos['unidades_predichas']:,.0f} unidades**. Es una predicción, "
             "no una venta observada ni una garantía.")
    if datos.get("variables_fuera_de_rango"):
        texto += " Algunas variables están fuera del rango histórico: " + ", ".join(
            datos["variables_fuera_de_rango"]) + ". La estimación es más incierta."
    return texto


def _resumen_interpretacion(resultado):
    """La importancia predictiva no se convierte en efectos causales."""
    datos = _datos_tool(resultado, "interpretar_modelo_ventas")
    if not datos or not isinstance(datos.get("importancia_permutacion_aumento_mae"), dict):
        return None
    ranking = sorted(datos["importancia_permutacion_aumento_mae"].items(),
                     key=lambda item: item[1], reverse=True)[:5]
    return (f"El modelo de ventas ({datos['modelo']}) obtuvo un error medio absoluto de "
            f"{datos['test_2026']['mae']:,.1f} unidades en el test de 2026. "
            "Variables con mayor aporte predictivo global: " +
            ", ".join(nombre for nombre, _ in ranking) + ". " +
            datos["lectura"] + " " + datos["limite"])


def _respuesta_sql(resultado):
    """La respuesta histórica proviene del agente SQL; la consulta queda en detalle."""
    mensajes = [contenido for nombre, contenido in resultados_de_tools(resultado)
                if nombre == "consultar_ventas"]
    if not mensajes:
        return None
    contenido = str(mensajes[-1])
    if "SQL:" not in contenido:
        return "No pude verificar la consulta histórica con SQL."
    return contenido.split("SQL:", 1)[0].strip() or "No pude verificar el resultado de SQL."


def _handoff_categoria(texto: str) -> dict | None:
    """Solo una etiqueta de categoría, nunca cifras ni la respuesta SQL completa."""
    encontradas = [categoria for categoria in CATEGORIAS_VENTAS if re.search(
        rf"(?<!\w){re.escape(categoria)}(?!\w)", texto, flags=re.IGNORECASE)]
    return {"categoria": encontradas[0]} if len(encontradas) == 1 else None


def _cambio_cobre_explicito(pregunta: str) -> float | None:
    """Reconoce un cambio porcentual inequívoco; no adivina escenarios ambiguos."""
    match = re.search(r"\bcobre\b.{0,55}?\b"
                      r"(sube|aumenta|incrementa|baja|cae|disminuye)\s+"
                      r"(\d+(?:[.,]\d+)?)\s*%", pregunta.casefold())
    if not match:
        return None
    cambio = float(match.group(2).replace(",", "."))
    return -cambio if match.group(1) in {"baja", "cae", "disminuye"} else cambio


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
    texto = re.sub(r"\s*【[^】]*】", "", respuesta).strip()
    herramientas_usadas = {nombre for nombre, _ in resultados_de_tools(resultado)}
    detalle_fallback = []
    if not herramientas_usadas and (cambio_cobre := _cambio_cobre_explicito(pregunta)) is not None:
        try:
            datos = simular_escenario_ventas.invoke({
                "variable": "precio_cobre_usd_ton", "cambio": cambio_cobre,
                "tipo": "porcentaje"})
            resultado = {"messages": [*resultado["messages"], SimpleNamespace(
                type="tool", name="simular_escenario_ventas", content=json.dumps(datos))]}
            herramientas_usadas = {"simular_escenario_ventas"}
            detalle_fallback = [{"titulo": "Tool llamada por el código: simular_escenario_ventas",
                                 "contenido": str(datos)[:8000]}]
        except Exception:
            LOGGER.exception("Falló la simulación obligatoria de cobre")
            texto = "No pude verificar la simulación de cobre con el modelo."
            detalle_fallback = [{"titulo": "Error de herramienta", "contenido":
                                 "Falló la simulación de cobre; revisar el registro local."}]
    if "simular_escenario_ventas" in herramientas_usadas:
        texto = _resumen_escenario(resultado) or "No pude verificar el resultado de la simulación."
    elif "pronosticar_ventas_con_clima" in herramientas_usadas:
        texto = _resumen_pronostico(resultado) or "No pude verificar el pronóstico meteorológico."
    elif "consultar_ventas" in herramientas_usadas:
        texto = _respuesta_sql(resultado)
    elif "predecir_ventas_semana" in herramientas_usadas:
        texto = _resumen_prediccion(resultado) or "No pude verificar la predicción del modelo."
    elif "interpretar_modelo_ventas" in herramientas_usadas:
        texto = (_resumen_interpretacion(resultado)
                 or "No pude verificar la interpretación del modelo.")
    elif not herramientas_usadas and re.search(r"\d", texto):
        texto = "No pude verificar esas cifras con las herramientas de Supply Chain."
    salida = {"respuesta": texto, "detalle": _detalle(resultado) + detalle_fallback + [
        {"titulo": "Tiempo de respuesta (agente de Supply)",
         "contenido": f"{time.perf_counter() - inicio:.1f} s"}]}
    if "consultar_ventas" in herramientas_usadas and isinstance(texto, str):
        salida["dato_para_marketing"] = _handoff_categoria(texto)
    return salida
