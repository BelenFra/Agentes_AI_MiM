"""Orquestador y app de Etapa 2 sin invocaciones de Groq."""

import pytest
from pathlib import Path
from types import SimpleNamespace
import json

from etapa2 import agentes, contexto, tools


@pytest.mark.parametrize(("pregunta", "area"), [
    ("Armá un post de Instagram para clientes Premium sobre aires acondicionados", "Marketing"),
    ("¿Qué factores explican más las renuncias?", "RRHH"),
    ("¿Cuántos días puedo trabajar remoto y cómo pido un reintegro?", "RRHH"),
    ("¿Qué categoría vendió más unidades en 2025 y en qué región?", "Supply Chain"),
    ("Si el precio del cobre sube 20%, ¿cuánto caerían las ventas de Electro?", "Supply Chain"),
    ("¿Cuántos aires acondicionados esperamos vender la semana que viene en Cuyo?", "Supply Chain"),
    ("¿Cómo afecta el clima laboral a los empleados?", "RRHH"),
    ("¿A qué mail escribe un cliente si tiene problemas con su envío?", "Marketing"),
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
    assert salida["respuesta"] == "RRHH\n\nSupply Chain"


def test_pregunta_analitica_rrhh_con_seguimiento_interno(monkeypatch):
    llamadas = []

    def especialista(area, pregunta):
        llamadas.append((area, pregunta))
        return {"respuesta": "Resultado SQL", "detalle": []}

    monkeypatch.setattr(agentes, "delegar", especialista)
    pregunta = "¿Qué área tiene la mayor tasa de renuncia? ¿Y qué centro?"
    salida = agentes.responder(pregunta)
    assert llamadas == [("RRHH", pregunta)]
    assert salida["respuesta"] == "Resultado SQL"


def test_pedido_supply_seguido_de_marketing(monkeypatch):
    llamadas = []

    def especialista(area, pregunta):
        llamadas.append((area, pregunta))
        return {"respuesta": "Electro vendió 179728 unidades" if area == "Supply Chain"
                else "Post para Electro", "detalle": [],
                "dato_para_marketing": {"categoria": "Electro"} if area == "Supply Chain" else None}

    monkeypatch.setattr(agentes, "delegar", especialista)
    salida = agentes.responder("¿Qué categoría vendió más unidades en 2025? "
                              "Armá un post de Instagram promocionando esa categoría.")
    assert [area for area, _ in llamadas] == ["Supply Chain", "Marketing"]
    assert "Categoría seleccionada: Electro" in llamadas[1][1]
    assert "179728" not in llamadas[1][1]
    assert "Post para Electro" in salida["respuesta"]


def test_no_crea_pieza_si_falla_el_dato_del_que_depende(monkeypatch):
    llamadas = []

    def especialista(area, pregunta):
        llamadas.append(area)
        return {"respuesta": "No pude consultar ventas", "detalle": [
            {"titulo": "Error de herramienta", "contenido": "SQL no disponible"}]}

    monkeypatch.setattr(agentes, "delegar", especialista)
    salida = agentes.responder("¿Qué categoría vendió más en 2025? "
                              "Armá un post de Instagram sobre esa categoría.")
    assert llamadas == ["Supply Chain"]
    assert "No preparé la pieza" in salida["respuesta"]


def test_no_crea_pieza_si_supply_rechaza_resultado_no_verificado(monkeypatch):
    llamadas = []

    def especialista(area, pregunta):
        llamadas.append(area)
        return {"respuesta": "No pude verificar el resultado de SQL.", "detalle": []}

    monkeypatch.setattr(agentes, "delegar", especialista)
    salida = agentes.responder("¿Qué categoría vendió más en 2025? "
                              "Armá un post sobre esa categoría.")
    assert llamadas == ["Supply Chain"]
    assert "No preparé la pieza" in salida["respuesta"]


def test_seguimiento_de_anio_usa_historial_sin_hardcodear(monkeypatch):
    llamadas = []

    def especialista(area, pregunta):
        llamadas.append((area, pregunta))
        return {"respuesta": "Resultado", "detalle": []}

    monkeypatch.setattr(agentes, "delegar", especialista)
    monkeypatch.setattr(agentes, "resolver_turno", lambda *_: {
        "relacion": "continuacion", "pedido_resuelto":
        "¿Qué categoría vendió más unidades en 2026?", "modo": "analisis",
        "guardar_ahora": False})
    previo = [{"rol": "assistant", "contenido": "Resultado de ventas",
               "contexto": {"area": "Supply Chain",
                            "pedido": "¿Qué categoría vendió más unidades en 2025?",
                            "modo": "analisis", "fuentes_usuario": [
                                "¿Qué categoría vendió más unidades en 2025?"]}}]
    salida = agentes.responder("y los del 2026?", historial=previo)
    assert llamadas == [("Supply Chain", "¿Qué categoría vendió más unidades en 2026?")]
    assert salida["respuesta"] == "Resultado"


def test_consulta_de_contacto_sigue_contexto_marketing(monkeypatch):
    llamadas = []

    def especialista(area, pregunta, **_opciones):
        llamadas.append((area, pregunta))
        return {"respuesta": "No hay correo confirmado", "detalle": []}

    monkeypatch.setattr(agentes, "delegar", especialista)
    monkeypatch.setattr(agentes, "resolver_turno", lambda *_: {
        "relacion": "continuacion", "pedido_resuelto":
        "¿A dónde escribe un cliente de Hornero con problemas de envío?",
        "modo": "consulta", "guardar_ahora": False})
    previo = [{"rol": "user", "contenido": "Escribí un email para recuperar clientes con una entrega"}]
    salida = agentes.responder("¿A dónde puede escribir una persona con problemas de envío?",
                              historial=previo)
    assert llamadas[0][0] == "Marketing"
    assert "No hay correo confirmado" in salida["respuesta"]


def test_datos_para_completar_borrador_se_delegan_con_contexto(monkeypatch):
    llamadas = []

    def especialista(area, pregunta, **opciones):
        llamadas.append((area, pregunta, opciones))
        return {"respuesta": "Borrador actualizado, aún pendiente", "detalle": []}

    monkeypatch.setattr(agentes, "delegar", especialista)
    monkeypatch.setattr(agentes, "resolver_turno", lambda *_: {
        "relacion": "continuacion", "pedido_resuelto":
        "Proponé un WhatsApp con 15% en Cocina, nombre Sofia, link1.com y bases.com",
        "modo": "pieza", "guardar_ahora": False})
    previo = [
        {"rol": "user", "contenido": "Proponé un WhatsApp con 15% en Cocina y guardalo"},
        {"rol": "assistant", "contenido": "Hola {nombre}. [link corto] "
         "Bases y condiciones: [link]\n\n⚠️ No la guardé como aprobada."},
    ]
    salida = agentes.responder(
        'el nomre es "Sofia", el primer link es "link1.com" y el segundo "bases.com"',
        historial=previo)
    assert llamadas[0][0] == "Marketing"
    assert "15% en Cocina" in llamadas[0][1]
    assert "link1.com" in llamadas[0][1]
    assert llamadas[0][2]["guardar"] is False
    assert "Borrador anterior" not in llamadas[0][1]
    assert "Borrador actualizado" in salida["respuesta"]


def test_secuencia_contextual_conserva_pedido_sin_heredar_guardado(monkeypatch):
    llamadas = []
    resueltas = iter([
        ("WhatsApp para Nuevos con 15% en Cocina, Sofia, link1.com y bases.com", "pieza"),
        ("WhatsApp para Recurrentes con 15% en Cocina, Sofia, link1.com y bases.com", "pieza"),
        ("WhatsApp para Recurrentes con 20% en Cocina, Sofia, link1.com y bases.com, "
         "válido hasta el 31/12", "pieza"),
        ("Post de Instagram para Recurrentes con 20% en Cocina, válido hasta el 31/12", "pieza"),
    ])

    def resolver(precio, area, modo, actual):
        assert "Borrador inventado" not in precio
        pedido, modo_nuevo = next(resueltas)
        return {"relacion": "continuacion", "pedido_resuelto": pedido,
                "modo": modo_nuevo, "guardar_ahora": False}

    def especialista(area, pedido, **opciones):
        llamadas.append((area, pedido, opciones))
        return {"respuesta": "Borrador inventado. ⚠️ Aún pendiente", "detalle": [],
                "modo": "pieza"}

    monkeypatch.setattr(agentes, "resolver_turno", resolver)
    monkeypatch.setattr(agentes, "delegar", especialista)
    historial = []
    mensajes = ["Proponé un WhatsApp para Nuevos con 15% en Cocina y guardalo",
                'Mi nombre es Sofia; los enlaces son link1.com y bases.com',
                "Ahora hacelo para Recurrentes", "Que sea del 20% y válido hasta el 31/12",
                "¿Y cómo quedaría para Instagram?"]
    for mensaje in mensajes:
        salida = agentes.responder(mensaje, historial=historial)
        historial.extend([{"rol": "user", "contenido": mensaje},
                         {"rol": "assistant", "contenido": salida["respuesta"],
                          "contexto": salida["contexto"]}])
    assert [area for area, _, _ in llamadas] == ["Marketing"] * 5
    assert [opciones["guardar"] for _, _, opciones in llamadas[1:]] == [False] * 4
    assert "Instagram" in llamadas[-1][1] and "20%" in llamadas[-1][1]
    assert "Borrador inventado" not in llamadas[-1][1]
    assert salida["contexto"]["area"] == "Marketing"


@pytest.mark.parametrize("area,pregunta,seguimiento,pedido_resuelto", [
    ("RRHH", "¿Cuántos empleados trabajan remoto?", "¿Y en el centro Norte?",
     "¿Cuántos empleados trabajan remoto en el centro Norte?"),
    ("Supply Chain", "¿Cuántas unidades se vendieron en Cuyo en 2025?",
     "¿Y en Patagonia?", "¿Cuántas unidades se vendieron en Patagonia en 2025?"),
])
def test_contexto_analitico_no_comparte_herramientas(monkeypatch, area, pregunta,
                                                     seguimiento, pedido_resuelto):
    llamadas = []
    monkeypatch.setattr(agentes, "delegar", lambda a, p: (
        llamadas.append((a, p)) or {"respuesta": "Resultado", "detalle": []}))
    monkeypatch.setattr(agentes, "resolver_turno", lambda *_: {
        "relacion": "continuacion", "pedido_resuelto": pedido_resuelto,
        "modo": "analisis", "guardar_ahora": False})
    previo = agentes.responder(pregunta)
    historial = [{"rol": "user", "contenido": pregunta},
                 {"rol": "assistant", "contenido": previo["respuesta"],
                  "contexto": previo["contexto"]}]
    siguiente = agentes.responder(seguimiento, historial=historial)
    assert llamadas == [(area, pregunta), (area, pedido_resuelto)]
    assert siguiente["contexto"]["area"] == area


def test_cambio_de_tema_no_hereda_contexto(monkeypatch):
    llamadas = []
    monkeypatch.setattr(agentes, "delegar", lambda area, pedido: (
        llamadas.append((area, pedido)) or {"respuesta": "OK", "detalle": []}))
    monkeypatch.setattr(agentes, "resolver_turno", lambda *_: {
        "relacion": "nuevo", "pedido_resuelto": "", "modo": "analisis",
        "guardar_ahora": False})
    previo = [{"rol": "assistant", "contenido": "Mensaje anterior",
               "contexto": {"area": "Marketing", "pedido": "Armá un WhatsApp",
                            "modo": "pieza", "fuentes_usuario": ["Armá un WhatsApp"]}}]
    assert "fuera de alcance" in agentes.responder(
        "¿Quién ganó el Mundial 2022?", historial=previo)["respuesta"]
    assert not llamadas
    salida = agentes.responder("¿Qué factores explican las renuncias?", historial=previo)
    assert llamadas == [("RRHH", "¿Qué factores explican las renuncias?")]
    assert salida["contexto"]["area"] == "RRHH"


def test_resolvedor_rechaza_datos_inventados_y_guardado_heredado(monkeypatch):
    from common import config

    class LLMFalso:
        def __init__(self, datos):
            self.datos = datos

        def bind(self, **_):
            return self

        def invoke(self, _):
            return SimpleNamespace(content=json.dumps(self.datos))

    datos = {"relacion": "continuacion", "pedido_resuelto":
             "WhatsApp con 15% en Cocina, válido hasta el 31/12",
             "modo": "pieza", "guardar_ahora": False, "evidencia_guardado": ""}
    monkeypatch.setattr(config, "crear_llm", lambda **_: LLMFalso(datos))
    with pytest.raises(ValueError, match="cifras"):
        contexto.resolver_turno("WhatsApp con 15% en Cocina", "Marketing", "pieza",
                                "Hacelo para Recurrentes")
    datos["pedido_resuelto"] = "WhatsApp con 15% en Cocina para Recurrentes"
    datos["guardar_ahora"] = True
    datos["evidencia_guardado"] = "guardalo"
    with pytest.raises(ValueError, match="autorizado"):
        contexto.resolver_turno("WhatsApp con 15% en Cocina y guardalo", "Marketing", "pieza",
                                "Hacelo para Recurrentes")
    datos["guardar_ahora"] = False
    datos["evidencia_guardado"] = ""
    assert contexto.resolver_turno("WhatsApp con 15% en Cocina", "Marketing", "pieza",
                                  "Hacelo para Recurrentes")["relacion"] == "continuacion"


def test_no_pasa_resultado_sql_completo_a_marketing(monkeypatch):
    llamadas = []

    def especialista(area, pregunta):
        llamadas.append((area, pregunta))
        if area == "Supply Chain":
            return {"respuesta": "Electro: 179.728 unidades vendidas en 2025.",
                    "detalle": [], "dato_para_marketing": {"categoria": "Electro"}}
        return {"respuesta": "Post de Electro", "detalle": []}

    monkeypatch.setattr(agentes, "delegar", especialista)
    salida = agentes.responder("¿Qué categoría vendió más unidades en 2025? "
                              "Armá un post de Instagram sobre esa categoría.")
    assert "179.728" in salida["respuesta"]
    assert "179.728" not in llamadas[1][1]
    assert "Electro" in llamadas[1][1]


def test_orquestador_rechaza_sin_delegar(monkeypatch):
    monkeypatch.setattr(agentes, "delegar", lambda *_: pytest.fail("No debía delegar"))
    assert "fuera de alcance" in agentes.responder("¿Quién ganó el Mundial 2022?")["respuesta"]
    assert "Separá" in agentes.responder("¿Qué dicen las ventas y las renuncias?")["respuesta"]
    assert "Escribí" in agentes.responder(" ")["respuesta"]


def test_fecha_actual_usa_tool_y_no_abre_alcance(monkeypatch):
    from etapa1.tools import fecha_de_hoy

    monkeypatch.setattr(agentes, "delegar", lambda *_: pytest.fail("No debía delegar"))
    fecha = fecha_de_hoy.invoke({"formato": "texto"})
    salida = agentes.responder("¿Qué día es hoy?")
    assert salida["respuesta"] == f"Hoy es {fecha}."
    assert salida["detalle"][0] == {"titulo": "Tool: fecha_de_hoy", "contenido": fecha}
    assert "fuera de alcance" in agentes.responder("¿Quién ganó el Mundial 2022?")["respuesta"]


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

    monkeypatch.setattr(agentes, "responder", lambda _pregunta, historial=None: {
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
