"""
Pruebas de la memoria de la app de la etapa 1 (etapa1/memoria.py). No usan Groq: el pipeline y
el resolvedor de turnos se reemplazan por funciones falsas.

Desde la raíz del repo:  pytest tests/test_memoria_etapa1.py
"""

import pytest

from etapa1 import memoria


@pytest.fixture
def llamadas(monkeypatch):
    registro = {"responder": [], "resolver": []}

    def responder(pedido, **opciones):
        registro["responder"].append((pedido, opciones))
        return {"respuesta": f"Pieza para: {pedido}", "detalle": [], "modo": "pieza"}

    monkeypatch.setattr(memoria.agentes, "responder", responder)
    registro["poner_resolucion"] = lambda r: monkeypatch.setattr(
        memoria.resolvedor, "resolver_turno",
        lambda *args: registro["resolver"].append(args) or r)
    return registro


def test_primer_mensaje_no_llama_al_resolvedor(llamadas):
    resultado, contexto = memoria.responder_con_memoria("Armá un push sobre aires", None)
    assert llamadas["resolver"] == []
    assert llamadas["responder"] == [("Armá un push sobre aires", {})]
    assert contexto == {"pedido": "Armá un push sobre aires", "modo": "pieza",
                        "fuentes_usuario": ["Armá un push sobre aires"]}


def test_continuacion_reescribe_el_pedido_y_suma_las_fuentes(llamadas):
    llamadas["poner_resolucion"]({"relacion": "continuacion", "modo": "pieza",
                                  "pedido_resuelto": "Push sobre aires, más corto",
                                  "guardar_ahora": False, "evidencia_guardado": ""})
    previo = {"pedido": "Armá un push sobre aires", "modo": "pieza",
              "fuentes_usuario": ["Armá un push sobre aires"]}
    resultado, contexto = memoria.responder_con_memoria("hacela más corta", previo)
    pedido, opciones = llamadas["responder"][0]
    assert pedido == "Push sobre aires, más corto"
    assert opciones == {"modo": "pieza", "quiere_guardar": False,
                        "datos_confirmados": "Armá un push sobre aires\nhacela más corta"}
    assert contexto["pedido"] == "Push sobre aires, más corto"
    assert resultado["detalle"][0]["titulo"] == "Resolución contextual"


def test_pedido_nuevo_no_hereda_el_anterior(llamadas):
    llamadas["poner_resolucion"]({"relacion": "nuevo", "modo": "pieza", "pedido_resuelto": "",
                                  "guardar_ahora": False, "evidencia_guardado": ""})
    previo = {"pedido": "Push sobre aires", "modo": "pieza", "fuentes_usuario": ["Push sobre aires"]}
    _, contexto = memoria.responder_con_memoria("Un email para Premium", previo)
    assert llamadas["responder"] == [("Un email para Premium", {})]
    assert contexto["fuentes_usuario"] == ["Un email para Premium"]


def test_ambiguo_pregunta_sin_llamar_al_pipeline(llamadas):
    llamadas["poner_resolucion"]({"relacion": "aclarar", "modo": "pieza", "pedido_resuelto": "",
                                  "guardar_ahora": False, "evidencia_guardado": ""})
    previo = {"pedido": "Push sobre aires", "modo": "pieza", "fuentes_usuario": ["Push sobre aires"]}
    resultado, contexto = memoria.responder_con_memoria("y la otra?", previo)
    assert llamadas["responder"] == []
    assert "Aclará" in resultado["respuesta"]
    assert contexto == previo


def test_si_falla_el_resolvedor_no_llama_al_pipeline(llamadas, monkeypatch):
    def falla(*_):
        raise ValueError("El pedido resuelto contiene cifras o enlaces no aportados")
    monkeypatch.setattr(memoria.resolvedor, "resolver_turno", falla)
    previo = {"pedido": "Push sobre aires", "modo": "pieza", "fuentes_usuario": ["Push sobre aires"]}
    resultado, contexto = memoria.responder_con_memoria("con 30% off", previo)
    assert llamadas["responder"] == []
    assert resultado["respuesta"].startswith("No pude interpretar")
    assert contexto == previo


def test_duda_sobre_la_pieza_no_reemplaza_el_pedido(llamadas):
    llamadas["poner_resolucion"]({"relacion": "continuacion", "modo": "consulta",
                                  "pedido_resuelto": "¿Qué legales lleva este WhatsApp?",
                                  "guardar_ahora": False, "evidencia_guardado": ""})
    previo = {"pedido": "WhatsApp con 15% en Cocina", "modo": "pieza",
              "fuentes_usuario": ["WhatsApp con 15% en Cocina"]}
    _, contexto = memoria.responder_con_memoria("¿qué legales lleva?", previo)
    assert contexto == previo


def test_fuera_de_alcance_no_deja_contexto(monkeypatch):
    monkeypatch.setattr(memoria.agentes, "responder", lambda pedido, **_: {
        "respuesta": "Solo puedo ayudarte con piezas de marketing de Hornero.", "detalle": []})
    _, contexto = memoria.responder_con_memoria("¿Quién ganó el Mundial?", None)
    assert contexto is None
