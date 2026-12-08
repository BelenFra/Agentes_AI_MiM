"""La respuesta al escenario conserva los números y advertencias de la tool."""

import json
from types import SimpleNamespace

from etapa2.supply_chain import agentes


def test_simulacion_no_repite_advertencia_falsa_del_llm(monkeypatch):
    datos = {"variable": "precio_cobre_usd_ton", "cambio": 20, "tipo": "porcentaje",
             "semanas": 43, "periodo": "2026-01-05 a 2026-10-26",
             "filas": 43, "filas_fuera_de_rango": 31,
             "porcentaje_fuera_de_rango": 72.1, "rango_historico": [7925, 11160],
             "categorias": {"Electro": {"unidades_base": 100, "unidades_escenario": 90,
                                      "diferencia_unidades": -10, "cambio_pct": -10.0}}}
    resultado = {"messages": [SimpleNamespace(type="tool", name="simular_escenario_ventas",
                                               content=json.dumps(datos))]}
    monkeypatch.setattr(agentes, "_invocar", lambda _: (
        "Todos los valores están dentro del rango histórico.", resultado))
    monkeypatch.setattr(agentes, "_detalle", lambda _: [])
    salida = agentes.responder("¿Y si el cobre sube 20%?")
    assert "31 de 43" in salida["respuesta"]
    assert "fuera del rango histórico" in salida["respuesta"]
    assert "Todos los valores" not in salida["respuesta"]


def test_resultado_tool_sin_name_se_asocia_por_id(monkeypatch):
    from langchain_core.messages import AIMessage, ToolMessage

    datos = {"variable": "precio_cobre_usd_ton", "cambio": 5, "tipo": "porcentaje",
             "semanas": 1, "periodo": "2026-01-05 a 2026-01-05", "filas": 1,
             "filas_fuera_de_rango": 0, "porcentaje_fuera_de_rango": 0,
             "rango_historico": [7000, 12000], "categorias": {
                 "Electro": {"unidades_base": 10, "unidades_escenario": 9,
                             "diferencia_unidades": -1, "cambio_pct": -10.0}}}
    resultado = {"messages": [AIMessage(content="", tool_calls=[{
        "name": "simular_escenario_ventas", "args": {"cambio": 5}, "id": "t1"}]),
        ToolMessage(content=json.dumps(datos), tool_call_id="t1"),
        AIMessage(content="El escenario no cambia ventas.")]}
    monkeypatch.setattr(agentes, "_invocar", lambda _: (
        resultado["messages"][-1].content, resultado))
    salida = agentes.responder("¿Qué pasa si el cobre sube 5%?")
    assert "-10.00%" in salida["respuesta"]
    assert "no cambia ventas" not in salida["respuesta"]


def test_escenario_combina_dos_llamadas_y_no_pierde_la_primera(monkeypatch):
    base = {"variable": "precio_cobre_usd_ton", "cambio": 20, "tipo": "porcentaje",
            "semanas": 43, "periodo": "2026-01-05 a 2026-10-26", "filas": 258,
            "filas_fuera_de_rango": 186, "porcentaje_fuera_de_rango": 72.1,
            "rango_historico": [7925, 11160]}
    electro = {**base, "categorias": {"Electro": {"unidades_base": 100,
                "unidades_escenario": 80, "diferencia_unidades": -20, "cambio_pct": -20}}}
    aires = {**base, "categorias": {"Aires acondicionados": {"unidades_base": 50,
              "unidades_escenario": 48, "diferencia_unidades": -2, "cambio_pct": -4}}}
    resultado = {"messages": [
        SimpleNamespace(type="tool", name="simular_escenario_ventas", content=json.dumps(electro)),
        SimpleNamespace(type="tool", name="simular_escenario_ventas", content=json.dumps(aires))]}
    monkeypatch.setattr(agentes, "_invocar", lambda _: ("Solo Aires", resultado))
    monkeypatch.setattr(agentes, "_detalle", lambda _: [])
    salida = agentes.responder("¿Qué pasa con Electro y Aires si el cobre sube 20%?")
    assert "Electro" in salida["respuesta"] and "Aires acondicionados" in salida["respuesta"]
    assert "372 de 516" in salida["respuesta"]


def test_no_inventa_escenario_ni_filtros_si_agente_omite_tool(monkeypatch):
    from langchain_core.messages import AIMessage

    llamados = []
    monkeypatch.setattr(agentes, "_invocar", lambda _: (
        "Puede caer 20%", {"messages": [AIMessage(content="Puede caer 20%")] }))
    monkeypatch.setattr(agentes, "simular_escenario_ventas", SimpleNamespace(
        invoke=lambda argumentos: llamados.append(argumentos)))
    salida = agentes.responder("¿Y si el cobre sube 20% para Jardín en Cuyo?")
    assert not llamados
    assert salida["estado"] == "error"
    assert "No pude verificar" in salida["respuesta"]


def test_pronostico_muestra_datos_verificados_de_la_tool(monkeypatch):
    datos = {"categoria": "Aires acondicionados", "region": "Cuyo",
             "semana": "2026-12-07", "fin_semana": "2026-12-13",
             "unidades_predichas": 64.2,
             "clima": {"ciudad": "Mendoza", "fuente": "MCP / Open-Meteo",
                       "temperatura_media_c": 19.9, "lluvia_mm": 17.4},
             "supuesto_cobre": {"precio_usd_ton": 9470,
                                  "fecha_ultimo_dato": "2026-10-26"}}
    resultado = {"messages": [SimpleNamespace(type="tool", name="pronosticar_ventas_con_clima",
                                               content=json.dumps(datos))]}
    monkeypatch.setattr(agentes, "_invocar", lambda _: ("MCP dijo 100 unidades", resultado))
    monkeypatch.setattr(agentes, "_detalle", lambda _: [])
    salida = agentes.responder("Pronóstico de aires en Cuyo la semana que viene")
    assert "64 unidades" in salida["respuesta"]
    assert "100 unidades" not in salida["respuesta"]
    assert "Mendoza" in salida["respuesta"] and "cobre" in salida["respuesta"]


def test_no_publica_cifras_sin_herramienta(monkeypatch):
    monkeypatch.setattr(agentes, "_invocar", lambda _: (
        "Vendimos 100 unidades", {"messages": []}))
    monkeypatch.setattr(agentes, "_detalle", lambda _: [])
    assert "No pude verificar" in agentes.responder("¿Cuántas ventas hubo?")["respuesta"]


def test_sql_supply_muestra_resultado_de_tool_no_cifra_inventada(monkeypatch):
    resultado = {"messages": [SimpleNamespace(type="tool", name="consultar_ventas",
                                               content="Electro: 179.728 unidades.\nSQL: SELECT ...")],
                 }
    monkeypatch.setattr(agentes, "_invocar", lambda _: ("Electro: 999.999 unidades", resultado))
    monkeypatch.setattr(agentes, "_detalle", lambda _: [])
    salida = agentes.responder("¿Qué categoría vendió más en 2025?")
    assert "179.728" in salida["respuesta"]
    assert "999.999" not in salida["respuesta"]
    assert salida["dato_para_marketing"] == {"categoria": "Electro"}


def test_prediccion_puntual_usa_salida_de_modelo(monkeypatch):
    datos = {"semana": "2026-12-07", "region": "Cuyo", "categoria": "Aires acondicionados",
             "unidades_predichas": 64.2,
             "variables_fuera_de_rango": {"precio_cobre_usd_ton": [8000, 11000]}}
    resultado = {"messages": [SimpleNamespace(type="tool", name="predecir_ventas_semana",
                                               content=json.dumps(datos))]}
    monkeypatch.setattr(agentes, "_invocar", lambda _: ("999 unidades", resultado))
    monkeypatch.setattr(agentes, "_detalle", lambda _: [])
    salida = agentes.responder("Predicción de aires en Cuyo")
    assert "64 unidades" in salida["respuesta"]
    assert "999" not in salida["respuesta"]
    assert "fuera del rango" in salida["respuesta"]


def _resultado_sql(texto_final, consultas):
    """Mensajes como los de un agente SQL: llamadas a sql_db_query, sus salidas y el texto final."""
    from langchain_core.messages import AIMessage, ToolMessage
    mensajes = []
    for i, (consulta, salida) in enumerate(consultas):
        mensajes.append(AIMessage(content="", tool_calls=[
            {"name": "sql_db_query", "args": {"query": consulta}, "id": f"q{i}"}]))
        mensajes.append(ToolMessage(content=salida, tool_call_id=f"q{i}"))
    mensajes.append(AIMessage(content=texto_final))
    return {"messages": mensajes}


def test_seccion_sql_la_arma_el_codigo_aunque_el_modelo_escriba_otro_formato():
    # Corrida de la auditoría del 2026-12-08 (E2.5): el modelo escribió "**SQL**" sin ":" y Supply
    # marcó como error una respuesta correcta.
    from etapa2.rrhh.sql_utils import respuesta_con_sql
    texto = ("- La categoría con más unidades en 2025 fue **Electro**, con **179 728** unidades.\n\n"
             "**SQL**\n\n```sql\nSELECT categoria ... LIMIT 1;\n```")
    salida = respuesta_con_sql(_resultado_sql(texto, [
        ("SELECT categoria, SUM(unidades_vendidas) FROM ventas GROUP BY categoria LIMIT 1", "[('Electro', 179728)]"),
        ("SELEC mal escrita", "Error: (sqlite3.OperationalError) near \"SELEC\""),
    ]))
    assert salida.startswith("- La categoría con más unidades en 2025 fue **Electro**")
    assert salida.count("SQL") == 1                     # solo el "SQL:" del código: nada del modelo
    assert "SQL:\n```sql\nSELECT categoria, SUM(unidades_vendidas)" in salida
    assert "SELEC mal" not in salida                    # la consulta con error no cuenta como evidencia
    assert agentes._respuesta_sql({"messages": [SimpleNamespace(
        type="tool", name="consultar_ventas", content=salida)]}).endswith("179 728** unidades.")


def test_sin_consulta_ejecutada_no_hay_seccion_sql():
    from etapa2.rrhh.sql_utils import respuesta_con_sql
    salida = respuesta_con_sql(_resultado_sql("Electro vendió 999 unidades.\nSQL: SELECT 1", []))
    assert "SQL:" not in salida                         # sigue contando como no verificada
    assert salida == "Electro vendió 999 unidades."

# --- La pregunta del usuario llega al agente SQL (auditoría del 2026-12-08, E2.5) -----------
CONTEXTO_E25 = ('Resolvé el pedido actual usando esta tarea, no otras conversaciones.\n'
                '{"instrucciones_usuario_en_orden": ["¿Qué categoría vendió más unidades en 2025 y en qué región?"], '
                '"condiciones_vigentes": {}, "pedido_actual": "¿Qué categoría vendió más unidades en 2025 y en qué región?"}')


def test_del_contexto_del_supervisor_sale_solo_la_pregunta_del_usuario():
    from etapa2.supply_chain.tools import pregunta_del_usuario
    assert pregunta_del_usuario(CONTEXTO_E25) == "¿Qué categoría vendió más unidades en 2025 y en qué región?"
    assert pregunta_del_usuario("  ¿Ventas de 2024?  ") == "¿Ventas de 2024?"


def test_el_agente_sql_recibe_la_pregunta_original_aunque_la_tool_corra_en_otro_hilo(monkeypatch):
    # create_agent ejecuta las tools con ToolNode, que puede usar otro hilo: el ContextVar tiene que llegar.
    from langchain_core.messages import AIMessage
    from langgraph.prebuilt import ToolNode
    from etapa2.supply_chain import tools as supply_tools
    recibido = []
    monkeypatch.setattr(supply_tools, "invocar_observado", lambda agente, entrada, nombre: (
        recibido.append(entrada["messages"][0]["content"]) or
        {"messages": [AIMessage(content="Tabla por región")]}))
    marca = supply_tools.PREGUNTA_ORIGINAL.set(supply_tools.pregunta_del_usuario(CONTEXTO_E25))
    try:
        from langgraph.graph import END, START, MessagesState, StateGraph
        grafo = StateGraph(MessagesState)
        grafo.add_node("tools", ToolNode([supply_tools.consultar_ventas]))
        grafo.add_edge(START, "tools")
        grafo.add_edge("tools", END)
        grafo.compile().invoke({"messages": [AIMessage(content="", tool_calls=[{
            "name": "consultar_ventas", "id": "c1",
            "args": {"pregunta": "Unidades por categoría y por región en 2025"}}])]})
    finally:
        supply_tools.PREGUNTA_ORIGINAL.reset(marca)
    assert "¿Qué categoría vendió más unidades en 2025 y en qué región?" in recibido[0]
    assert "Unidades por categoría y por región en 2025" in recibido[0]


def test_si_la_consulta_es_la_pregunta_no_se_repite(monkeypatch):
    from etapa2.supply_chain import tools as supply_tools
    marca = supply_tools.PREGUNTA_ORIGINAL.set("¿Ventas de 2024?")
    try:
        assert supply_tools.con_pregunta_original("¿Ventas de 2024?") == "¿Ventas de 2024?"
    finally:
        supply_tools.PREGUNTA_ORIGINAL.reset(marca)
    assert supply_tools.con_pregunta_original("Otra consulta") == "Otra consulta"   # sin pregunta original
