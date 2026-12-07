"""Delegaciones de mínimo privilegio. El supervisor decide; aquí no se clasifica texto."""


def delegar(area, pregunta, **opciones):
    if area == "Marketing":
        from etapa1.agentes import responder
        return responder(pregunta, **opciones)
    if opciones:
        raise ValueError("No se transfieren permisos de Marketing a otro especialista")
    if area == "RRHH":
        from etapa2.rrhh.agentes import responder
    elif area == "Supply Chain":
        from etapa2.supply_chain.agentes import responder
    else:
        raise ValueError("Especialista inválido")
    return responder(pregunta)


def fecha_actual():
    from etapa1.tools import fecha_de_hoy
    return fecha_de_hoy.invoke({"formato": "texto"})


def proyeccion_para(tarea, destino):
    """Una política explícita de datos, no una excepción para interpretar una frase."""
    if tarea["estado"] not in {"ok", "guardado", "pendiente"}:
        raise ValueError("La tarea fuente no produjo un resultado utilizable")
    datos = tarea.get("compartible", {}).get(destino)
    if not isinstance(datos, dict) or not datos:
        raise ValueError("No hay datos autorizados para ese especialista")
    campos = {("Supply Chain", "Marketing"): {"categoria"}}.get((tarea["area"], destino), set())
    permitidos = {k: v for k, v in datos.items() if k in campos and isinstance(v, str)}
    if not permitidos:
        raise ValueError("La política no autoriza ese traspaso de datos")
    return permitidos
