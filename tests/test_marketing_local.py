"""Controles de Marketing sin red, modelo ni escrituras en el CSV real."""

from types import SimpleNamespace
import csv
from pathlib import Path
import pytest

from etapa1 import agentes
from etapa1 import tools as herramientas


def test_guardado_bloqueado_si_faltan_datos(monkeypatch):
    monkeypatch.setattr(agentes, "guardar_pieza", SimpleNamespace(invoke=lambda *_: 1 / 0))
    estado = {"pedido": "Guardá un WhatsApp para clientes Premium", "canal": "WhatsApp",
              "brief": "SEGMENTO: Premium"}
    aviso, pasos = agentes.guardar_si_corresponde(
        estado, "Conocé la colección. [link corto]", "Colección Premium", [])
    assert "No la guardé" in aviso
    assert not pasos


def test_guardado_requiere_orden_afirmativa_actual():
    assert agentes.pide_guardado("Armá un WhatsApp y guardalo")
    assert agentes.pide_guardado("Guárdalo en el historial")
    assert not agentes.pide_guardado("No lo guardes todavía")
    assert not agentes.pide_guardado("Quiero revisar el contenido guardado")


def test_guardado_bloqueado_por_promocion_no_solicitada(monkeypatch):
    monkeypatch.setattr(agentes, "guardar_pieza", SimpleNamespace(invoke=lambda *_: 1 / 0))
    estado = {"pedido": "Guardá un post de Instagram para Premium", "canal": "Instagram",
              "brief": "SEGMENTO: Premium"}
    aviso, _ = agentes.guardar_si_corresponde(
        estado, "20% de descuento en tu compra", "Promoción", [])
    assert "promoción no solicitada" in aviso


def test_revisor_muestra_pieza_sin_metadatos(monkeypatch):
    respuesta = ("VEREDICTO: Aprobada\nCORRECCIONES: ninguna\n"
                 "NOMBRE INTERNO: Mensaje de marca\nPIEZA FINAL:\n"
                 "Conocé Hornero y elegí para tu casa.")
    monkeypatch.setattr(agentes, "invocar", lambda *_: (respuesta, {}))
    estado = {"brief": "CANAL: WhatsApp\nSEGMENTO: Todos", "reglas": "",
              "borrador": "Conocé Hornero y elegí para tu casa.", "canal": "WhatsApp",
              "quiere_guardar": False, "pedido": "Armá un WhatsApp"}
    salida = agentes.nodo_revisor(estado)
    assert salida["pieza_final"] == "Conocé Hornero y elegí para tu casa."
    assert "VEREDICTO" in salida["detalle"][1]["contenido"]


def test_sugerencia_de_imagen_queda_en_detalle_no_en_copy(monkeypatch):
    respuesta = ("VEREDICTO: Aprobada\nCORRECCIONES: ninguna\n"
                 "NOMBRE INTERNO: Mensaje de marca\nPIEZA FINAL:\n"
                 "Conocé Hornero.\nImagen sugerida: casa luminosa")
    monkeypatch.setattr(agentes, "invocar", lambda *_: (respuesta, {}))
    estado = {"brief": "CANAL: WhatsApp\nSEGMENTO: Todos", "reglas": "",
              "borrador": "Conocé Hornero.", "canal": "WhatsApp",
              "quiere_guardar": False, "pedido": "Armá un WhatsApp"}
    salida = agentes.nodo_revisor(estado)
    assert salida["pieza_final"] == "Conocé Hornero."
    assert "Imagen sugerida" in salida["detalle"][1]["contenido"]


def test_guardado_verifica_csv_y_no_duplica(tmp_path, monkeypatch):
    ruta = tmp_path / "contenidos.csv"
    with ruta.open("w", newline="", encoding="utf-8") as archivo:
        csv.writer(archivo).writerow(["fecha", "canal", "segmento", "titulo", "texto"])
    monkeypatch.setattr(herramientas, "RUTA_HISTORIAL", ruta)
    datos = {"canal": "Push", "segmento": "Todos", "titulo": "Prueba local",
             "texto": "Título: Elegí para tu casa\nTexto: Encontralo en la app"}
    assert "Pieza guardada" in herramientas.guardar_pieza.invoke(datos)
    assert "ya estaba guardada" in herramientas.guardar_pieza.invoke(datos)
    with ruta.open(newline="", encoding="utf-8") as archivo:
        filas = list(csv.DictReader(archivo))
    assert len(filas) == 1
    assert filas[0]["texto"] == datos["texto"]


def test_pedido_en_forma_de_pregunta_sigue_pipeline_de_tres_agentes():
    assert not agentes.es_consulta_de_marketing(
        "¿Podés hacer un post de Instagram para clientes Premium?")
    assert not agentes.es_consulta_de_marketing(
        "¿Podrías preparar un email para clientes Nuevos?")
    assert agentes.es_consulta_de_marketing(
        "¿A dónde puede escribir un cliente con problemas de envío?")


def test_busqueda_de_historial_no_confunde_antecedente_con_vigencia():
    resultado = herramientas.buscar_en_historial.invoke({
        "consulta": "clientes con problemas de entrega"})
    assert "Recuperación: entrega con problemas" in resultado
    assert "no confirmación de vigencia" in resultado


def test_estratega_completa_fuentes_omitidas(monkeypatch):
    monkeypatch.setattr(agentes, "invocar", lambda *_: (
        "CANAL: Push\nSEGMENTO: Recurrentes", {"messages": []}))
    monkeypatch.setattr(agentes, "leer_historial", SimpleNamespace(invoke=lambda *_: "historial"))
    monkeypatch.setattr(agentes, "buscar_en_guia", SimpleNamespace(invoke=lambda *_: "guía"))
    estado = {"pedido": "Armá un push para Recurrentes", "detalle": []}
    salida = agentes.nodo_estratega(estado)
    assert "historial" in salida["fuentes"] and "guía" in salida["fuentes"]


def test_redactor_recibe_fuentes_recuperadas(monkeypatch):
    recibido = []
    monkeypatch.setattr(agentes, "invocar", lambda _, texto: (
        recibido.append(texto) or "Pieza", {}))
    agentes.nodo_redactor({"pedido": "Armá un push", "brief": "CANAL: Push",
                          "fuentes": "Historial: concepto usado previamente",
                          "reglas": "Máximo 90 caracteres"})
    assert "concepto usado previamente" in recibido[0]


def test_variante_recibe_pieza_anterior_sin_convertirla_en_hecho(monkeypatch):
    recibido = []
    monkeypatch.setattr(agentes, "invocar", lambda _, texto: (
        recibido.append(texto) or "Nueva pieza", {}))
    agentes.nodo_redactor({"pedido": "Armá otra opción de post", "brief": "CANAL: Instagram",
                          "fuentes": "", "reglas": "", "pedir_variante": True,
                          "referencia_editorial": "Conocé la línea. Link en la bio."})
    assert "Conocé la línea. Link en la bio." in recibido[0]
    assert "NO confirma ofertas" in recibido[0]
    assert "otro enfoque" in recibido[0]


def test_variante_identica_no_se_guarda(monkeypatch):
    respuesta = ("VEREDICTO: Aprobada\nCORRECCIONES: ninguna\n"
                 "NOMBRE INTERNO: Pieza de prueba\nPIEZA FINAL:\nConocé Hornero.")
    llamadas = []
    monkeypatch.setattr(agentes, "invocar", lambda _, texto: (
        llamadas.append(texto) or respuesta, {}))
    monkeypatch.setattr(agentes, "guardar_pieza", SimpleNamespace(invoke=lambda *_: (
        pytest.fail("No debía guardar una copia"))))
    estado = {"brief": "CANAL: WhatsApp\nSEGMENTO: Todos", "reglas": "",
              "borrador": "Conocé Hornero.", "canal": "WhatsApp",
              "quiere_guardar": True, "pedido": "Armá otra opción de WhatsApp y guardala",
              "referencia_editorial": "Conocé Hornero.", "pedir_variante": True}
    salida = agentes.nodo_revisor(estado)
    assert len(llamadas) == 2
    assert "PIEZA ANTERIOR" in llamadas[1]
    assert "No la guardé" in salida["pieza_final"]
    assert any("repite exactamente" in paso["contenido"] for paso in salida["detalle"])
    assert not any("guardar_pieza" in paso["titulo"] for paso in salida["detalle"])


def test_promocion_sin_vigencia_confirmada_no_se_guarda(monkeypatch):
    monkeypatch.setattr(agentes, "guardar_pieza", SimpleNamespace(invoke=lambda *_: 1 / 0))
    estado = {"pedido": "Guardá un WhatsApp con 15% de descuento en Cocina y link "
                        "https://hornero.example/bases", "canal": "WhatsApp",
              "brief": "SEGMENTO: Nuevos"}
    aviso, pasos = agentes.guardar_si_corresponde(
        estado, "15% de descuento en Cocina. Bases y condiciones: "
                "https://hornero.example/bases", "Promo", [])
    assert "vigencia" in aviso
    assert not pasos


def test_texto_generado_no_confirma_vigencia_ni_habilita_guardado(monkeypatch):
    monkeypatch.setattr(agentes, "guardar_pieza", SimpleNamespace(invoke=lambda *_: 1 / 0))
    estado = {"pedido": "WhatsApp con 15% de descuento en Cocina, válido hasta agotar stock. "
                        "Bases y condiciones en bases.com",
              "datos_confirmados": "WhatsApp con 15% de descuento en Cocina. "
                                   "El enlace a bases es bases.com",
              "canal": "WhatsApp", "brief": "SEGMENTO: Nuevos"}
    pieza = "15% de descuento en Cocina. Bases y condiciones: bases.com"
    aviso, pasos = agentes.guardar_si_corresponde(estado, pieza, "Promo Cocina", [])
    assert "vigencia" in aviso
    assert not pasos


def test_no_guarda_si_omiten_vigencia_confirmada(monkeypatch):
    monkeypatch.setattr(agentes, "guardar_pieza", SimpleNamespace(invoke=lambda *_: 1 / 0))
    pedido = "WhatsApp con 15% de descuento hasta el 31/12. Bases: bases.com"
    estado = {"pedido": pedido, "datos_confirmados": pedido, "canal": "WhatsApp",
              "brief": "SEGMENTO: Recurrentes"}
    aviso, pasos = agentes.guardar_si_corresponde(
        estado, "15% de descuento. Bases y condiciones: bases.com", "Promo", [])
    assert "omite la vigencia" in aviso
    assert not pasos


def test_cambio_de_porcentaje_invalida_el_anterior():
    pieza = "15% de descuento en Cocina. Bases y condiciones: bases.com"
    pedido = "WhatsApp con 20% de descuento en Cocina, válido hasta el 31/12. "
    pedido += "Bases y condiciones: bases.com"
    confirmados = "Antes 15% de descuento. Ahora 20% de descuento hasta el 31/12. bases.com"
    pendientes = agentes.pendientes_publicacion(pieza, pedido, "WhatsApp", confirmados)
    assert "incluye un porcentaje no confirmado en el pedido" in pendientes


@pytest.mark.parametrize(("pedido", "pieza", "aviso"), [
    ("Post para clientes Premium", "Solo para Premium: beneficios exclusivos.",
     "exclusividad"),
    ("Push sobre aires acondicionados", "Nueva gama de aires con eficiencia.",
     "lanzamiento"),
    ("Email por problemas con entrega", "Ya estamos reforzando cada entrega.",
     "operativas"),
    ("Post de Cocina", "Cupón de 10% de descuento para vos.",
     "promoción"),
    ("Post de Electro", "Últimas innovaciones y tecnología de rendimiento superior.",
     "características de producto"),
    ("Descuento 15% en Cocina", "Descuento 20% en Cocina.",
     "porcentaje"),
])
def test_alertas_comerciales_generales(pedido, pieza, aviso):
    assert any(aviso in pendiente for pendiente in agentes.pendientes_publicacion(
        pieza, pedido))


def test_link_provisto_no_se_trata_como_inventado():
    from etapa1.reglas_marca import controlar_pieza

    pedido = "WhatsApp con bases y condiciones en https://hornero.example/bases"
    pieza = "Consultá Bases y condiciones: https://hornero.example/bases"
    _, problemas = controlar_pieza(pieza, "WhatsApp", pedido)
    assert not any("links o mails" in problema for problema in problemas)


def test_enlace_provisto_se_publica_sin_corchetes_editoriales():
    assert agentes.normalizar_direcciones_confirmadas(
        "Visitá [link1.com]. Bases y condiciones: [bases.com]",
        "El primer link es link1.com y el segundo bases.com") == (
        "Visitá link1.com. Bases y condiciones: bases.com")


def test_consulta_de_contacto_rechaza_mail_no_en_fuentes(monkeypatch):
    monkeypatch.setattr(agentes, "buscar_en_guia", SimpleNamespace(invoke=lambda *_: (
        "Ofrecer un canal directo de contacto.")))
    monkeypatch.setattr(agentes, "buscar_en_historial", SimpleNamespace(invoke=lambda *_: (
        "Campaña anterior: responder al correo recibido.")))
    monkeypatch.setattr(agentes, "invocar", lambda *_: (
        "Escribí a soporte@hornero.example", {"messages": []}))
    salida = agentes.responder("¿A dónde puede escribir alguien con una entrega fallida?")
    assert "soporte@hornero.example" not in salida["respuesta"]
    assert "confirmar" in salida["respuesta"]
    assert any("buscar_en_guia" in paso["titulo"] for paso in salida["detalle"])


def test_app_etapa1_sigue_aceptando_mensajes(monkeypatch):
    from streamlit.testing.v1 import AppTest
    from common import rag

    from etapa1 import resolvedor

    monkeypatch.setattr(rag, "precargar_modelo", lambda: None)
    monkeypatch.setattr(agentes, "responder", lambda *_, **__: {
        "respuesta": "Pieza simulada", "detalle": []})
    # Desde que la app tiene memoria, el segundo mensaje llama al resolvedor (Groq): se simula.
    monkeypatch.setattr(resolvedor, "resolver_turno", lambda *a: {
        "relacion": "nuevo", "modo": "pieza", "pedido_resuelto": "", "guardar_ahora": False,
        "evidencia_guardado": ""})
    app = AppTest.from_file(Path(__file__).resolve().parent.parent / "etapa1" / "main.py",
                            default_timeout=20).run()
    assert not app.exception
    app.chat_input[0].set_value("Armá un post").run()
    assert not app.exception
    assert len(app.chat_message) == 2
    app.chat_input[0].set_value("Ahora un email").run()
    assert not app.exception
    assert len(app.chat_message) == 4


def test_app_etapa2_pasa_memoria_y_nuevo_chat_la_limpia(monkeypatch):
    from streamlit.testing.v1 import AppTest
    from common import rag
    from etapa2 import agentes as supervisor

    recibidas = []
    def responder(pregunta, historial=None, memoria=None):
        recibidas.append((pregunta, historial, memoria))
        return {"respuesta": "Salida simulada", "detalle": [],
                "memoria": {"version": 2, "tareas": {}, "turno": len(recibidas)}}

    monkeypatch.setattr(rag, "precargar_modelo", lambda: None)
    monkeypatch.setattr(supervisor, "responder", responder)
    app = AppTest.from_file(Path(__file__).resolve().parent.parent / "etapa2" / "main.py",
                            default_timeout=20).run()
    app.chat_input[0].set_value("Primer pedido").run()
    app.chat_input[0].set_value("Continuación").run()
    assert not app.exception
    assert recibidas[1][2]["turno"] == 1
    assert len(recibidas[1][1]) == 2
    assert len(app.chat_message) == 4
    app.button[0].click().run()
    assert not app.exception
    assert app.session_state["memoria_etapa2"] is None
