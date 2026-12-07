"""Memoria de sesión: tareas persistentes, versiones y procedencia, sin LLM ni I/O."""

from copy import deepcopy
import json

AREAS = ("Marketing", "RRHH", "Supply Chain")


def mensajes_conversacion(historial, limite_caracteres=18000):
    """Ventana cronológica de ambos interlocutores; el archivo completo sigue recuperable."""
    recientes, usados = [], 0
    for indice in range(len(historial or []) - 1, -1, -1):
        mensaje = historial[indice]
        if mensaje.get("rol") not in {"user", "assistant"}:
            continue
        contenido = mensaje.get("contenido", "")
        if usados + len(contenido) > limite_caracteres:
            break
        recientes.append({"role": mensaje["rol"], "content": f"[Mensaje {indice}]\n{contenido}"})
        usados += len(contenido)
    return list(reversed(recientes))


def cargar_memoria(historial=None, memoria=None):
    """Copia el estado: un turno fallido no modifica la sesión por referencia."""
    if memoria is None:
        for mensaje in reversed(historial or []):
            candidato = mensaje.get("memoria")
            if isinstance(candidato, dict) and candidato.get("version") == 2:
                memoria = candidato
                break
    if isinstance(memoria, dict) and memoria.get("version") == 2:
        return deepcopy(memoria)
    estado = {"version": 2, "tareas": {}, "activa": None, "turno": 0}
    # Compatibilidad con conversaciones abiertas antes de esta refactorización.
    for mensaje in historial or []:
        previo = mensaje.get("contexto")
        if not isinstance(previo, dict) or previo.get("area") not in AREAS:
            continue
        fuentes = previo.get("fuentes_usuario") or [previo.get("pedido", "")]
        if not fuentes or not fuentes[0]:
            continue
        existente = next((t for t in estado["tareas"].values()
                          if t["area"] == previo["area"] and t["pedidos"][0] == fuentes[0]), None)
        tarea = existente or nueva_tarea(estado, previo["area"], fuentes[0])
        tarea["pedidos"] = list(fuentes)
        tarea["pieza"] = previo.get("pieza_ultima") or tarea.get("pieza")
        tarea["respuesta"] = mensaje.get("contenido", "")
        tarea["estado"] = "historico"
        estado["activa"] = tarea["id"]
    return estado


def nueva_tarea(memoria, area, pedido):
    if area not in AREAS:
        raise ValueError("Especialista inválido")
    identificador = f"t{len(memoria['tareas']) + 1}"
    tarea = {"id": identificador, "area": area, "pedidos": [pedido], "condiciones": {},
             "estado": "pendiente", "respuesta": "", "pieza": None, "pendientes": [],
             "condiciones_extraidas": False,
             "base_requisitos": pedido, "fragmentos_invalidos": [],
             "promocion_activa": None,
             "versiones": [], "evidencias": [], "compartible": {}, "dependencias": []}
    memoria["tareas"][identificador] = tarea
    return tarea


def actualizar_tarea(tarea, pedido, cambios, turno):
    """Aplica deltas: los campos omitidos y las instrucciones anteriores sobreviven."""
    condiciones = deepcopy(tarea["condiciones"])
    invalidos = list(tarea.get("fragmentos_invalidos", []))
    for cambio in cambios:
        campo, valor, cita = cambio["campo"], cambio["valor"], cambio["cita"]
        if not isinstance(cita, str) or not cita or cita not in pedido:
            raise ValueError("El cambio no tiene evidencia en el pedido actual")
        if not isinstance(campo, str) or not campo.strip():
            raise ValueError("Campo de condición inválido")
        if valor is not None and (not isinstance(valor, str) or not valor or valor not in cita):
            raise ValueError("El valor debe ser literal de la evidencia; no se inventan condiciones")
        anterior = condiciones.get(campo)
        reemplaza = cambio.get("reemplaza")
        if reemplaza is not None and anterior is None:
            if not isinstance(reemplaza, str) or not reemplaza or not any(
                    reemplaza in p for p in tarea["pedidos"]):
                raise ValueError("El fragmento reemplazado no pertenece a esta tarea")
            invalidos.append(reemplaza)
        elif anterior and anterior["valor"] != valor:
            # Se retira el valor, nunca la cita: una cita puede incluir otras condiciones.
            invalidos.append(anterior["valor"])
        if valor is None:
            condiciones.pop(campo, None)
        else:
            condiciones[campo] = {"valor": valor, "cita": cita, "turno": turno}
    tarea["condiciones"] = condiciones
    tarea["fragmentos_invalidos"] = invalidos
    tarea["condiciones_extraidas"] = tarea.get("condiciones_extraidas", False) or bool(cambios)
    if tarea["pedidos"][-1] != pedido:
        tarea["pedidos"].append(pedido)


def requisitos_vigentes(tarea):
    """No supone que la extracción de campos iniciales haya sido completa."""
    # La extracción del LLM es auxiliar: no puede borrar instrucciones intermedias.
    # También conserva cambios editoriales que no corresponden a campos comerciales.
    base = "\n".join(tarea["pedidos"])
    for fragmento in sorted(set(tarea.get("fragmentos_invalidos", [])), key=len, reverse=True):
        base = base.replace(fragmento, "")
    return base + "\n" + "\n".join(f"{k}: {v['valor']}" for k, v in tarea["condiciones"].items())


def indice_tareas(memoria, desde=None, cantidad=8):
    """Índice liviano: no incluye cifras de resultados ni respuestas internas completas."""
    tareas = list(memoria["tareas"].values())
    inicio = max(0, len(tareas) - cantidad) if desde is None else max(0, desde)
    return [{"id": t["id"], "area": t["area"], "estado": t["estado"],
             "pedido_inicial": t["pedidos"][0][:650], "ultimo_pedido": t["pedidos"][-1][:650],
             "condiciones": t["condiciones"], "pendientes": t["pendientes"],
             "dependencias": t["dependencias"], "versiones": len(t["versiones"]),
             "pieza_desactualizada": t.get("pieza_desactualizada", False),
             "promocion_activa": t.get("promocion_activa")}
            for t in tareas[inicio:inicio + cantidad]]


def contexto_especialista(tarea, pedido, transferido=None):
    """Solo su tarea; nunca se agrega la conversación global de otras áreas."""
    datos = {"instrucciones_usuario_en_orden": tarea["pedidos"],
             "condiciones_vigentes": tarea["condiciones"], "pedido_actual": pedido,
             "pendientes_anteriores": tarea["pendientes"],
             "promocion_activa": tarea.get("promocion_activa")}
    if tarea["area"] != "Marketing" and tarea["evidencias"]:
        datos["resultado_anterior_con_fuente"] = tarea["respuesta"]
        datos["fuentes_anteriores"] = [{k: v for k, v in e.items() if k != "contenido"}
                                       for e in tarea["evidencias"][-4:]]
    if transferido:
        datos["datos_autorizados_de_otra_tarea"] = transferido
    return ("Resolvé el pedido actual usando esta tarea, no otras conversaciones. "
            "Las instrucciones están en orden: la última modificación explícita prevalece; "
            "lo no modificado se conserva. Los pendientes no se consideran confirmados. "
            "Una referencia previa no sustituye una consulta nueva si cambian sus parámetros. "
            "No publiques métricas internas en una pieza de comunicación.\n" +
            json.dumps(datos, ensure_ascii=False))
