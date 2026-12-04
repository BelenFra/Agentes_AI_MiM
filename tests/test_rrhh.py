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
