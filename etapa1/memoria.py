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
2. Si hay contexto, resolver_turno() (una llamada corta al LLM, esfuerzo low y hasta 700 tokens)
   decide si el mensaje nuevo continúa ese pedido, es un pedido nuevo o es ambiguo.
3. Continuación: el pipeline recibe el pedido completo reescrito ("push para Recurrentes sobre
   aires, más corto") y los datos confirmados de TODOS los mensajes del usuario.
   Nuevo: se procesa solo. Ambiguo: se pregunta, sin llamar al pipeline.
El primer mensaje de una conversación no gasta la llamada extra.
"""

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
    resultado = agentes.responder(resolucion["pedido_resuelto"], modo=resolucion["modo"],
                          quiere_guardar=resolucion["guardar_ahora"],
                          datos_confirmados="\n".join(fuentes))
    resultado["detalle"] = [paso] + resultado["detalle"]
    if contexto["modo"] == "pieza" and resolucion["modo"] == "consulta":
        # Una duda sobre la pieza ("¿qué legales lleva?") no reemplaza el pedido de la pieza
        return resultado, contexto
    return resultado, {"pedido": resolucion["pedido_resuelto"], "modo": resolucion["modo"],
                       "fuentes_usuario": fuentes}


def _contexto_de(resultado: dict, pedido: str, fuentes: list[str]) -> dict | None:
    # Un pedido fuera de alcance o fallido no deja contexto: el siguiente mensaje arranca de cero
    texto = resultado.get("respuesta", "")
    if texto.startswith(("No pude", "Solo puedo ayudarte", "Se agotó el cupo")):
        return None
    return {"pedido": pedido, "modo": resultado.get("modo", "pieza"), "fuentes_usuario": fuentes}
