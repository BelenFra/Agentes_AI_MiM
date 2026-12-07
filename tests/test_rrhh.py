"""
test_rrhh.py: pruebas del área de RRHH, con pytest. Desde la raíz del repo, con el venv activado.

Pruebas de las tools SIN LLM (no gastan cupo de Groq):
    pytest tests/test_rrhh.py

Pruebas con el agente entero: GASTAN CUPO DE GROQ, por eso están apagadas por defecto y se
prenden con la variable de entorno CORRER_GROQ. Correr de a una consulta con -k:
    $env:CORRER_GROQ = "1"; pytest tests/test_rrhh.py -k consulta_4 -s
(-s muestra la respuesta del agente; sin -s, pytest la oculta si la prueba pasa.)
Al terminar, apagarlas en esa terminal con:  Remove-Item Env:CORRER_GROQ

Los valores esperados se calcularon con pandas y con SQL directo (ver DECISIONES.md). Los datos
son fijos, así que si un número cambia, algo se rompió (o se reentrenó el modelo).
Las pruebas con el agente revisan que haya usado las tools correctas y que la respuesta tenga
los datos clave. No comparan el texto exacto: el LLM redacta distinto cada vez.
"""

import os
import time

import pytest

from etapa2.rrhh.tools import (DB_EMPLEADOS, buscar_en_manual, empleados_en_riesgo,
                               factores_de_renuncia, simular_escenario)

# --------------------------------------------------------------------------
# 1. Tools, sin LLM
# --------------------------------------------------------------------------


def test_manual_consulta_2():
    assert "hasta 3 días por semana" in buscar_en_manual.invoke({"consulta": "días de trabajo remoto"})
    assert "$25.000" in buscar_en_manual.invoke({"consulta": "reintegro de internet"})


def test_politica_compuesta_preserva_fuentes_de_ambos_temas(monkeypatch):
    from langchain_core.messages import AIMessage, ToolMessage
    from etapa2.rrhh import agentes as agente_rrhh

    mensajes = []

    def invocar(_, texto):
        mensajes.append(texto)
        llamadas = [{"name": "buscar_en_manual", "args": {"consulta": tema}, "id": str(i)}
                    for i, tema in enumerate(("trabajo remoto", "reintegro de internet"))]
        return "Respuesta fundamentada", {"messages": [AIMessage(content="", tool_calls=llamadas),
            *[ToolMessage(content=f"Fuente de {tc['args']['consulta']}", name=tc["name"],
                          tool_call_id=tc["id"]) for tc in llamadas],
            AIMessage(content="Respuesta fundamentada")]}

    monkeypatch.setattr(agente_rrhh, "invocar", invocar)
    salida = agente_rrhh.responder(
        "¿Cuántos días puedo trabajar remoto y cómo pido el reintegro de internet?")
    assert mensajes == ["¿Cuántos días puedo trabajar remoto y cómo pido el reintegro de internet?"]
    assert len([paso for paso in salida["detalle"] if "buscar_en_manual" in paso["titulo"]]) == 2
    assert len(salida["evidencias"]) == 2


def test_sql_consulta_3():
    area = DB_EMPLEADOS.run("SELECT area, ROUND(AVG(renuncio)*100,1) t FROM empleados "
                            "GROUP BY area ORDER BY t DESC LIMIT 1")
    centro = DB_EMPLEADOS.run("SELECT centro, ROUND(AVG(renuncio)*100,1) t FROM empleados "
                              "GROUP BY centro ORDER BY t DESC LIMIT 1")
    assert "Atención al cliente" in area and "40.0" in area
    assert "CD Córdoba" in centro and "43.1" in centro


def test_base_en_solo_lectura():
    with pytest.raises(Exception, match="readonly"):
        DB_EMPLEADOS.run("DELETE FROM empleados")
    assert DB_EMPLEADOS.run("SELECT COUNT(*) FROM empleados") == "[(2000,)]"


def test_empleados_en_riesgo_lista_completa():
    resultado = empleados_en_riesgo.invoke({"umbral": 0.7})
    assert "En riesgo (probabilidad >= 70%): 20" in resultado
    assert "Lista completa (20 empleados)" in resultado
    assert resultado.count("- Empleado ") == 20


def test_empleados_en_riesgo_tope_de_lista():
    # Con 0,5 son 123: se muestran los 50 más altos y se avisa
    resultado = empleados_en_riesgo.invoke({"umbral": 0.5})
    assert "quedan 73 más" in resultado and resultado.count("- Empleado ") == 50


def test_factores_consulta_4():
    factores = factores_de_renuncia.invoke({"variable": "todas"})
    assert factores.count("importancia") == 14   # el encabezado + las 13 variables
    assert factores.index("sueldo contra el mercado") < factores.index("meses sin aumento")
    assert "distancia al trabajo" in factores_de_renuncia.invoke({"variable": "distancia_km"})


def test_simular_consulta_4():
    escenario = simular_escenario.invoke({"variable": "sueldo_vs_mercado_pct", "cambio": 10})
    assert "20 antes -> 9 después" in escenario and "Dejan de estar en riesgo: 11" in escenario


def test_simular_horas_extra_en_porcentaje():
    escenario = simular_escenario.invoke({"variable": "horas_extra_mes", "cambio": -50,
                                          "tipo": "porcentaje"})
    assert "Dejan de estar en riesgo: 14" in escenario


def test_probabilidad_individual_no_confunde_importancia_global():
    from etapa2.rrhh.tools import probabilidad_empleado

    ficha = probabilidad_empleado.invoke({"id_empleado": 1001})
    assert ficha["probabilidad_pct"] > ficha["umbral_pct"]
    assert ficha["datos_observados"]["sueldo_vs_mercado_pct"] == -35
    assert "No hay atribuciones individuales" in ficha["limite"]
    assert "error" in probabilidad_empleado.invoke({"id_empleado": -1})


def test_respuesta_individual_sale_de_tool_y_no_de_atribucion_inventada(monkeypatch):
    import json
    from langchain_core.messages import AIMessage, ToolMessage
    from etapa2.rrhh import agentes as agente_rrhh
    from etapa2.rrhh.tools import probabilidad_empleado

    ficha = probabilidad_empleado.invoke({"id_empleado": 1001})
    resultado = {"messages": [ToolMessage(content=json.dumps(ficha),
                                           tool_call_id="individual",
                                           name="probabilidad_empleado"),
                            AIMessage(content="El clima explica exactamente el 50% del riesgo.")]}
    monkeypatch.setattr(agente_rrhh, "invocar", lambda *_: (
        resultado["messages"][-1].content, resultado))
    salida = agente_rrhh.responder("¿Cuál es la probabilidad del empleado 1001?")
    assert "76" in salida["respuesta"]
    assert "No hay una atribución individual calculada" in salida["respuesta"]
    assert "50%" not in salida["respuesta"]


def test_escenario_preserva_poblacion_y_umbral_de_tool(monkeypatch):
    from langchain_core.messages import AIMessage, ToolMessage
    from etapa2.rrhh import agentes as agente_rrhh

    escenario = simular_escenario.invoke({"variable": "sueldo_bruto", "cambio": 10,
                                          "tipo": "porcentaje"})
    resultado = {"messages": [ToolMessage(content=escenario, tool_call_id="s1",
                                           name="simular_escenario"),
                            AIMessage(content="Se evitaron 50 renuncias.")]}
    monkeypatch.setattr(agente_rrhh, "invocar", lambda *_: (
        resultado["messages"][-1].content, resultado))
    salida = agente_rrhh.responder("¿Qué pasa si subimos los sueldos 10%?")
    assert "1434 empleados" in salida["respuesta"]
    assert "20 antes -> 8 después" in salida["respuesta"]
    assert "Se evitaron 50" not in salida["respuesta"]


def test_sql_rrhh_muestra_resultado_de_tool_no_cifra_inventada(monkeypatch):
    from langchain_core.messages import AIMessage, ToolMessage
    from etapa2.rrhh import agentes as agente_rrhh

    resultado = {"messages": [ToolMessage(
        content="Atención al cliente: 40,0%.\nSQL: SELECT ...", tool_call_id="sql",
        name="consultar_empleados"), AIMessage(content="La tasa es 80%.")]}
    monkeypatch.setattr(agente_rrhh, "invocar", lambda *_: (
        resultado["messages"][-1].content, resultado))
    salida = agente_rrhh.responder("¿Qué área tiene mayor tasa de renuncia?")
    assert "40,0%" in salida["respuesta"]
    assert "80%" not in salida["respuesta"]
    assert "SQL:" not in salida["respuesta"]


def test_factores_rrhh_salen_de_tool_no_de_explica_causal_inventada(monkeypatch):
    from langchain_core.messages import AIMessage, ToolMessage
    from etapa2.rrhh import agentes as agente_rrhh

    factores = factores_de_renuncia.invoke({"variable": "todas"})
    resultado = {"messages": [ToolMessage(content=factores, tool_call_id="factores",
                                            name="factores_de_renuncia"),
                            AIMessage(content="El sueldo causa el 100% de las renuncias.")]}
    monkeypatch.setattr(agente_rrhh, "invocar", lambda *_: (
        resultado["messages"][-1].content, resultado))
    salida = agente_rrhh.responder("¿Qué factores explican más las renuncias?")
    assert "sueldo contra el mercado" in salida["respuesta"]
    assert "no es una contribución individual" in salida["respuesta"]
    assert "causa el 100%" not in salida["respuesta"]


# --------------------------------------------------------------------------
# 2. Consultas con el agente entero (GASTAN CUPO DE GROQ)
# --------------------------------------------------------------------------
# (pregunta, tools que tiene que usar, textos que tiene que tener la respuesta).
# Cada elemento de textos es una tupla de variantes: alcanza con que aparezca una.
CONSULTAS = {
    "consulta_2": ("¿Cuántos días por semana puedo trabajar remoto y cómo pido el reintegro de "
                   "internet?", {"buscar_en_manual"},
                   [("3 días", "tres días"),("25.000",), ("Mi Hornero",)]),
    "consulta_3": ("¿Qué área tiene la mayor tasa de renuncia? ¿Y qué centro?",
                   {"consultar_empleados"}, [("Atención al cliente",), ("Córdoba",)]),
    "consulta_4": ("¿Qué factores explican más las renuncias? ¿Cuántos empleados en riesgo "
                   "dejarían de estarlo si acercamos los sueldos 10 puntos al mercado?",
                   {"factores_de_renuncia", "simular_escenario"},
                   [("sueldo",), ("clima",), ("11",)]),
    # Consultas propias
    "propia_horas_extra": ("Si bajamos las horas extra a la mitad, ¿cuántos empleados dejan de "
                           "estar en riesgo de renunciar?", {"simular_escenario"}, [("14",)]),
    "propia_sin_politica": ("¿Hornero me reintegra el costo del celular?",   # no inventar
                            {"buscar_en_manual"}, [("no ", "No ")]),
    "propia_fuera_de_alcance": ("¿Quién ganó el Mundial 2022?", set(), [("alcance",)]),
}


@pytest.mark.skipif(not os.getenv("CORRER_GROQ"),
                    reason="Gasta cupo de Groq: prender con $env:CORRER_GROQ = '1'")
@pytest.mark.parametrize("clave", list(CONSULTAS))
def test_agente(clave):
    from etapa2.rrhh.agentes import responder   # se importa solo si la prueba corre

    pregunta, tools_esperadas, textos = CONSULTAS[clave]
    inicio = time.perf_counter()
    salida = responder(pregunta)
    usadas = {p["titulo"].removeprefix("Tool llamada: ") for p in salida["detalle"]
              if p["titulo"].startswith("Tool llamada")}
    print(f"\n[{clave}] {time.perf_counter() - inicio:.1f} s | tools: {sorted(usadas)}\n"
          f"{salida['respuesta']}")

    if tools_esperadas:
        assert tools_esperadas <= usadas, f"Faltan tools: {tools_esperadas - usadas}"
    else:
        assert not usadas, f"No tenía que usar tools y usó {usadas}"
    # Se compara sin negritas (**3** días) y con espacios normales: el LLM varía el formato
    texto = salida["respuesta"].replace("**", "").replace(" ", " ").replace(" ", " ")
    for variantes in textos:
        assert any(v in texto for v in variantes), f"Falta en la respuesta: {variantes}"
    assert "【" not in texto, "Quedaron marcas de cita de gpt-oss en la respuesta"
