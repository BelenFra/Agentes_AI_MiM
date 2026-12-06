"""Punto de entrada único de Etapa 2: clasifica, delega y conserva trazabilidad."""

import logging
import re
import time

from etapa2.tools import decidir_area, delegar


LOGGER = logging.getLogger(__name__)


def _pedidos(pregunta: str) -> list[str]:
    """Permite pedidos separados en preguntas completas sin reescribirlos."""
    partes = re.findall(r"¿[^?]+\?", pregunta)
    resto = re.sub(r"¿[^?]+\?", "", pregunta).strip()
    return partes if len(partes) > 1 and not resto else [pregunta]


def responder(pregunta: str) -> dict:
    """Devuelve respuesta y detalle de especialistas más tiempo total de punta a punta."""
    inicio = time.perf_counter()
    if not isinstance(pregunta, str) or not pregunta.strip():
        salida = {"respuesta": "Escribí una consulta de Marketing, RRHH o Supply Chain de Hornero.",
                  "detalle": []}
    else:
        pedidos = _pedidos(pregunta.strip())
        areas = [decidir_area(pedido) for pedido in pedidos]
        if any(area is None for area in areas):
            salida = {"respuesta": "Solo puedo ayudar con Marketing, RRHH y Supply Chain de "
                       "Hornero. Esa consulta está fuera de alcance.", "detalle": []}
        elif any(area == "Ambigua" for area in areas):
            salida = {"respuesta": "La consulta mezcla áreas o no indica cuál corresponde. "
                       "Separá los pedidos en preguntas completas para que pueda derivarlos "
                       "sin confundir datos.", "detalle": []}
        else:
            respuestas, detalle = [], []
            for pedido, area in zip(pedidos, areas):
                try:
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
                respuestas.append(resultado["respuesta"] if len(pedidos) == 1
                                 else f"{area}: {resultado['respuesta']}")
                detalle.append({"titulo": "Delegado a", "contenido": area})
                detalle.extend(resultado["detalle"])
            salida = {"respuesta": "\n\n".join(respuestas), "detalle": detalle}
    salida["detalle"].append({"titulo": "Tiempo total de respuesta (Etapa 2)",
                              "contenido": f"{time.perf_counter() - inicio:.1f} s"})
    return salida
