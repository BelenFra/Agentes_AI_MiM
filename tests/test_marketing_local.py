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


def test_sugerencia_de_imagen_se_ve_en_el_chat_no_en_copy(monkeypatch):
    # Desde el 2026-12-08 la línea se muestra en el chat (la consigna la pide), pero no entra en el
    # texto publicable que se mide y se guarda.
    respuesta = ("VEREDICTO: Aprobada\nCORRECCIONES: ninguna\n"
                 "NOMBRE INTERNO: Mensaje de marca\nPIEZA FINAL:\n"
                 "Conocé Hornero.\nImagen sugerida: casa luminosa")
    monkeypatch.setattr(agentes, "invocar", lambda *_: (respuesta, {}))
    estado = {"brief": "CANAL: WhatsApp\nSEGMENTO: Todos", "reglas": "",
              "borrador": "Conocé Hornero.", "canal": "WhatsApp",
              "quiere_guardar": False, "pedido": "Armá un WhatsApp"}
    salida = agentes.nodo_revisor(estado)
    assert salida["pieza_final"] == "Conocé Hornero.\n\nImagen sugerida: casa luminosa"
    assert salida["pieza_publicable"] == "Conocé Hornero."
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
    # Revisión y dos correcciones (MAX_CORRECCIONES): la copia es algo que el revisor puede arreglar.
    assert len(llamadas) == 1 + agentes.MAX_CORRECCIONES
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


def test_app_etapa1_sin_historial_guardado_y_nuevo_chat_limpia(monkeypatch, tmp_path):
    """2026-12-08: se sacó el historial de chats (barra lateral y conversaciones.json)."""
    from streamlit.testing.v1 import AppTest
    from common import rag

    monkeypatch.setattr(rag, "precargar_modelo", lambda: None)
    monkeypatch.setattr(agentes, "responder", lambda *_, **__: {
        "respuesta": "Pieza simulada", "detalle": []})
    monkeypatch.chdir(tmp_path)
    archivos_antes = set((Path(__file__).resolve().parent.parent / "etapa1").iterdir())
    app = AppTest.from_file(Path(__file__).resolve().parent.parent / "etapa1" / "main.py",
                            default_timeout=20).run()
    assert not app.sidebar.button
    app.chat_input[0].set_value("Armá un post").run()
    assert len(app.chat_message) == 2
    assert set((Path(__file__).resolve().parent.parent / "etapa1").iterdir()) == archivos_antes
    next(b for b in app.button if b.label == "Nuevo chat").click().run()
    assert not app.exception
    assert app.session_state["historial"] == [] and app.session_state["contexto"] is None
    assert len(app.chat_message) == 0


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


def test_etapa2_borra_marca_mensaje_que_imita_el_modelo(monkeypatch):
    # gpt-oss-20b copió la marca "[Mensaje 4]" del historial al principio de su respuesta.
    # Se borra a comienzo de línea, pero no una referencia en medio de una oración.
    from etapa2 import agentes as supervisor
    from tests.test_etapa2 import SupervisorFalso, mensaje

    falso = SupervisorFalso(mensaje(contenido="[Mensaje 4] Mañana será martes 8 de diciembre de 2026.\n"
                                              "[Mensaje 2]\nComo dije en el [Mensaje 2], sigue igual."))
    monkeypatch.setattr(supervisor, "crear_supervisor", lambda: falso)
    historial = [{"rol": "user", "contenido": "hola"}, {"rol": "assistant", "contenido": "¡Hola!"}]
    salida = supervisor.responder("y mañana?", historial=historial)
    assert salida["respuesta"] == ("Mañana será martes 8 de diciembre de 2026.\n"
                                   "Como dije en el [Mensaje 2], sigue igual.")


def test_etapa2_acepta_cita_con_salto_de_linea_como_espacio(monkeypatch):
    # Consulta pegada del PDF: el salto de línea llega como espacio en el pedido del supervisor.
    # Antes el control lo rechazaba 5 veces y el turno terminaba en "límite de pasos".
    from etapa2 import agentes as supervisor
    from tests.test_etapa2 import SupervisorFalso, mensaje, resultado

    pregunta = ("Armá un post de Instagram para clientes Premium anunciando la\n"
                "nueva colección de muebles de exterior.")
    delegados = []
    def delegar(*args, **kwargs):
        delegados.append(args)
        return resultado("Pieza lista")

    falso = SupervisorFalso(
        mensaje("delegar_marketing", {"pedido": pregunta.replace("\n", " "), "modo": "pieza",
                                      "cambios": []}),
        mensaje(contenido="Acá está el post."))
    monkeypatch.setattr(supervisor, "crear_supervisor", lambda: falso)
    monkeypatch.setattr(supervisor, "delegar", delegar)
    salida = supervisor.responder(pregunta)
    assert len(delegados) == 1
    assert salida["respuesta"] == "Acá está el post."

    # Con otras palabras sigue rechazado: solo se ignoran las diferencias de espacios
    falso = SupervisorFalso(
        mensaje("delegar_marketing", {"pedido": "Armá un post sobre muebles con 20% de descuento",
                                      "modo": "pieza", "cambios": []}),
        mensaje(contenido="No pude."))
    monkeypatch.setattr(supervisor, "crear_supervisor", lambda: falso)
    supervisor.responder(pregunta)
    assert len(delegados) == 1


def test_etapa2_quita_contactos_que_no_salen_de_las_fuentes(monkeypatch):
    # Con gpt-oss-20b el supervisor respondió solo e inventó "atencion@hornero.com".
    from etapa2 import agentes as supervisor
    from tests.test_etapa2 import SupervisorFalso, mensaje

    inventada = ("Escriban a atencion@hornero.com o llamen al 0800-222-3333. "
                 "Más info en www.hornero.com.")
    monkeypatch.setattr(supervisor, "crear_supervisor",
                        lambda: SupervisorFalso(mensaje(contenido=inventada)))
    salida = supervisor.responder("¿A dónde escribe un cliente con problemas de envío?")
    for contacto in ("atencion@hornero.com", "0800-222-3333", "www.hornero.com"):
        assert contacto not in salida["respuesta"]
    assert salida["respuesta"].count(supervisor.CONTACTO_QUITADO) == 3
    assert supervisor.AVISO_CONTACTO in salida["respuesta"]
    assert any(p["titulo"] == "Control de contactos" for p in salida["detalle"])


def test_etapa2_conserva_contactos_confirmados():
    from etapa2.agentes import contactos_no_confirmados

    evidencia = ('{"respuesta": "Escribí a personas@hornero.com.ar"}\n'
                 "Bases y condiciones: hornero.com.ar/bases")
    texto = "Para licencias, escribí a personas@hornero.com.ar. Bases en hornero.com.ar/bases."
    assert contactos_no_confirmados(texto, evidencia) == (texto, [])
    # Un dominio parecido no se confirma con otro más largo
    nuevo, quitados = contactos_no_confirmados("Visitá hornero.com hoy.", evidencia)
    assert quitados == ["hornero.com"] and "hornero.com" not in nuevo
    # Precios y fechas no son teléfonos
    texto = "Cuesta $25.000 hasta el 31/12/2026 (pedido 123)."
    assert contactos_no_confirmados(texto, "") == (texto, [])


def _supervisor_con(monkeypatch, *mensajes_falsos, pieza="Post revisado de muebles"):
    from etapa2 import agentes as supervisor
    from tests.test_etapa2 import SupervisorFalso, resultado

    falso = SupervisorFalso(*mensajes_falsos)
    monkeypatch.setattr(supervisor, "crear_supervisor", lambda: falso)
    monkeypatch.setattr(supervisor, "delegar", lambda *a, **kw: resultado(pieza, pieza=pieza))
    return supervisor, falso


def test_etapa2_misma_pieza_un_solo_nombre_al_delegar_y_recuperar(monkeypatch):
    # Traza del 2026-12-07: delegó, recuperó la misma pieza (otra referencia) y el control exigía
    # las dos; el modelo alternaba entre ellas hasta agotar las rondas.
    import json
    from tests.test_etapa2 import mensaje

    supervisor, falso = _supervisor_con(
        monkeypatch,
        mensaje("delegar_marketing", {"pedido": "Armá un post", "modo": "pieza", "cambios": []}),
        mensaje(contenido="Texto roto sin referencia"),
        mensaje("recuperar_tarea", {"tarea_id": "t1", "mostrar": True}),
        mensaje(contenido="Acá está:\n\n[[pieza:t1:r1:d1]]"))
    salida = supervisor.responder("Armá un post")
    observacion = json.loads(falso.entradas[3][-1]["content"])
    assert observacion["referencia_pieza"] == "[[pieza:t1:r1:d1]]"   # mismo nombre
    assert salida["respuesta"] == "Acá está:\n\nPost revisado de muebles"
    assert len(falso.entradas) == 4                                     # sin agotar rondas


def test_etapa2_si_el_modelo_insiste_sin_referencia_el_codigo_agrega_la_pieza(monkeypatch):
    from tests.test_etapa2 import mensaje

    supervisor, falso = _supervisor_con(
        monkeypatch,
        mensaje("delegar_marketing", {"pedido": "Armá un post", "modo": "pieza", "cambios": []}),
        mensaje(contenido="Te armé el post."),
        mensaje(contenido="Te armé el post, listo."))
    salida = supervisor.responder("Armá un post")
    assert salida["respuesta"] == "Te armé el post, listo.\n\nPost revisado de muebles"
    assert len(falso.entradas) == 3      # un recordatorio y después lo resuelve el código


def test_etapa2_al_cortar_por_limite_no_repite_salidas(monkeypatch):
    from tests.test_etapa2 import mensaje

    supervisor, falso = _supervisor_con(
        monkeypatch,
        mensaje("delegar_marketing", {"pedido": "Armá un post", "modo": "pieza", "cambios": []}),
        *[mensaje("recuperar_tarea", {"tarea_id": "t1", "mostrar": True})
          for _ in range(supervisor_rondas() - 1)])
    salida = supervisor.responder("Armá un post")
    assert salida["respuesta"].count("Post revisado de muebles") == 1
    assert "límite" in salida["respuesta"]


def supervisor_rondas():
    from etapa2 import agentes
    return agentes.MAX_RONDAS


def test_etapa2_corta_por_limite_de_tokens(monkeypatch):
    # Cada respuesta falsa del supervisor cuenta 12 tokens: con tope 20, corta antes de la 3.a ronda.
    from etapa2 import agentes as supervisor
    from tests.test_etapa2 import SupervisorFalso, mensaje

    falso = SupervisorFalso(*[mensaje("recordar_conversacion") for _ in range(10)])
    monkeypatch.setattr(supervisor, "crear_supervisor", lambda: falso)
    monkeypatch.setattr(supervisor, "MAX_RONDAS", 10)
    monkeypatch.setattr(supervisor, "MAX_TOKENS_TURNO", 20)
    salida = supervisor.responder("Recordá")
    assert len(falso.entradas) == 2
    assert "límite de tokens" in salida["respuesta"]


# Basura real del supervisor (traza 2026-12-07, gpt-oss-120b), recortada: puntos, saltos de línea
# y espacios invisibles antes de la respuesta correcta.
BASURA_SUPERVISOR = ("Te invitamos **​**​  ​  ​   \n\n\n\n¡**  **  \n\n\n\n  \n\n\n\n"
                     + "...\n\n\n\n¡…\n\n\n\n" * 12 + "¡Claro! Acá está el post:\n\n[[pieza:t1:r1:d1]]")


def test_etapa2_detector_marca_basura_y_no_respuestas_normales():
    from etapa2.agentes import respuesta_rota

    assert respuesta_rota(BASURA_SUPERVISOR)
    normales = [
        "Con una subida del 20 % del precio del cobre, **Electro** bajaría ≈ 17,5 % y **Aires** ≈ 1,4 %.",
        "| Categoría | Unidades | Cambio |\n|---|---|---|\n| Electro | 179.728 | -17,5% |\n"
        "| Aires | 24.012 | -1,4% |\n\nSon simulaciones, no efectos causales.",
        "Te propongo esto:\n\n[[pieza:t1:r1:d1]]\n\n¿Lo ajustamos? 🌿✨",
        "Hoy es **lunes 7 de diciembre de 2026**.",
    ]
    for texto in normales:
        assert respuesta_rota(texto) is None, texto


def test_etapa2_respuesta_rota_se_reintenta_sin_la_basura(monkeypatch):
    from tests.test_etapa2 import mensaje

    supervisor, falso = _supervisor_con(
        monkeypatch,
        mensaje("delegar_marketing", {"pedido": "Armá un post", "modo": "pieza", "cambios": []}),
        mensaje(contenido=BASURA_SUPERVISOR),
        mensaje(contenido="Acá está el post:\n\n[[pieza:t1:r1:d1]]"))
    salida = supervisor.responder("Armá un post")
    assert salida["respuesta"] == "Acá está el post:\n\nPost revisado de muebles"
    reintento = falso.entradas[2]
    assert all(BASURA_SUPERVISOR != m.get("content") for m in reintento if isinstance(m, dict))
    assert "Control de calidad" in reintento[-1]["content"]
    assert any(p["titulo"] == "Control de respuesta" for p in salida["detalle"])


def test_etapa2_si_vuelve_a_romperse_muestra_lo_de_los_especialistas(monkeypatch):
    from tests.test_etapa2 import mensaje

    supervisor, falso = _supervisor_con(
        monkeypatch,
        mensaje("delegar_marketing", {"pedido": "Armá un post", "modo": "pieza", "cambios": []}),
        mensaje(contenido=BASURA_SUPERVISOR), mensaje(contenido=BASURA_SUPERVISOR))
    salida = supervisor.responder("Armá un post")
    assert salida["respuesta"].startswith("Post revisado de muebles")
    assert "No pude redactar una respuesta propia" in salida["respuesta"]
    assert "​" not in salida["respuesta"] and "…" not in salida["respuesta"]
    assert len(falso.entradas) == 3


def test_etapa2_aclara_si_dice_guardado_sin_guardar(monkeypatch):
    from etapa2.agentes import AVISO_GUARDADO, afirma_guardado_falso
    from tests.test_etapa2 import mensaje

    # Caso real (prueba P1 del 2026-12-07): "La pieza generada está guardada como..." sin guardar
    supervisor, falso = _supervisor_con(
        monkeypatch,
        mensaje("delegar_marketing", {"pedido": "Armá un post", "modo": "pieza", "cambios": []}),
        mensaje(contenido="[[pieza:t1:r1:d1]]\n\nLa pieza generada está guardada."))
    salida = supervisor.responder("Armá un post")
    assert salida["respuesta"].endswith(AVISO_GUARDADO)

    sin_guardar = {"tareas": {"t1": {"estado": "ok", "versiones": []}}}
    guardada = {"tareas": {"t1": {"estado": "guardado", "versiones": []}}}
    assert afirma_guardado_falso("El post quedó registrado.", sin_guardar)
    assert not afirma_guardado_falso("El post quedó guardado.", guardada)
    assert not afirma_guardado_falso("Todavía no quedó guardada; pedímelo si querés.", sin_guardar)
    assert not afirma_guardado_falso("Las ventas registradas en 2025 fueron 179.728.", sin_guardar)
