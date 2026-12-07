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
import re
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


def filas_de_empleados(resultado: str) -> int:
    # Cada fila de la lista empieza con "- <id> |", por ejemplo "- 1330 | Operaciones | ..."
    return len(re.findall(r"^- \d+ \|", resultado, flags=re.MULTILINE))


def test_empleados_en_riesgo_lista_completa():
    # Umbral por defecto (0,6): 57 empleados, entran todos en la lista
    resultado = empleados_en_riesgo.invoke({})
    assert "En riesgo (probabilidad >= 60%): 57" in resultado
    assert "Lista completa (57 empleados)" in resultado and filas_de_empleados(resultado) == 57
    # La lista tiene que ser corta: entra en el contexto del LLM sin pasar el límite de Groq
    assert len(resultado) < 4500


def test_empleados_en_riesgo_tope_de_lista():
    # Con 0,5 son 123: se muestran los 60 más altos y se avisa
    resultado = empleados_en_riesgo.invoke({"umbral": 0.5})
    assert "quedan 63 más" in resultado and filas_de_empleados(resultado) == 60


def test_factores_consulta_4():
    factores = factores_de_renuncia.invoke({"variable": "todas"})
    assert factores.count("importancia") == 14   # el encabezado + las 13 variables
    assert factores.index("sueldo contra el mercado") < factores.index("meses sin aumento")
    assert "distancia al trabajo" in factores_de_renuncia.invoke({"variable": "distancia_km"})


def test_simular_consulta_4():
    escenario = simular_escenario.invoke({"variable": "sueldo_vs_mercado_pct", "cambio": 10})
    assert "57 antes -> 29 después" in escenario and "Dejan de estar en riesgo: 28" in escenario


def test_simular_horas_extra_en_porcentaje():
    escenario = simular_escenario.invoke({"variable": "horas_extra_mes", "cambio": -50,
                                          "tipo": "porcentaje"})
    assert "Dejan de estar en riesgo: 41" in escenario


# --------------------------------------------------------------------------
# 1b. Casos borde de las tools (sin LLM)
# Si el LLM arma mal una llamada, la tool tiene que devolver un mensaje claro, nunca romperse.
# --------------------------------------------------------------------------

@pytest.mark.parametrize("umbral", [0, -0.2, 150])
def test_umbral_invalido_devuelve_mensaje(umbral):
    assert empleados_en_riesgo.invoke({"umbral": umbral}).startswith("Umbral inválido")
    assert simular_escenario.invoke({"variable": "horas_extra_mes", "cambio": -5,
                                     "umbral": umbral}).startswith("Umbral inválido")


def test_umbral_como_porcentaje():
    # El LLM a veces pasa "70" queriendo decir 70%: se interpreta así y se avisa
    resultado = empleados_en_riesgo.invoke({"umbral": 70})
    assert "se interpretó como 70%" in resultado and "En riesgo (probabilidad >= 70%): 20" in resultado


def test_umbral_sin_nadie_en_riesgo():
    assert "La más alta es 87%" in empleados_en_riesgo.invoke({"umbral": 0.95})


def test_escenarios_imposibles():
    assert "no hay nada que simular" in simular_escenario.invoke(
        {"variable": "horas_extra_mes", "cambio": 0})
    assert "no es un escenario posible" in simular_escenario.invoke(
        {"variable": "sueldo_bruto", "cambio": -100, "tipo": "porcentaje"})


def test_limites_de_escala():
    # Clima +3: casi todos chocan con el máximo de la escala (5) y se avisa
    resultado = simular_escenario.invoke({"variable": "satisfaccion_clima", "cambio": 3})
    assert "llegaron al límite posible de la variable (5)" in resultado


def test_aviso_de_extrapolacion():
    # +20 años de antigüedad saca a la mayoría del rango de entrenamiento (0,1 a 22,7 años)
    resultado = simular_escenario.invoke({"variable": "antiguedad_anios", "cambio": 20})
    assert "ATENCIÓN" in resultado and "extrapola" in resultado
    # Acercar sueldos 10 puntos no saca a nadie del rango: no hay aviso
    assert "ATENCIÓN" not in simular_escenario.invoke({"variable": "sueldo_vs_mercado_pct",
                                                       "cambio": 10})


def test_bajar_sueldo_sube_el_riesgo_y_no_usa_el_tope():
    resultado = simular_escenario.invoke({"variable": "sueldo_vs_mercado_pct", "cambio": -10})
    assert "sin superarlo" not in resultado   # el tope en 0 es solo para acercar al mercado
    assert "Dejan de estar en riesgo: 0" in resultado and "57 antes -> 135 después" in resultado
    bajar_bruto = simular_escenario.invoke({"variable": "sueldo_bruto", "cambio": -20,
                                            "tipo": "porcentaje"})
    assert "Bajar el sueldo bruto también empeora" in bajar_bruto


def test_variable_inexistente_no_rompe_al_agente():
    # Con un modelo SIMULADO (sin Groq) que pide simular una variable que no existe: LangChain le
    # devuelve el error de validación al LLM como mensaje, y el agente sigue.
    from langchain.agents import create_agent
    from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
    from langchain_core.messages import AIMessage

    class ModeloSimulado(GenericFakeChatModel):
        def bind_tools(self, tools, **kwargs):
            return self

    pedido_malo = AIMessage(content="", tool_calls=[{
        "name": "simular_escenario", "args": {"variable": "edad", "cambio": 1},
        "id": "1", "type": "tool_call"}])
    modelo = ModeloSimulado(messages=iter([pedido_malo, AIMessage(content="listo")]))
    agente = create_agent(model=modelo, tools=[simular_escenario])
    mensajes = agente.invoke({"messages": [{"role": "user", "content": "x"}]})["messages"]
    error = [m for m in mensajes if m.type == "tool"][0].content
    assert "Input should be" in error and mensajes[-1].content == "listo"


# --------------------------------------------------------------------------
# 1c. Utilidades genéricas (las que se pasan a common/ al unificar), con datos chiquitos
# --------------------------------------------------------------------------

def test_aplicar_escenario_topes():
    import pandas as pd
    from etapa2.rrhh.ml_utils import aplicar_escenario

    datos = pd.DataFrame({"pct": [-35.0, -4.0, 12.0]})
    # +10 con tope en 0: -35 -> -25, -4 -> 0, +12 queda igual (no empeora a quien ya estaba arriba)
    assert aplicar_escenario(datos, "pct", 10, maximo=0)["pct"].tolist() == [-25, 0, 12]
    # -10 con piso en 0 (ej.: horas extra): 5 -> 0; -3 (ya abajo del piso) queda igual
    datos = pd.DataFrame({"h": [5.0, 30.0, -3.0]})
    assert aplicar_escenario(datos, "h", -10, minimo=0)["h"].tolist() == [0, 20, -3]
    # Porcentaje: cobre +20%
    datos = pd.DataFrame({"cobre": [10000.0]})
    assert aplicar_escenario(datos, "cobre", 20, tipo="porcentaje")["cobre"].tolist() == [12000]
    # No modifica los datos originales
    assert datos["cobre"].tolist() == [10000]
    with pytest.raises(ValueError):
        aplicar_escenario(datos, "no_existe", 1)


def test_guardar_y_cargar_modelo(tmp_path):
    from etapa2.rrhh.ml_utils import cargar_modelo, guardar_modelo

    ruta = guardar_modelo({"es": "un modelo"}, tmp_path / "m.joblib", variables=["a", "b"])
    cargado = cargar_modelo(ruta)
    assert cargado["modelo"] == {"es": "un modelo"} and cargado["variables"] == ["a", "b"]
    assert "fecha" in cargado
    with pytest.raises(FileNotFoundError):
        cargar_modelo(tmp_path / "no_existe.joblib")


def test_sql_utils_solo_lectura(tmp_path):
    from etapa2.rrhh.sql_utils import abrir_solo_lectura, crear_base_sqlite

    csv = tmp_path / "datos.csv"
    csv.write_text("x,y\n1,Si\n2,No\n", encoding="utf-8")
    ruta = crear_base_sqlite(csv, tmp_path / "datos.db", "t",
                             preparar=lambda d: d.assign(y=(d["y"] == "Si").astype(int)))
    db = abrir_solo_lectura(ruta)
    assert db.run("SELECT SUM(y) FROM t") == "[(1,)]"
    for orden in ["DELETE FROM t", "DROP TABLE t", "INSERT INTO t VALUES (3, 1)",
                  "UPDATE t SET y = 0"]:
        with pytest.raises(Exception, match="readonly"):
            db.run(orden)
    assert db.run("SELECT COUNT(*) FROM t") == "[(2,)]"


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
    assert "57 antes -> 21 después" in salida["respuesta"]   # umbral 0,6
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
                   [("sueldo",), ("clima",), ("28",)]),
    # Consultas propias
    "propia_horas_extra": ("Si bajamos las horas extra a la mitad, ¿cuántos empleados dejan de "
                           "estar en riesgo de renunciar?", {"simular_escenario"}, [("41",)]),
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
