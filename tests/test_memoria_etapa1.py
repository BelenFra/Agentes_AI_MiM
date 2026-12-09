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


GUARDAR = {"relacion": "continuacion", "modo": "pieza", "pedido_resuelto": "Push sobre aires",
           "guardar_ahora": True, "evidencia_guardado": "Guardala"}
PREVIO_CON_PIEZA = {"pedido": "Push sobre aires", "modo": "pieza", "fuentes_usuario": ["Push sobre aires"],
                    "pieza": "Título: Calor\nTexto: Mirá los aires en la app.",
                    "metadatos": {"canal": "Push", "segmento": "Recurrentes", "titulo": "Push aires"}}


def test_guardala_guarda_la_pieza_que_se_mostro(llamadas):
    # 2026-12-08: "Guardala" volvía a correr el pipeline y se guardaba otra versión.
    llamadas["poner_resolucion"](GUARDAR)
    _, contexto = memoria.responder_con_memoria("Sí, guardala tal cual.", dict(PREVIO_CON_PIEZA))
    pedido, opciones = llamadas["responder"][0]
    assert opciones["pieza_existente"] == PREVIO_CON_PIEZA["pieza"] and opciones["quiere_guardar"]
    assert opciones["metadatos_pieza"]["canal"] == "Push" and pedido == "Push sobre aires"
    assert contexto["pieza"] == PREVIO_CON_PIEZA["pieza"]


def test_guardar_con_cambios_o_datos_nuevos_vuelve_a_redactar(llamadas):
    llamadas["poner_resolucion"](GUARDAR)
    for mensaje in ("Guardala pero más corta", "Vale hasta el 31/12. Guardalo."):
        memoria.responder_con_memoria(mensaje, dict(PREVIO_CON_PIEZA))
    assert all("pieza_existente" not in opciones for _, opciones in llamadas["responder"])


def test_la_pieza_mostrada_queda_en_el_contexto(monkeypatch):
    monkeypatch.setattr(memoria.agentes, "responder", lambda pedido, **_: {
        "respuesta": "…", "detalle": [], "modo": "pieza", "pieza": "Texto", "metadatos": {"canal": "Push"}})
    _, contexto = memoria.responder_con_memoria("Armá un push sobre aires", None)
    assert contexto["pieza"] == "Texto" and contexto["metadatos"] == {"canal": "Push"}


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


def test_guardala_sola_usa_el_pedido_anterior(monkeypatch):
    # 2026-12-08: con "Guardala." el LLM devolvió el pedido resuelto vacío y la app no guardaba.
    import json
    import common.config
    from etapa1 import resolvedor
    datos = {"relacion": "continuacion", "modo": "consulta", "guardar_ahora": True,
             "evidencia_guardado": "Guardala", "pedido_resuelto": ""}

    class LLM:
        def bind(self, **_):
            return self

        def invoke(self, _):
            return type("R", (), {"content": json.dumps(datos)})()
    monkeypatch.setattr(common.config, "crear_llm", lambda **_: LLM())
    previo = "Armá un push para clientes Recurrentes sobre aires acondicionados."
    resolucion = resolvedor.resolver_turno(previo, "Marketing", "pieza", "Guardala.")
    assert resolucion["pedido_resuelto"] == previo and resolucion["guardar_ahora"]
    assert resolucion["modo"] == "pieza"
    # Sin pedido de guardado, un pedido vacío sigue siendo un error.
    datos.update(guardar_ahora=False, evidencia_guardado="")
    with pytest.raises(ValueError, match="Falta el pedido resuelto"):
        resolvedor.resolver_turno(previo, "Marketing", "pieza", "Mejorala.")


def test_el_link_con_punto_final_no_se_toma_como_otro_link(monkeypatch):
    # Seguimiento de la consulta 3 (2026-12-08): "hornero.com.ar/bases. Guardalo" en el mensaje y
    # "hornero.com.ar/bases" en el pedido resuelto; el control lo rechazaba como link no aportado.
    import json
    import common.config
    from etapa1 import resolvedor
    datos = {"relacion": "continuacion", "modo": "pieza", "guardar_ahora": True,
             "evidencia_guardado": "Guardalo",
             "pedido_resuelto": "WhatsApp para Nuevos con 15% en Cocina, vigencia del 1 al 31 de "
                                "diciembre de 2026, bases en hornero.com.ar/bases"}

    class LLM:
        def bind(self, **_):
            return self

        def invoke(self, _):
            return type("R", (), {"content": json.dumps(datos)})()
    monkeypatch.setattr(common.config, "crear_llm", lambda **_: LLM())
    resolucion = resolvedor.resolver_turno(
        "Proponé un mensaje de WhatsApp para clientes Nuevos con un 15% de descuento en Cocina y guardalo.",
        "Marketing", "pieza",
        "La vigencia es del 1 al 31 de diciembre de 2026 y las bases están en hornero.com.ar/bases. Guardalo.")
    assert resolucion["pedido_resuelto"].endswith("hornero.com.ar/bases")
    # Un link que el usuario no dio se sigue rechazando, y el error dice cuál.
    datos["pedido_resuelto"] += " y la tienda en hornero.com.ar/cocina"
    with pytest.raises(ValueError, match="hornero.com.ar/cocina"):
        resolvedor.resolver_turno("WhatsApp 15% Cocina", "Marketing", "pieza",
                                  "Las bases están en hornero.com.ar/bases. Guardalo.")
