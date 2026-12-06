"""Punto de entrada único de Etapa 2: clasifica, delega y conserva trazabilidad."""

import logging
import re
import time
import unicodedata

from etapa2.tools import decidir_area, delegar
from etapa2.contexto import resolver_turno


LOGGER = logging.getLogger(__name__)


def _consulta_fecha_actual(pregunta: str) -> bool:
    """Consulta de puesta en marcha; no habilita cultura general."""
    texto = unicodedata.normalize("NFKD", pregunta.casefold())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = re.sub(r"[^a-z ]", " ", texto)
    texto = " ".join(texto.split())
    return bool(re.fullmatch(r"(?:que dia es hoy|que fecha es hoy|"
                             r"cual es la fecha de hoy|en que dia estamos hoy)", texto))


def _pedidos(pregunta: str) -> list[str]:
    """Separa preguntas y un pedido imperativo posterior, conservando su orden."""
    partes = []
    patron = re.compile(r"¿[^?]+\?")
    cursor = 0
    for match in patron.finditer(pregunta):
        antes = pregunta[cursor:match.start()].strip()
        if antes:
            partes.append(antes)
        partes.append(match.group().strip())
        cursor = match.end()
    resto = pregunta[cursor:].strip()
    if resto:
        partes.append(resto)
    return partes or [pregunta]


def _contexto_activo(historial: list[dict] | None) -> dict | None:
    """Solo reutiliza una solicitud de usuario, nunca el texto generado por el asistente."""
    if not historial:
        return None
    asistentes = [mensaje for mensaje in historial if mensaje.get("rol") == "assistant"]
    if asistentes:
        contexto = asistentes[-1].get("contexto")
        # Una respuesta sin contexto (rechazo o conversación anterior) no reabre temas viejos.
        if isinstance(contexto, dict) or "contexto" in asistentes[-1]:
            return contexto if isinstance(contexto, dict) else None
    usuarios = [mensaje.get("contenido", "") for mensaje in historial
                if mensaje.get("rol") == "user"]
    if not usuarios:
        return None
    area = decidir_area(usuarios[-1])
    if area in (None, "Ambigua"):
        return None
    return {"area": area, "pedido": usuarios[-1], "modo": "analisis" if area != "Marketing"
            else "pieza", "fuentes_usuario": [usuarios[-1]]}


def _fallo_especialista(resultado: dict) -> bool:
    """Un resultado fallido no puede convertirse en insumo factual de otra área."""
    return (resultado.get("respuesta", "").strip().lower().startswith("no pude")
            or any(paso.get("titulo", "").lower().startswith("error")
                   for paso in resultado.get("detalle", [])))


def responder(pregunta: str, historial: list[dict] | None = None) -> dict:
    """Devuelve respuesta y detalle de especialistas más tiempo total de punta a punta."""
    inicio = time.perf_counter()
    contexto_nuevo = None
    if not isinstance(pregunta, str) or not pregunta.strip():
        salida = {"respuesta": "Escribí una consulta de Marketing, RRHH o Supply Chain de Hornero.",
                  "detalle": []}
    elif _consulta_fecha_actual(pregunta):
        from etapa1.tools import fecha_de_hoy
        fecha = fecha_de_hoy.invoke({"formato": "texto"})
        salida = {"respuesta": f"Hoy es {fecha}.", "detalle": [
            {"titulo": "Tool: fecha_de_hoy", "contenido": fecha}]}
    else:
        anterior = _contexto_activo(historial)
        resolucion = None
        salida = None
        if anterior:
            try:
                resolucion = resolver_turno(anterior["pedido"], anterior["area"],
                                           anterior["modo"], pregunta.strip())
            except Exception:
                LOGGER.exception("No se pudo resolver el contexto conversacional")
                salida = {"respuesta": "No pude interpretar con seguridad si este mensaje "
                          "modifica el pedido anterior o abre otro. Reformulalo con el contexto "
                          "necesario.", "detalle": [{"titulo": "Resolución contextual",
                                                 "contenido": "No se delegó ni se guardó nada."}]}
        if salida is None:
            relacion = resolucion["relacion"] if resolucion else "nuevo"
            if relacion == "aclarar":
                salida = {"respuesta": "¿Querés modificar el pedido anterior o hacer una "
                          "consulta nueva? Aclará a cuál te referís.", "detalle": []}
            elif relacion == "continuacion":
                area = anterior["area"]
                if (area == "Marketing" and resolucion["modo"] == "analisis") or (
                        area != "Marketing" and resolucion["modo"] != "analisis"):
                    salida = {"respuesta": "No pude determinar con seguridad el alcance de "
                              "esta continuación. Reformulá el pedido.", "detalle": []}
                else:
                    pedidos = [resolucion["pedido_resuelto"].strip()]
                    areas = [area]
            else:
                pedidos = _pedidos(pregunta.strip())
                areas = [decidir_area(pedido) for pedido in pedidos]
                # Solo una conjunción explícita enlaza dos partes del mismo turno.
                # Una pregunta nueva fuera de alcance no hereda el área anterior.
                for indice, area in enumerate(areas):
                    if (area is None and indice and
                            re.match(r"^\s*¿?\s*y\b", pedidos[indice], re.IGNORECASE) and
                            areas[indice - 1] not in (None, "Ambigua")):
                        areas[indice] = areas[indice - 1]
        if salida is None and areas and len(set(areas)) == 1 and areas[0] not in (None, "Ambigua"):
            # Una pregunta con dos partes del mismo dominio se resuelve en una sola
            # invocación. Evita rechazar "¿Y qué centro?" y repetir llamadas al LLM.
            pedidos, areas = [pregunta.strip() if len(pedidos) > 1 else pedidos[0]], [areas[0]]
        if salida is not None:
            pass
        elif any(area is None for area in areas):
            salida = {"respuesta": "Solo puedo ayudar con Marketing, RRHH y Supply Chain de "
                       "Hornero. Esa consulta está fuera de alcance.", "detalle": []}
        elif any(area == "Ambigua" for area in areas):
            salida = {"respuesta": "La consulta mezcla áreas o no indica cuál corresponde. "
                       "Separá los pedidos en preguntas completas para que pueda derivarlos "
                       "sin confundir datos.", "detalle": []}
        else:
            respuestas, detalle = [], []
            for indice, (pedido, area) in enumerate(zip(pedidos, areas)):
                if indice and area == "Marketing" and areas[indice - 1] == "Supply Chain" \
                        and _fallo_especialista(resultado):
                    respuestas.append("No preparé la pieza porque no pude verificar el dato "
                                      "de ventas del que depende. Volvé a intentar la consulta.")
                    detalle.append({"titulo": "Dependencia no resuelta", "contenido":
                                    "Marketing no se invocó tras el fallo de Supply Chain."})
                    continue
                try:
                    if indice and area == "Marketing" and areas[indice - 1] == "Supply Chain":
                        # La respuesta analítica queda en el chat. Marketing recibe solo
                        # la etiqueta necesaria, nunca ventas, cantidades ni SQL.
                        handoff = resultado.get("dato_para_marketing")
                        if not isinstance(handoff, dict) or not isinstance(
                                handoff.get("categoria"), str):
                            raise ValueError("Supply no devolvió una categoría segura para Marketing")
                        pedido = (f"Categoría seleccionada: {handoff['categoria']}. "
                                  "No divulgues métricas internas de selección en la pieza.\n"
                                  f"Pedido de Marketing: {pedido}")
                    if indice == 0 and resolucion and resolucion["relacion"] == "continuacion" \
                            and area == "Marketing":
                        fuentes = list(anterior.get("fuentes_usuario", [anterior["pedido"]]))
                        fuentes.append(pregunta.strip())
                        resultado = delegar(area, pedido, modo=resolucion["modo"],
                                            guardar=resolucion["guardar_ahora"],
                                            datos_confirmados="\n".join(fuentes))
                    else:
                        resultado = delegar(area, pedido)
                    if (not isinstance(resultado, dict) or
                            not isinstance(resultado.get("respuesta"), str) or
                            not isinstance(resultado.get("detalle"), list)):
                        raise ValueError("Contrato del especialista inválido")
                except Exception:
                    LOGGER.exception("Falló el especialista %s", area)
                    resultado = {"respuesta": "No pude completar esta consulta. "
                                 "No voy a dar una cifra sin verificarla.",
                                 "detalle": [{"titulo": "Error", "contenido":
                                              "Falló el especialista; revisar el registro local."}]}
                respuestas.append(resultado["respuesta"])
                detalle.append({"titulo": "Delegado a", "contenido": area})
                detalle.extend(resultado["detalle"])
            salida = {"respuesta": "\n\n".join(respuestas), "detalle": detalle}
            if len(areas) == 1 and not _fallo_especialista(resultado):
                area = areas[0]
                if resolucion and resolucion["relacion"] == "continuacion":
                    fuentes = list(anterior.get("fuentes_usuario", [anterior["pedido"]]))
                    fuentes.append(pregunta.strip())
                    modo = resolucion["modo"]
                    pedido_activo = pedidos[0]
                    if area == "Marketing" and anterior["modo"] == "pieza" and modo == "consulta":
                        pedido_activo, fuentes, modo = (anterior["pedido"],
                                                       anterior.get("fuentes_usuario", []), "pieza")
                else:
                    fuentes = [pregunta.strip()]
                    pedido_activo = pregunta.strip()
                    modo = "analisis" if area != "Marketing" else resultado.get("modo", "pieza")
                contexto_nuevo = {"area": area, "pedido": pedido_activo,
                                 "modo": modo, "fuentes_usuario": fuentes}
            if resolucion:
                detalle.insert(0, {"titulo": "Resolución contextual", "contenido":
                                f"{resolucion['relacion']} · "
                                f"{resolucion['modo']} · {areas[0] if len(areas) == 1 else 'varias áreas'}"})
    salida["detalle"].append({"titulo": "Tiempo total de respuesta (Etapa 2)",
                              "contenido": f"{time.perf_counter() - inicio:.1f} s"})
    salida["contexto"] = contexto_nuevo
    return salida
