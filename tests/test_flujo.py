"""Supervisor de flujo fijo (etapa2/flujo.py), sin Groq: LLM y especialistas simulados.

pytest tests/test_flujo.py
Prueban qué recibe cada especialista, qué se muestra y qué controla el código; no que el LLM
entienda bien (eso lo mide tests/correr_auditoria.py).
"""
import json
from types import SimpleNamespace

import pytest

from etapa2 import agentes, flujo


class LLMFalso:
    def __init__(self, *respuestas):
        self.respuestas = list(respuestas)
        self.entradas = []

    def invoke(self, mensajes):
        self.entradas.append(mensajes)
        texto = self.respuestas.pop(0)
        return SimpleNamespace(content=texto if isinstance(texto, str) else json.dumps(texto),
                               usage_metadata={"total_tokens": 10})


def plan(*tareas, tipo="tareas", respuesta=""):
    return {"tipo": tipo, "tareas": list(tareas), "respuesta": respuesta}


def tarea(area, pedido, **extras):
    return {"area": area, "pedido": pedido, "modo": extras.pop("modo", "pieza" if area == "Marketing" else "consulta"),
            "sigue_pieza_anterior": False, "solo_guardar": False, "usa_categoria_de_supply": False, **extras}


FRASES = {"apertura": "Acá tenés lo que pediste.", "cierre": "Si querés, lo ajustamos."}


def correr(monkeypatch, pregunta, llm, especialista, historial=None, memoria=None):
    llamadas = []
    def delegar(area, pedido, **opciones):
        llamadas.append((area, pedido, opciones))
        return especialista(area, pedido, **opciones)
    monkeypatch.setattr(flujo, "delegar", delegar)
    salida = flujo.responder_flujo(pregunta, historial, memoria, llm=llm)
    return salida, llamadas


def test_supply_a_marketing_pasa_solo_la_categoria_y_muestra_todo_tal_cual(monkeypatch):
    pregunta = "¿Qué categoría vendió más en 2025? Armá un post de Instagram para Premium con esa categoría."
    llm = LLMFalso(plan(tarea("Supply Chain", "¿Qué categoría vendió más unidades en 2025?"),
                        tarea("Marketing", "Post de Instagram para Premium sobre la categoría que indique Supply Chain",
                              usa_categoria_de_supply=True)), FRASES)
    def especialista(area, pedido, **opciones):
        if area == "Supply Chain":
            return {"respuesta": "Electro vendió 179.728 unidades en 2025.", "estado": "ok", "detalle": [],
                    "compartible": {"Marketing": {"categoria": "Electro"}}}
        return {"respuesta": "POST DE ELECTRO", "pieza": "POST DE ELECTRO", "estado": "ok", "detalle": []}
    salida, llamadas = correr(monkeypatch, pregunta, llm, especialista)
    assert [a for a, _, _ in llamadas] == ["Supply Chain", "Marketing"]
    assert "Electro" in llamadas[1][1] and "179" not in llamadas[1][1]
    assert salida["respuesta"] == ("Acá tenés lo que pediste.\n\nElectro vendió 179.728 unidades en 2025."
                                   "\n\nPOST DE ELECTRO\n\nSi querés, lo ajustamos.")


def test_sin_categoria_de_supply_no_se_arma_la_pieza(monkeypatch):
    llm = LLMFalso(plan(tarea("Supply Chain", "¿Qué categoría vendió más?"),
                        tarea("Marketing", "Post de la categoría que indique Supply Chain",
                              usa_categoria_de_supply=True)), FRASES)
    salida, llamadas = correr(monkeypatch, "Ventas y post", llm, lambda area, pedido, **o: {
        "respuesta": "No pude verificar.", "estado": "error", "detalle": []})
    assert [a for a, _, _ in llamadas] == ["Supply Chain"]
    assert "Supply Chain no confirmó la categoría" in salida["respuesta"]


def test_un_pedido_para_marketing_con_cifras_ajenas_usa_el_mensaje_del_usuario(monkeypatch):
    pregunta = "Armá un post sobre Electro para Premium"
    llm = LLMFalso(plan(tarea("Marketing", "Post para Premium: Electro, que vendió 179.728 unidades")), FRASES)
    salida, llamadas = correr(monkeypatch, pregunta, llm, lambda area, pedido, **o: {
        "respuesta": "POST", "pieza": "POST", "estado": "ok", "detalle": []})
    assert llamadas[0][1] == pregunta
    assert any(p["titulo"] == "Control del pedido para Marketing" for p in salida["detalle"])


def test_los_datos_de_la_pieza_se_acumulan_y_el_guardado_lo_decide_el_mensaje(monkeypatch):
    # M3 → M3.a → M3.b de la auditoría
    def especialista(area, pedido, **opciones):
        estado = "guardado" if opciones["quiere_guardar"] else "pendiente"
        return {"respuesta": f"PIEZA ({estado})", "pieza": "PIEZA", "estado": estado, "detalle": [],
                "metadatos": {"canal": "WhatsApp"}}
    m3 = "Proponé un WhatsApp para Nuevos con 15% en Cocina."
    salida, _ = correr(monkeypatch, m3, LLMFalso(plan(tarea("Marketing", m3)), FRASES), especialista)
    m3a = 'el nombre es "Sofia" y las bases en "bases.com"'
    salida, llamadas = correr(monkeypatch, m3a, LLMFalso(plan(tarea(
        "Marketing", "WhatsApp para Nuevos con 15% en Cocina, nombre Sofia, bases bases.com",
        sigue_pieza_anterior=True)), FRASES), especialista, memoria=salida["memoria"])
    assert llamadas[0][2]["datos_confirmados"] == m3 + "\n" + m3a
    assert llamadas[0][2]["referencia_editorial"] == "PIEZA"
    assert llamadas[0][2]["quiere_guardar"] is False
    m3b = "La vigencia es del 1 al 31 de diciembre de 2026. Guardalo."
    salida, llamadas = correr(monkeypatch, m3b, LLMFalso(plan(tarea(
        "Marketing", "WhatsApp … vigencia del 1 al 31 de diciembre de 2026", sigue_pieza_anterior=True)),
        FRASES), especialista, memoria=salida["memoria"])
    assert llamadas[0][2]["quiere_guardar"] is True
    assert llamadas[0][2]["datos_confirmados"].splitlines() == [m3, m3a, m3b]


def test_una_negacion_no_guarda_aunque_el_llm_marque_solo_guardar(monkeypatch):
    memoria = {"diseno": "flujo", "turno": 1, "marketing": {"pieza": "PIEZA", "estado": "ok",
                                                            "metadatos": {}, "mensajes": ["Un push"]}}
    llm = LLMFalso(plan(tarea("Marketing", "Guardá la pieza", sigue_pieza_anterior=True, solo_guardar=True)), FRASES)
    _, llamadas = correr(monkeypatch, "No la guardes todavía", llm, lambda area, pedido, **o: {
        "respuesta": "PIEZA", "pieza": "PIEZA", "estado": "ok", "detalle": []}, memoria=memoria)
    assert llamadas[0][2]["quiere_guardar"] is False
    assert "pieza_existente" not in llamadas[0][2]


def test_guardar_sin_cambios_usa_la_pieza_existente(monkeypatch):
    memoria = {"diseno": "flujo", "turno": 1, "marketing": {"pieza": "PIEZA", "estado": "ok",
                                                            "metadatos": {"canal": "Push"}, "mensajes": ["Un push"]}}
    llm = LLMFalso(plan(tarea("Marketing", "Guardá la pieza", sigue_pieza_anterior=True, solo_guardar=True)), FRASES)
    _, llamadas = correr(monkeypatch, "Guardala", llm, lambda area, pedido, **o: {
        "respuesta": "PIEZA", "pieza": "PIEZA", "estado": "guardado", "detalle": []}, memoria=memoria)
    assert llamadas[0][2]["pieza_existente"] == "PIEZA"
    assert llamadas[0][2]["metadatos_pieza"] == {"canal": "Push"}


@pytest.mark.parametrize("frase", [
    "Aquí tienes el post.", "Puedo solicitar la confirmación al equipo de logística.",
    "La pieza quedó guardada.", "Electro vendió 179.728 unidades.", "Escribinos a ayuda@hornero.com.ar",
    "x" * 230])
def test_frases_del_conector_que_no_se_muestran(frase):
    assert flujo.frase_segura(frase) == ""


def test_frase_del_conector_que_se_muestra():
    assert flujo.frase_segura("Acá tenés el pronóstico para Cuyo.") == "Acá tenés el pronóstico para Cuyo."


def test_frase_descartada_no_bloquea_la_respuesta(monkeypatch):
    llm = LLMFalso(plan(tarea("RRHH", "¿Cuántos días de remoto?")),
                   {"apertura": "Aquí tienes la respuesta.", "cierre": "Puedo verificarlo con el área si querés."})
    salida, _ = correr(monkeypatch, "¿Cuántos días de remoto?", llm, lambda area, pedido, **o: {
        "respuesta": "Hasta 3 días por semana.", "estado": "ok", "detalle": []})
    assert salida["respuesta"] == "Hasta 3 días por semana."


def test_fecha_y_fuera_de_alcance_sin_especialistas(monkeypatch):
    monkeypatch.setattr(flujo, "fecha_actual", lambda: "martes 8 de diciembre de 2026")
    salida, llamadas = correr(monkeypatch, "¿Qué día es hoy?", LLMFalso(plan(tipo="fecha")), None)
    assert salida["respuesta"] == "Hoy es martes 8 de diciembre de 2026." and not llamadas
    salida, _ = correr(monkeypatch, "¿Quién ganó el Mundial?", LLMFalso(plan(tipo="fuera_de_alcance")), None)
    assert "fuera de mi alcance" in salida["respuesta"]


def test_una_respuesta_de_conversacion_con_datos_nuevos_no_se_muestra(monkeypatch):
    historial = [{"rol": "user", "contenido": "¿Qué categoría vendió más en 2025?"},
                 {"rol": "assistant", "contenido": "Electro, con 179.728 unidades."}]
    salida, _ = correr(monkeypatch, "¿Qué te pregunté recién?", LLMFalso(plan(
        tipo="conversacion", respuesta="Me preguntaste qué categoría vendió más en 2025: Electro.")), None, historial)
    assert salida["respuesta"].startswith("Me preguntaste")
    salida, _ = correr(monkeypatch, "¿Y en 2024?", LLMFalso(plan(
        tipo="conversacion", respuesta="En 2024 fue Cocina, con 150.000 unidades.")), None, historial)
    assert "No tengo ese dato" in salida["respuesta"]


def test_json_roto_se_reintenta_una_vez_y_despues_corta_sin_inventar(monkeypatch):
    salida, llamadas = correr(monkeypatch, "Hola", LLMFalso("no es json", plan(
        tipo="conversacion", respuesta="¡Hola! ¿En qué te ayudo?")), None)
    assert salida["respuesta"] == "¡Hola! ¿En qué te ayudo?"
    salida, _ = correr(monkeypatch, "Hola", LLMFalso("no", "tampoco"), None)
    assert "No pude procesar el pedido" in salida["respuesta"]


def test_responder_usa_el_flujo_con_la_variable_de_entorno(monkeypatch):
    monkeypatch.setenv("HORNERO_SUPERVISOR", "flujo")
    llm = LLMFalso(plan(tarea("RRHH", "¿Cuántos días de remoto?")), FRASES)
    monkeypatch.setattr("common.config.crear_llm", lambda **_: llm)
    monkeypatch.setattr(flujo, "delegar", lambda area, pedido, **o: {
        "respuesta": "Hasta 3 días por semana.", "estado": "ok", "detalle": []})
    salida = agentes.responder("¿Cuántos días de remoto?")
    tipos = [e["tipo"] for e in salida["traza"]]
    assert tipos.count("supervisor_entrada") == 2          # reformular + conector
    assert any(e["tipo"] == "herramienta_entrada" and e["nombre"] == "delegar_rrhh" for e in salida["traza"])
    assert any(e["tipo"] == "terminacion" and e["motivo"] == "respuesta_final" for e in salida["traza"])
    assert salida["memoria"]["diseno"] == "flujo"


# --- Ajustes tras la primera prueba con Groq (flujo-prueba, 2026-12-08) -----------------------
def test_datos_reformateados_o_inventados_en_el_pedido_se_detectan():
    usuario = ["con un 15% de descuento en Cocina", 'el segundo es "bases.com"',
               "La vigencia es del 1 al 31 de diciembre de 2026."]
    assert flujo.cifras_ajenas("WhatsApp 15% Cocina, código NUEVO15", usuario) == ["nuevo15"]
    assert flujo.cifras_ajenas("vigencia del 01/12/2026 al 31/12/2026", usuario) == ["01/12/2026", "31/12/2026"]
    assert flujo.cifras_ajenas("15 % en Cocina, del 1 al 31 de diciembre de 2026, bases.com", usuario) == []
    assert flujo.cifras_ajenas("Post de Electro, que vendió 179.728 unidades en 2025",
                               ["¿Qué vendió más en 2025?"]) == ["179728"]


def test_si_el_pedido_trae_datos_ajenos_marketing_recibe_los_mensajes_del_usuario(monkeypatch):
    memoria = {"diseno": "flujo", "turno": 1, "marketing": {"pieza": "PIEZA", "estado": "pendiente",
               "metadatos": {}, "mensajes": ["WhatsApp para Nuevos con 15% en Cocina"]}}
    llm = LLMFalso(plan(tarea("Marketing", "WhatsApp 15% con código NUEVO15", sigue_pieza_anterior=True)), FRASES)
    _, llamadas = correr(monkeypatch, "el link es link1.com", llm, lambda area, pedido, **o: {
        "respuesta": "PIEZA", "pieza": "PIEZA", "estado": "pendiente", "detalle": []}, memoria=memoria)
    assert llamadas[0][1] == "WhatsApp para Nuevos con 15% en Cocina\nel link es link1.com"


def test_guardar_con_datos_nuevos_no_es_guardar_sin_cambios(monkeypatch):
    memoria = {"diseno": "flujo", "turno": 1, "marketing": {"pieza": "PIEZA", "estado": "pendiente",
               "metadatos": {}, "mensajes": ["WhatsApp con 15%"]}}
    llm = LLMFalso(plan(tarea("Marketing", "WhatsApp con 15%, del 1 al 31 de diciembre de 2026",
                              sigue_pieza_anterior=True, solo_guardar=True)), FRASES)
    _, llamadas = correr(monkeypatch, "La vigencia es del 1 al 31 de diciembre de 2026. Guardalo.", llm,
                         lambda area, pedido, **o: {"respuesta": "P", "pieza": "P", "estado": "guardado", "detalle": []},
                         memoria=memoria)
    assert llamadas[0][2]["quiere_guardar"] is True and "pieza_existente" not in llamadas[0][2]


def test_promesas_en_primera_persona_no_se_muestran():
    assert flujo.frase_segura("Si necesitás, confirmamos el mail con Marketing y te lo paso.") == ""
    assert flujo.frase_segura("Si necesitás ajustar algo, avisanos y lo vemos.") != ""


def test_los_datos_de_un_seguimiento_fallido_no_se_pierden(monkeypatch):
    # flujo-prueba2: M3.a falló en Marketing y "bases.com" no llegó a M3.b.
    memoria = {"diseno": "flujo", "turno": 1, "marketing": {"pieza": "PIEZA", "estado": "pendiente",
               "metadatos": {"canal": "WhatsApp"}, "mensajes": ["WhatsApp con 15%"]}}
    llm = LLMFalso(plan(tarea("Marketing", "Adaptá el WhatsApp", sigue_pieza_anterior=True)), FRASES)
    salida, _ = correr(monkeypatch, "las bases en bases.com", llm, lambda area, pedido, **o: {
        "respuesta": "No pude.", "estado": "rechazado", "detalle": []}, memoria=memoria)
    marketing = salida["memoria"]["marketing"]
    assert marketing["mensajes"] == ["WhatsApp con 15%", "las bases en bases.com"]
    assert marketing["pieza"] == "PIEZA" and marketing["estado"] == "pendiente"


def test_rrhh_y_supply_reciben_la_pregunta_del_usuario_tal_cual(monkeypatch):
    """Caso reservado H3.b: el coordinador arrastró el tema anterior (vacaciones) al seguimiento."""
    pregunta = "y si me caso cuantos dias tengo?"
    pedido = "¿Cuántos días de vacaciones corresponden a un empleado con 6 años que se casa?"
    llm = LLMFalso(plan(tarea("RRHH", pedido)), FRASES)
    _, llamadas = correr(monkeypatch, pregunta, llm, lambda area, p, **o: {
        "respuesta": "10 días corridos.", "estado": "ok", "detalle": []})
    entrada = llamadas[0][1]
    assert entrada.index(pregunta) < entrada.index(pedido)
    assert "seguí la pregunta del usuario" in entrada


def test_si_el_pedido_es_la_pregunta_misma_no_se_duplica():
    assert flujo.con_pregunta_del_usuario("¿Qué área tiene más renuncias?",
                                          " ¿Qué área  tiene más renuncias? ") == "¿Qué área tiene más renuncias?"


def test_marketing_no_recibe_el_envoltorio(monkeypatch):
    pregunta = "Armá un push para Recurrentes."
    llm = LLMFalso(plan(tarea("Marketing", "Armá un push para clientes Recurrentes.")), FRASES)
    _, llamadas = correr(monkeypatch, pregunta, llm, lambda area, p, **o: {
        "respuesta": "PUSH", "pieza": "PUSH", "estado": "ok", "detalle": []})
    assert llamadas[0][1] == "Armá un push para clientes Recurrentes."


def test_el_flujo_es_el_diseno_por_defecto(monkeypatch):
    monkeypatch.delenv("HORNERO_SUPERVISOR", raising=False)
    assert agentes.diseno_supervisor() == "flujo"
    monkeypatch.setenv("HORNERO_SUPERVISOR", "libre")
    assert agentes.diseno_supervisor() == "libre"
