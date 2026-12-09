"""
memoria.py (etapa 1): permite pedidos de seguimiento en la app de Marketing.

Sin esto, cada mensaje se procesa como si fuera el primero: después de una pieza, "hacela más
corta" o "ahora guardala" no sabe a qué pieza se refiere. El resolvedor está en
etapa1/resolvedor.py (antes vivía en etapa2/contexto.py; el orquestador nuevo de la etapa 2 ya
no lo usa, así que se trajo acá para que la etapa 1 no dependa de la etapa 2).

Cómo funciona:
1. Cada conversación guarda su "contexto": el último pedido del USUARIO ya consolidado, el modo
   (pieza o consulta) y los mensajes del usuario que lo forman. Nunca se guarda texto del
   asistente como fuente de datos: así una cifra inventada por el LLM no pasa al pedido siguiente.
   Sí se guarda la última pieza mostrada, pero solo para guardarla tal cual si el mensaje
   siguiente es únicamente "guardala" (se le vuelven a pasar los controles antes de guardar).
2. Si hay contexto, resolver_turno() (una llamada corta al LLM, esfuerzo low y hasta 700 tokens)
   decide si el mensaje nuevo continúa ese pedido, es un pedido nuevo o es ambiguo.
3. Continuación: el pipeline recibe el pedido completo reescrito ("push para Recurrentes sobre
   aires, más corto") y los datos confirmados de TODOS los mensajes del usuario.
   Nuevo: se procesa solo. Ambiguo: se pregunta, sin llamar al pipeline.
El primer mensaje de una conversación no gasta la llamada extra.
"""

import re

from etapa1 import agentes
from etapa1 import resolvedor

# Se llaman a través del módulo (agentes.responder, resolvedor.resolver_turno) y no importándolas
# sueltas: así los tests pueden reemplazarlas por funciones falsas y no gastar cupo de Groq.


def responder_con_memoria(pregunta: str, contexto: dict | None) -> tuple[dict, dict | None]:
    """Devuelve (resultado de responder(), contexto nuevo de la conversación).

    contexto: {"pedido": str, "modo": "pieza"|"consulta", "fuentes_usuario": [str]} o None."""
    if not contexto:
        resultado = agentes.responder(pregunta)
        return resultado, _contexto_de(resultado, pregunta, [pregunta])

    try:
        resolucion = resolvedor.resolver_turno(contexto["pedido"], "Marketing", contexto["modo"], pregunta)
    except Exception as error:   # JSON roto, cifras que el usuario no dio, guardado no pedido, Groq
        return ({"respuesta": "No pude interpretar con seguridad si este mensaje modifica el pedido "
                              "anterior o es uno nuevo. Reformulalo con el contexto necesario.",
                 "detalle": [{"titulo": "Resolución contextual",
                              "contenido": f"No se llamó al pipeline ni se guardó nada.\n{error}"[:500]}]},
                contexto)

    paso = {"titulo": "Resolución contextual",
            "contenido": f"{resolucion['relacion']} · {resolucion['modo']}"
                         + (f"\nPedido resuelto: {resolucion['pedido_resuelto']}"
                            if resolucion["relacion"] == "continuacion" else "")}

    if resolucion["relacion"] == "aclarar":
        return ({"respuesta": "¿Querés modificar el pedido anterior o hacer uno nuevo? "
                              "Aclará a cuál te referís.", "detalle": [paso]}, contexto)

    if resolucion["relacion"] == "nuevo":
        resultado = agentes.responder(pregunta)
        resultado["detalle"] = [paso] + resultado["detalle"]
        return resultado, _contexto_de(resultado, pregunta, [pregunta])

    # Continuación del pedido anterior
    if resolucion["modo"] == "analisis":   # modo de RRHH y Supply: no corresponde a Marketing
        return ({"respuesta": "No pude determinar con seguridad el alcance de esta continuación. "
                              "Reformulá el pedido.", "detalle": [paso]}, contexto)
    fuentes = contexto["fuentes_usuario"] + [pregunta]
    if resolucion["guardar_ahora"] and contexto.get("pieza") and solo_pide_guardar(pregunta):
        # "Guardala" guarda la pieza que la persona vio, sin volver a redactarla. Antes el pipeline
        # corría de nuevo y se guardaba otra versión (2026-12-08). La pieza no se usa como fuente
        # de datos: guardar_si_corresponde le vuelve a pasar los controles antes de guardarla.
        resultado = agentes.responder(contexto["pedido"], quiere_guardar=True,
                                      datos_confirmados="\n".join(fuentes),
                                      pieza_existente=contexto["pieza"],
                                      metadatos_pieza=contexto.get("metadatos") or {})
        resultado["detalle"] = [paso, {"titulo": "Guardado sin redactar de nuevo",
                                       "contenido": "El mensaje solo pide guardar: se guarda la "
                                                    "pieza anterior tal cual."}] + resultado["detalle"]
        return resultado, contexto
    resultado = agentes.responder(resolucion["pedido_resuelto"], modo=resolucion["modo"],
                          quiere_guardar=resolucion["guardar_ahora"],
                          datos_confirmados="\n".join(fuentes))
    resultado["detalle"] = [paso] + resultado["detalle"]
    if contexto["modo"] == "pieza" and resolucion["modo"] == "consulta":
        # Una duda sobre la pieza ("¿qué legales lleva?") no reemplaza el pedido de la pieza
        return resultado, contexto
    return resultado, {"pedido": resolucion["pedido_resuelto"], "modo": resolucion["modo"],
                       "fuentes_usuario": fuentes, **_ultima_pieza(resultado)}


# Una orden de guardar sin cambios: "Guardala", "sí, guardalo tal cual", "guardá ese post".
# Si trae algo más ("guardala pero más corta", una fecha, un link), se vuelve a redactar.
SOLO_GUARDAR = re.compile(
    r"\W*(?:s[ií]\W*)?(?:dale\W*)?(?:guard\w*|registr\w*)"
    r"(?:\W+(?:la|lo|esa|ese|esta|este|pieza|post|mensaje|push|email|mail|whatsapp|texto|"
    r"versi[oó]n|tal|cual|as[ií]|sin|cambios|modificar(?:la|lo)?|exactamente|por|favor|ya|"
    r"ahora|en|el|historial))*\W*", re.IGNORECASE)


def solo_pide_guardar(mensaje: str) -> bool:
    return bool(SOLO_GUARDAR.fullmatch(mensaje.strip()))


def _ultima_pieza(resultado: dict) -> dict:
    # La última pieza mostrada, para guardarla tal cual si después piden "guardala"
    if resultado.get("modo") == "pieza" and resultado.get("pieza"):
        return {"pieza": resultado["pieza"], "metadatos": resultado.get("metadatos") or {}}
    return {}


def _contexto_de(resultado: dict, pedido: str, fuentes: list[str]) -> dict | None:
    # Un pedido fuera de alcance o fallido no deja contexto: el siguiente mensaje arranca de cero
    texto = resultado.get("respuesta", "")
    if texto.startswith(("No pude", "Solo puedo ayudarte", "Se agotó el cupo")):
        return None
    return {"pedido": pedido, "modo": resultado.get("modo", "pieza"), "fuentes_usuario": fuentes,
            **_ultima_pieza(resultado)}
