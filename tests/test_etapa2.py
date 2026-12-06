"""Orquestador y app de Etapa 2 sin invocaciones de Groq."""

import pytest
from pathlib import Path

from etapa2 import agentes, tools


@pytest.mark.parametrize(("pregunta", "area"), [
    ("Armá un post de Instagram para clientes Premium sobre aires acondicionados", "Marketing"),
    ("¿Qué factores explican más las renuncias?", "RRHH"),
    ("¿Cuántos días puedo trabajar remoto y cómo pido un reintegro?", "RRHH"),
    ("¿Qué categoría vendió más unidades en 2025 y en qué región?", "Supply Chain"),
    ("Si el precio del cobre sube 20%, ¿cuánto caerían las ventas de Electro?", "Supply Chain"),
    ("¿Cuántos aires acondicionados esperamos vender la semana que viene en Cuyo?", "Supply Chain"),
    ("¿Cómo afecta el clima laboral a los empleados?", "RRHH"),
    ("¿Quién ganó el Mundial 2022?", None),
    ("¿Qué dicen las ventas y las renuncias?", "Ambigua"),
])
def test_clasificacion(pregunta, area):
    assert tools.decidir_area(pregunta) == area


def test_orquestador_delega_y_preserva_detalle(monkeypatch):
    llamadas = []

    def especialista(area, pregunta):
        llamadas.append((area, pregunta))
        return {"respuesta": f"Respuesta de {area}",
                "detalle": [{"titulo": "Tool llamada: ejemplo", "contenido": "dato 42"}]}

    monkeypatch.setattr(agentes, "delegar", especialista)
    salida = agentes.responder("¿Qué categoría vendió más unidades en 2025?")
    assert llamadas == [("Supply Chain", "¿Qué categoría vendió más unidades en 2025?")]
    assert salida["respuesta"] == "Respuesta de Supply Chain"
    assert salida["detalle"][0] == {"titulo": "Delegado a", "contenido": "Supply Chain"}
    assert salida["detalle"][1]["contenido"] == "dato 42"
    assert salida["detalle"][-1]["titulo"] == "Tiempo total de respuesta (Etapa 2)"


def test_orquestador_dos_pedidos_separados(monkeypatch):
    llamadas = []

    def especialista(area, pregunta):
        llamadas.append(area)
        return {"respuesta": area, "detalle": []}

    monkeypatch.setattr(agentes, "delegar", especialista)
    salida = agentes.responder("¿Cuántos empleados renunciaron? ¿Qué categoría vendió más?")
    assert llamadas == ["RRHH", "Supply Chain"]
    assert "RRHH: RRHH" in salida["respuesta"]
    assert "Supply Chain: Supply Chain" in salida["respuesta"]


def test_orquestador_rechaza_sin_delegar(monkeypatch):
    monkeypatch.setattr(agentes, "delegar", lambda *_: pytest.fail("No debía delegar"))
    assert "fuera de alcance" in agentes.responder("¿Quién ganó el Mundial 2022?")["respuesta"]
    assert "Separá" in agentes.responder("¿Qué dicen las ventas y las renuncias?")["respuesta"]
    assert "Escribí" in agentes.responder(" ")["respuesta"]


def test_orquestador_fallo_especialista_sin_cifras(monkeypatch):
    def falla(*_):
        raise RuntimeError("Especialista inaccesible")

    monkeypatch.setattr(agentes, "delegar", falla)
    salida = agentes.responder("¿Qué ventas hubo?")
    assert "No pude" in salida["respuesta"]
    assert not any(c.isdigit() for c in salida["respuesta"])
    assert salida["detalle"][1]["titulo"] == "Error"


def test_app_permite_seguir_tras_sugerencia(monkeypatch):
    from streamlit.testing.v1 import AppTest

    monkeypatch.setattr(agentes, "responder", lambda _pregunta: {
        "respuesta": "Respuesta simulada", "detalle": [],
    })
    app = AppTest.from_file(Path(__file__).resolve().parent.parent / "etapa2" / "main.py",
                            default_timeout=20).run()
    app.button[3].click().run()
    assert not app.exception
    assert len(app.chat_input) == 1
    app.chat_input[0].set_value("Otra pregunta").run()
    assert not app.exception
    assert len(app.chat_message) == 4
