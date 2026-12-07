"""Consultas SQL de Supply Chain. Las pruebas con Groq están apagadas por defecto."""

import os

import joblib
import numpy as np
import pandas as pd
import pytest
from langchain_core.messages import AIMessage, ToolMessage

from common.config import RUTA_DATOS
from etapa2.supply_chain.modelo_ventas import VARIABLES, predecir
from etapa2.supply_chain.escenarios import (
    interpretar_modelo_ventas, predecir_ventas_semana, simular,
)
from etapa2.supply_chain.clima import (
    _extraer_json, proxima_semana, pronosticar_ventas, clima_semanal_csv,
)
from etapa2.supply_chain.tools import DB_VENTAS, RUTA_DB


def test_ventas_2025_categoria_y_region():
    categoria = DB_VENTAS.run(
        "SELECT categoria, SUM(unidades_vendidas) AS unidades "
        "FROM ventas WHERE semana >= '2025-01-01' AND semana < '2026-01-01' "
        "GROUP BY categoria ORDER BY unidades DESC LIMIT 1"
    )
    region = DB_VENTAS.run(
        "SELECT region, SUM(unidades_vendidas) AS unidades "
        "FROM ventas WHERE semana >= '2025-01-01' AND semana < '2026-01-01' "
        "AND categoria = 'Electro' "
        "GROUP BY region ORDER BY unidades DESC LIMIT 1"
    )
    assert categoria == "[('Electro', 179728)]"
    assert region == "[('AMBA', 74894)]"


def test_ventas_base_completa_y_solo_lectura():
    assert RUTA_DB.exists()
    assert DB_VENTAS.run("SELECT COUNT(*) FROM ventas") == "[(7200,)]"
    with pytest.raises(Exception, match="readonly"):
        DB_VENTAS.run("DELETE FROM ventas")
    assert DB_VENTAS.run("SELECT COUNT(*) FROM ventas") == "[(7200,)]"


def test_modelo_ventas_guardado_acepta_escenarios():
    paquete = joblib.load(RUTA_DB.parent / "modelo_ventas.joblib")
    datos = pd.read_csv(RUTA_DATOS / "etapa2" / "ventas.csv").tail(36)
    base = predecir(paquete["modelo"], datos)
    escenario = datos.copy()
    escenario["precio_cobre_usd_ton"] *= 1.20
    modificado = predecir(paquete["modelo"], escenario)
    assert paquete["variables"] == VARIABLES
    assert len(base) == len(modificado) == 36
    assert np.isfinite(base).all() and np.isfinite(modificado).all()
    assert (base >= 0).all() and (modificado >= 0).all()


def test_simulacion_cobre_2026_y_limites():
    resultado = simular("precio_cobre_usd_ton", 20)
    assert resultado["semanas"] == 43
    assert resultado["porcentaje_fuera_de_rango"] > 0
    assert "Electro" in resultado["categorias"]
    assert "Aires acondicionados" in resultado["categorias"]
    assert resultado["categorias"]["Electro"]["unidades_base"] > 0
    assert "no efecto causal" in resultado["advertencia"]
    with pytest.raises(ValueError, match="Variable no simulable"):
        simular("unidades_vendidas", 20)
    with pytest.raises(ValueError, match="negativos"):
        simular("precio_cobre_usd_ton", -120)


def test_prediccion_semanal_e_interpretacion():
    pronostico = predecir_ventas_semana.invoke({
        "semana": "2026-11-02", "region": "Cuyo", "categoria": "Aires acondicionados",
        "temperatura_media_c": 24, "lluvia_mm": 5, "precio_cobre_usd_ton": 15000,
    })
    assert pronostico["unidades_predichas"] >= 0
    assert "precio_cobre_usd_ton" in pronostico["variables_fuera_de_rango"]
    interpretacion = interpretar_modelo_ventas.invoke({})
    assert interpretacion["modelo"] == "lightgbm"
    assert "no indica dirección" in interpretacion["lectura"].lower()


def test_pronostico_csv_fechado_y_cobre_observado():
    resultado = pronosticar_ventas("Cuyo", "Aires acondicionados", "2026-11-16", "csv")
    assert resultado["semana"] == "2026-11-16"
    assert resultado["unidades_predichas"] >= 0
    assert resultado["clima"]["dias"] == 7
    assert resultado["supuesto_cobre"]["precio_usd_ton"] == 9470
    assert resultado["supuesto_cobre"]["fecha_ultimo_dato"] == "2026-10-26"
    with pytest.raises(ValueError, match="no cubre"):
        pronosticar_ventas("Cuyo", "Aires acondicionados", "2026-12-07", "csv")


def test_parseo_mcp_y_proxima_semana():
    from datetime import date
    assert proxima_semana(date(2026, 12, 6))[0] == date(2026, 12, 7)
    assert _extraer_json('instrucciones\\n{"weather_data": [{"temperature_c": 22}]}\\nfinal') == {
        "weather_data": [{"temperature_c": 22}]
    }


def test_agente_supply_contrato_y_acceso(monkeypatch):
    from etapa2.supply_chain import agentes

    assert {t.name for t in agentes.HERRAMIENTAS_SUPPLY} == {
        "consultar_ventas", "simular_escenario_ventas", "interpretar_modelo_ventas",
        "predecir_ventas_semana", "pronosticar_ventas_con_clima",
    }
    resultado = {"messages": [
        AIMessage(content="", tool_calls=[{"name": "simular_escenario_ventas",
                                           "args": {"variable": "precio_cobre_usd_ton", "cambio": 20},
                                           "id": "t1"}]),
        ToolMessage(content='{"Electro": {"cambio_pct": -3}}', tool_call_id="t1"),
        AIMessage(content="Bajarían 3%【1†L1-L2】."),
    ]}
    monkeypatch.setattr(agentes, "_invocar", lambda pregunta: (resultado["messages"][-1].content,
                                                           resultado))
    salida = agentes.responder("¿Qué pasa con el cobre?")
    assert "No pude verificar" in salida["respuesta"]
    assert "3%" not in salida["respuesta"]  # no repite cifras sin evidencia válida
    assert salida["estado"] == "error"
    assert salida["detalle"][0]["titulo"] == "Tool llamada: simular_escenario_ventas"
    assert "Electro" in salida["detalle"][0]["contenido"]
    assert "Tiempo de respuesta" in salida["detalle"][-1]["titulo"]


def test_agente_supply_errores_sin_inventar(monkeypatch):
    from etapa2.supply_chain import agentes

    assert agentes.responder("   ")["detalle"] == []

    def falla(_pregunta):
        raise RuntimeError("MCP sin conexión")

    monkeypatch.setattr(agentes, "_invocar", falla)
    salida = agentes.responder("¿Cuántos aires venderemos?")
    assert "No pude" in salida["respuesta"]
    assert not any(char.isdigit() for char in salida["respuesta"])
    assert salida["detalle"][0]["titulo"] == "Error de herramienta"


@pytest.mark.skipif(not os.getenv("CORRER_GROQ"), reason="Gasta cupo de Groq")
def test_agente_sql_consulta_5():
    from etapa2.supply_chain.tools import consultar_ventas

    respuesta = consultar_ventas.invoke({
        "pregunta": "¿Qué categoría vendió más unidades en 2025 y en qué región?"
    })
    assert "Electro" in respuesta and "AMBA" in respuesta
    assert "179" in respuesta and "74" in respuesta
    assert "SQL:" in respuesta


CONSULTAS_OFICIALES_SUPPLY = {
    "consulta_5": ("¿Qué categoría vendió más unidades en 2025 y en qué región?",
                   "consultar_ventas", ("Electro", "AMBA", "179.728", "74.894")),
    "consulta_6": ("Si el precio del cobre sube 20%, ¿cuánto caerían las ventas de "
                   "Electro y de Aires acondicionados?", "simular_escenario_ventas",
                   ("Electro", "Aires acondicionados", "20")),
    "consulta_7": ("¿Cuántos aires acondicionados esperamos vender la semana que viene "
                   "en Cuyo según el pronóstico?", "pronosticar_ventas_con_clima",
                   ("Cuyo", "cobre")),
}


@pytest.mark.skipif(not os.getenv("CORRER_GROQ"), reason="Reservado para la prueba final integrada")
@pytest.mark.parametrize("clave", list(CONSULTAS_OFICIALES_SUPPLY))
def test_agente_supply_consultas_oficiales(clave):
    from etapa2.supply_chain.agentes import responder

    pregunta, herramienta, textos = CONSULTAS_OFICIALES_SUPPLY[clave]
    salida = responder(pregunta)
    usadas = {paso["titulo"].removeprefix("Tool llamada: ") for paso in salida["detalle"]
              if paso["titulo"].startswith("Tool llamada: ")}
    assert herramienta in usadas
    respuesta = salida["respuesta"].replace("**", "").replace(" ", " ")
    for texto in textos:
        assert texto.lower() in respuesta.lower()
    assert "【" not in respuesta
