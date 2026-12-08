"""Agente especialista de Supply Chain; contrato común para el orquestador."""

import logging
import ast
import json
import re
import time

from groq import APIStatusError, BadRequestError, RateLimitError
from langchain.agents import create_agent

from common.agent_utils import evidencias_de_tools, pasos_para_la_app, resultados_de_tools
from common.agent_utils import pasos_con_resultados
from common.config import crear_llm
from common.trazabilidad import invocar_observado, registrar, error_publico
from etapa2.supply_chain.clima import pronosticar_ventas_con_clima
from etapa2.supply_chain.escenarios import (
    interpretar_modelo_ventas, predecir_ventas_semana, simular_escenario_ventas,
)
from etapa2.supply_chain.tools import (CATEGORIAS_VENTAS, PREGUNTA_ORIGINAL, consultar_ventas,
                                       pregunta_del_usuario)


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
  En consultas dependientes, obtené primero la entidad ganadora y después su desglose;
  no confundas el desglose de esa entidad con un ranking del universo completo.
- "¿Qué factores pesan?": interpretar_modelo_ventas. La importancia de permutación
  no da dirección ni demuestra causalidad; el sentido por categoría está en
  sensibilidad_por_categoria (cambio % si la variable sube un desvío).
- Cambios hipotéticos: simular_escenario_ventas, identificando variable, magnitud,
  unidad y filtros del pedido. Informá TODAS las categorías solicitadas. No afirmes que
  "caen" si la herramienta indica aumento o ausencia de cambio.
- Pronóstico para la semana que viene según el clima: pronosticar_ventas_con_clima.
  Usá región y categoría del pedido; sin fecha ni fuente explícitas para próxima semana.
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
- Una simulación inequívoca requiere ejecutar la herramienta aunque sea un seguimiento
  breve. Si faltan entradas esenciales, preguntá cuáles faltan; no describas una simulación
  como ejecutada sin haberla llamado. Las referencias de una tarea sirven para resolver
  el pedido, no para cambiar filtros o reusar resultados bajo parámetros diferentes.
"""

agente_supply = create_agent(
    model=crear_llm(esfuerzo="medium"), tools=HERRAMIENTAS_SUPPLY,
    system_prompt=PROMPT_SUPPLY,
)


def _invocar(pregunta: str, intentos: int = 2):
    """Reintenta solo el fallo de tool-call de Groq o una respuesta vacía."""
    for intento in range(intentos):
        try:
            resultado = invocar_observado(agente_supply, {"messages": [{"role": "user", "content": pregunta}]}, "supply")
        except BadRequestError as error:
            if "tool_use_failed" not in str(error) or intento == intentos - 1:
                raise
            registrar("reintento", agente="supply", intento=intento + 1, motivo="tool_use_failed")
            continue
        respuesta = resultado["messages"][-1].content
        if isinstance(respuesta, str) and respuesta.strip():
            return respuesta, resultado
        if intento < intentos - 1:
            registrar("reintento", agente="supply", intento=intento + 1, motivo="respuesta_vacia")
    raise ValueError("El agente no produjo una respuesta de texto")


def _detalle(resultado):
    return pasos_con_resultados(resultado)


def _datos_tool(resultado, nombre, indice=-1):
    """Lee el resultado estructurado de una tool; no acepta texto libre como dato."""
    contenidos = [contenido for nombre_tool, contenido in resultados_de_tools(resultado)
                  if nombre_tool == nombre]
    if contenidos:
        contenido = contenidos[indice]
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


def _resumen_pronostico(resultado, indice=-1):
    """Muestra fecha, clima, cobre y predicción directamente desde la tool MCP."""
    datos = _datos_tool(resultado, "pronosticar_ventas_con_clima", indice)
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


def _resumen_prediccion(resultado, indice=-1):
    """La predicción puntual conserva las entradas y la salida real del modelo."""
    datos = _datos_tool(resultado, "predecir_ventas_semana", indice)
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


def _resumen_interpretacion(resultado, indice=-1):
    """La importancia predictiva no se convierte en efectos causales."""
    datos = _datos_tool(resultado, "interpretar_modelo_ventas", indice)
    if not datos or not isinstance(datos.get("importancia_permutacion_aumento_mae"), dict):
        return None
    ranking = sorted(datos["importancia_permutacion_aumento_mae"].items(),
                     key=lambda item: item[1], reverse=True)[:5]
    texto = (f"El modelo de ventas ({datos['modelo']}) obtuvo un error medio absoluto de "
             f"{datos['test_2026']['mae']:,.1f} unidades en el test de 2026. "
             "Variables con mayor aporte predictivo global: " +
             ", ".join(nombre for nombre, _ in ranking) + ". " + datos["lectura"])
    # Sentido y tamaño por categoría (calculado por la tool, no por el LLM): la importancia
    # global esconde, por ejemplo, que el cobre pesa en Electro y casi nada en el resto.
    # El sentido no es único (el calor sube Aires y baja Calefacción): la respuesta empieza
    # diciendo que depende de la categoría y después lo explica en palabras, categoría por categoría.
    sensibilidad = datos.get("sensibilidad_por_categoria")
    if isinstance(sensibilidad, dict) and sensibilidad:
        frases = {"temperatura_media_c": ("más calor", " °C"), "lluvia_mm": ("más lluvia", " mm"),
                  "precio_cobre_usd_ton": ("el cobre más caro", " USD/t")}
        lineas = []
        for categoria, efectos in sensibilidad.items():
            partes = []
            for clave, cambio in sorted(efectos.items(), key=lambda item: -abs(item[1] or 0)):
                variable, _, desvio = clave.partition(" +")
                if cambio is not None and abs(cambio) >= 1:
                    frase, unidad = frases.get(variable, (variable, ""))
                    sentido = "se venden más" if cambio > 0 else "se venden menos"
                    partes.append(f"con {frase} (+{desvio}{unidad}) {sentido} "
                                  f"({cambio:+.1f}%)".replace(".", ","))
            lineas.append(f"- {categoria}: " + ("; ".join(partes) if partes else
                          "ni el clima ni el cobre la mueven más de 1%: casi no depende de ellos") + ".")
        texto = ("El sentido de cada factor depende de la categoría: una misma variable puede "
                 "subir las ventas de una y bajar las de otra.\n" + "\n".join(lineas) + "\n\n" +
                 datos.get("lectura_sensibilidad", "") + "\n\n" + texto)
    return texto + " " + datos["limite"]


def _respuesta_sql(resultado):
    """La respuesta histórica proviene del agente SQL; la consulta queda en detalle."""
    mensajes = [contenido for nombre, contenido in resultados_de_tools(resultado)
                if nombre == "consultar_ventas"]
    if not mensajes:
        return None
    partes = []
    for mensaje in mensajes:
        contenido = str(mensaje)
        if "SQL:" not in contenido:
            return "No pude verificar la consulta histórica con SQL."
        partes.append(contenido.split("SQL:", 1)[0].strip())
    return "\n\n".join(partes) or "No pude verificar el resultado de SQL."


def _handoff_categoria(texto: str) -> dict | None:
    """Solo una etiqueta de categoría, nunca cifras ni la respuesta SQL completa."""
    encontradas = [categoria for categoria in CATEGORIAS_VENTAS if re.search(
        rf"(?<!\w){re.escape(categoria)}(?!\w)", texto, flags=re.IGNORECASE)]
    return {"categoria": encontradas[0]} if len(encontradas) == 1 else None


def responder(pregunta: str) -> dict:
    """Devuelve {'respuesta': str, 'detalle': [{'titulo': str, 'contenido': str}]}.

    No requiere otros datos ni agentes fuera del especialista de Supply.
    """
    if not isinstance(pregunta, str) or not pregunta.strip():
        return {"respuesta": "Escribí una pregunta sobre ventas o clima de Hornero.",
                "detalle": [], "estado": "pendiente"}
    inicio = time.perf_counter()
    # La pregunta del usuario llega al agente SQL junto con la consulta que arme el agente
    # (ver PREGUNTA_ORIGINAL en tools.py).
    marca = PREGUNTA_ORIGINAL.set(pregunta_del_usuario(pregunta))
    try:
        respuesta, resultado = _invocar(pregunta)
    except (RateLimitError, APIStatusError) as error:
        registrar("especialista_error", agente="supply", **error_publico(error))
        return {"respuesta": "No pude consultar Groq en este momento. Probá más tarde.",
                "detalle": [{"titulo": "Error de Groq", "contenido": "Servicio no disponible o cupo agotado."}], "estado": "error"}
    except Exception as error:
        registrar("especialista_error", agente="supply", **error_publico(error))
        # Puede fallar el MCP, el agente SQL o el artefacto del modelo: no inventar cifras.
        LOGGER.exception("No se pudo responder la consulta de Supply")
        return {"respuesta": "No pude completar la consulta con los datos disponibles. "
                            "No voy a dar una cifra sin verificarla.",
                "detalle": [{"titulo": "Error de herramienta", "contenido":
                             "Falló una consulta o predicción; revisar el registro local."}], "estado": "error"}
    finally:
        PREGUNTA_ORIGINAL.reset(marca)
    texto = re.sub(r"\s*【[^】]*】", "", respuesta).strip()
    herramientas_usadas = {nombre for nombre, _ in resultados_de_tools(resultado)}
    bloques = []
    estado = "ok" if herramientas_usadas else "pendiente"
    evidencias = evidencias_de_tools(resultado)
    if any(e["estado"] == "error" or (e["herramienta"] == "consultar_ventas" and
            "SQL:" not in str(e["contenido"])) for e in evidencias):
        estado = "error"
    for nombre, resumir in (("consultar_ventas", _respuesta_sql),
                            ("interpretar_modelo_ventas", _resumen_interpretacion),
                            ("simular_escenario_ventas", _resumen_escenario),
                            ("predecir_ventas_semana", _resumen_prediccion),
                            ("pronosticar_ventas_con_clima", _resumen_pronostico)):
        if nombre in herramientas_usadas:
            cantidad = sum(n == nombre for n, _ in resultados_de_tools(resultado))
            grupos = ([resumir(resultado)] if nombre in {"consultar_ventas", "simular_escenario_ventas"}
                      else [resumir(resultado, i) for i in range(cantidad)])
            for bloque in grupos:
                if not bloque:
                    estado = "error"
                    bloque = "No pude verificar una parte del resultado con la herramienta."
                bloques.append(bloque)
    if bloques:
        texto = "\n\n".join(bloques)
    elif not herramientas_usadas and re.search(r"\d", texto):
        texto = "No pude verificar esas cifras con las herramientas de Supply Chain."
        estado = "error"
    salida = {"respuesta": texto, "estado": estado, "detalle": _detalle(resultado) + [
        {"titulo": "Tiempo de respuesta (agente de Supply)",
         "contenido": f"{time.perf_counter() - inicio:.1f} s"}],
         "evidencias": evidencias}
    if "consultar_ventas" in herramientas_usadas and isinstance(texto, str):
        salida["dato_para_marketing"] = _handoff_categoria(texto)
        if salida["dato_para_marketing"] and estado == "ok":
            salida["compartible"] = {"Marketing": salida["dato_para_marketing"]}
    return salida
