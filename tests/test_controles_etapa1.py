"""Controles por código de la etapa 1 (sin LLM): teléfonos, sinónimos de promociones,
afirmaciones del brief y legales de WhatsApp. Salen de las consultas 2, 3 y 4 del 2026-12-06.

Desde la raíz: pytest tests/test_controles_etapa1.py
"""
from types import SimpleNamespace

from etapa1 import agentes
from etapa1.agentes import (con_legales_whatsapp, control_del_brief, linea_legal_whatsapp,
                            pendientes_publicacion)
from etapa1.reglas_marca import controlar_pieza, telefonos_no_confirmados

PEDIDO_EMAIL = "Escribí un email para recuperar a clientes que tuvieron problemas con una entrega."
PEDIDO_WA = "Proponé un mensaje de WhatsApp para clientes Nuevos con un 15% de descuento en Cocina y guardalo."


def test_detecta_telefonos_inventados_y_no_precios_ni_fechas():
    texto = ("Escribinos al WhatsApp +54 9 11 1234 5678 o al 0800-222-3333. "
             "Precio $25.000, 15 % hasta 31/12/2026, 1.250.000 unidades.")
    assert telefonos_no_confirmados(texto, "") == ["+54 9 11 1234 5678", "0800-222-3333"]


def test_un_telefono_que_dio_el_usuario_no_se_marca():
    assert telefonos_no_confirmados("Llamá al 0800 222 3333", "nuestro 0800-222-3333") == []


def test_el_control_pide_cambiar_el_telefono_por_un_marcador():
    pieza = "Asunto: Hola\nHola, {nombre}: escribinos al WhatsApp +54 9 11 1234 5678."
    _, problemas = controlar_pieza(pieza, "Email", PEDIDO_EMAIL)
    assert any("[teléfono]" in p for p in problemas)


def test_consulta_2_ya_no_pasa_sin_avisos():
    pieza = ("Asunto: Tu próxima compra con nosotros, sin cargo\n"
             "Hola, {nombre}: mejoramos la coordinación con el transportista. "
             "Escribinos al WhatsApp +54 9 11 1234 5678.")
    pendientes = pendientes_publicacion(pieza, PEDIDO_EMAIL, "Email")
    assert "incluye una promoción no solicitada" in pendientes          # "sin cargo" suelto
    assert "incluye teléfonos no confirmados por el usuario" in pendientes
    assert "afirma condiciones operativas no confirmadas" in pendientes  # "mejoramos" sin "ya"


def test_sinonimos_de_sin_cargo():
    for frase in ("sin costo", "de regalo", "gratis", "te regalamos"):
        assert "incluye una promoción no solicitada" in pendientes_publicacion(
            f"Hola, {{nombre}}. Tu próximo envío {frase}.", PEDIDO_EMAIL, "Email"), frase


def test_el_brief_inventado_de_la_consulta_4_se_marca():
    brief = ("MENSAJE CLAVE: Descubrí la nueva generación de aires acondicionados inteligentes, "
             "con control desde el móvil y eficiencia energética.")
    avisos = control_del_brief(brief, "Armá un push para clientes Recurrentes sobre aires acondicionados.")
    assert any(a.startswith("anuncia un lanzamiento") for a in avisos)
    assert any(a.startswith("atribuye características") for a in avisos)


def test_un_brief_sin_datos_inventados_no_se_marca():
    brief = "MENSAJE CLAVE: Preparate para el verano con los aires de Hornero."
    assert control_del_brief(brief, "Armá un push sobre aires acondicionados.") == []


def test_legales_de_whatsapp_sin_datos_confirmados_quedan_con_marcadores():
    assert linea_legal_whatsapp(PEDIDO_WA) == "Válido hasta [DD/MM]. No acumulable. Bases y condiciones: [link]"


def test_legales_de_whatsapp_con_datos_del_seguimiento():
    confirmados = PEDIDO_WA + "\nVale hasta el 31/12, bases en hornero.com.ar/bases, guardala"
    assert linea_legal_whatsapp(confirmados) == ("Válido hasta 31/12. No acumulable. "
                                                 "Bases y condiciones: hornero.com.ar/bases")


def test_los_legales_largos_del_llm_se_reemplazan_y_la_pieza_entra_en_300():
    # La pieza de la consulta 3 del 2026-12-06 (302 caracteres por los legales).
    pieza = ("Hola, {nombre}. Tu primera cocina con 15 % de descuento está a un clic. Elegí entre "
             "nuestra amplia variedad, comprá fácil y seguí tu pedido en tiempo real. Aprovechá el "
             "descuento ahora 👉 [link corto a bases y condiciones]\n\n"
             "Válido hasta [DD/MM] o hasta agotar stock. No acumulable con otras promociones.\n\n"
             "Imagen sugerida: ollas sobre una mesada")
    confirmados = PEDIDO_WA + "\nVale hasta el 31/12, bases en hornero.com.ar/bases"
    nueva = con_legales_whatsapp(pieza, confirmados)
    assert nueva.count("No acumulable") == 1
    assert "agotar stock" not in nueva                 # no estaba confirmado
    assert "Bases y condiciones: hornero.com.ar/bases" in nueva
    assert nueva.endswith("Imagen sugerida: ollas sobre una mesada")
    _, problemas = controlar_pieza(nueva, "WhatsApp", confirmados)
    assert problemas == []
    assert pendientes_publicacion(nueva, confirmados, "WhatsApp") == []


def test_sin_promocion_no_se_agregan_legales():
    pieza = "Hola, {nombre}. Llegó la primavera a tu jardín."
    assert con_legales_whatsapp(pieza, "WhatsApp de jardín") == pieza


def test_si_el_verificador_falla_no_rompe_la_pieza(monkeypatch):
    class LLMQueFalla:
        def invoke(self, _):
            raise RuntimeError("Groq caído")
    monkeypatch.setattr(agentes, "llm_sin_tools", LLMQueFalla())
    dudas, texto = agentes.verificar_afirmaciones("Hola", "pedido")
    assert dudas == [] and "No se pudo verificar" in texto


def test_el_verificador_lee_la_lista_del_llm(monkeypatch):
    class Respuesta:
        content = 'Encontré esto: ["tu próxima compra, sin cargo (promete un beneficio)"]'

    class LLMFalso:
        def invoke(self, _):
            return Respuesta()
    monkeypatch.setattr(agentes, "llm_sin_tools", LLMFalso())
    dudas, _ = agentes.verificar_afirmaciones("Asunto: tu próxima compra, sin cargo", "pedido")
    assert dudas == ["tu próxima compra, sin cargo (promete un beneficio)"]


def test_un_link_con_puntos_no_se_corta_y_las_fechas_no_se_repiten():
    # Prueba del 2026-12-07: quedaba "com.ar/bases" suelto y "Válido del 31/12 al 31/12".
    confirmados = ("WhatsApp Nuevos 15% de descuento en Cocina, vale hasta el 31/12, bases en "
                   "hornero.com.ar/bases\nVale hasta el 31/12 y las bases están en hornero.com.ar/bases.")
    pieza = ("Hola, {nombre}. Aprovechá 15 % de descuento en Cocina 👉 [link]\n\n"
             "Las bases están en hornero.com.ar/bases. Válido hasta 31/12.")
    nueva = con_legales_whatsapp(pieza, confirmados)
    assert "com.ar/bases\n" not in nueva and "\ncom.ar" not in nueva
    assert nueva.endswith("Válido hasta 31/12. No acumulable. Bases y condiciones: hornero.com.ar/bases")


def test_con_dos_links_va_el_de_las_bases():
    confirmados = "link de la promo hornero.com.ar/cocina y bases en hornero.com.ar/bases"
    assert linea_legal_whatsapp(confirmados).endswith("Bases y condiciones: hornero.com.ar/bases")


# --- Legales leídos por el LLM y verificados por el código (auditoría del 2026-12-08) ---------
# Mensajes reales de M3, M3.a y M3.b: la fecha escrita con palabras y un link sin ruta.
MENSAJES_M3 = ('Proponé un mensaje de WhatsApp para clientes Nuevos con un 15% de descuento en Cocina y guardalo.\n'
               'el nomre es "Sofia", el primer link es "link1.com" y el segundo es "bases.com"\n'
               'La vigencia es del 1 al 31 de diciembre de 2026. Guardalo.')


class LLMQueResponde:
    def __init__(self, texto):
        self.texto = texto

    def invoke(self, _):
        return type("Respuesta", (), {"content": self.texto})()


def test_sin_lectura_del_llm_los_legales_de_m3_quedaban_con_marcadores():
    # Lo que pasaba en la auditoría: los patrones no reconocen esa fecha ni ese link.
    assert linea_legal_whatsapp(MENSAJES_M3) == ("Válido hasta [DD/MM]. No acumulable. "
                                                 "Bases y condiciones: [link]")


def test_con_lo_que_lee_el_llm_los_legales_de_m3_quedan_completos(monkeypatch):
    monkeypatch.setattr(agentes, "llm_sin_tools", LLMQueResponde(
        '{"vigencia": "del 1 al 31 de diciembre de 2026", "link_bases": "bases.com"}'))
    datos, texto = agentes.extraer_datos_legales(MENSAJES_M3)
    assert datos == {"vigencia": "del 1 al 31 de diciembre de 2026", "link_bases": "bases.com"}
    assert linea_legal_whatsapp(MENSAJES_M3, datos) == (
        "Válido del 1 al 31 de diciembre de 2026. No acumulable. Bases y condiciones: bases.com")
    assert "descartado" not in texto


def test_un_dato_que_no_esta_literal_se_descarta(monkeypatch):
    # El LLM cambió el formato ("1/12 al 31/12") o inventó un link: el código no lo usa.
    monkeypatch.setattr(agentes, "llm_sin_tools", LLMQueResponde(
        '{"vigencia": "1/12 al 31/12", "link_bases": "hornero.com.ar/bases"}'))
    datos, texto = agentes.extraer_datos_legales(MENSAJES_M3)
    assert datos == {"vigencia": "", "link_bases": ""}
    assert texto.count("descartado") == 2
    assert "[DD/MM]" in linea_legal_whatsapp(MENSAJES_M3, datos)


def test_el_link_de_bases_no_puede_ser_un_correo(monkeypatch):
    mensajes = MENSAJES_M3 + "\nconsultas a promos@hornero.com.ar"
    monkeypatch.setattr(agentes, "llm_sin_tools", LLMQueResponde(
        '{"vigencia": "", "link_bases": "promos@hornero.com.ar"}'))
    datos, _ = agentes.extraer_datos_legales(mensajes)
    assert datos["link_bases"] == ""


def test_si_el_llm_falla_quedan_los_patrones_del_codigo(monkeypatch):
    class LLMQueFalla:
        def invoke(self, _):
            raise RuntimeError("Groq caído")
    monkeypatch.setattr(agentes, "llm_sin_tools", LLMQueFalla())
    datos, texto = agentes.extraer_datos_legales("WhatsApp 15% hasta el 31/12, bases en hornero.com.ar/bases")
    assert datos == {} and "patrones" in texto
    assert linea_legal_whatsapp("WhatsApp 15% hasta el 31/12, bases en hornero.com.ar/bases", datos) == (
        "Válido hasta 31/12. No acumulable. Bases y condiciones: hornero.com.ar/bases")


def test_la_frase_entera_del_usuario_se_recorta_a_la_vigencia():
    datos = {"vigencia": "La vigencia es del 1 al 31 de diciembre de 2026", "link_bases": ""}
    assert linea_legal_whatsapp(MENSAJES_M3, datos).startswith(
        "Válido del 1 al 31 de diciembre de 2026. No acumulable.")


def test_valido_suelto_no_queda_antes_de_los_legales():
    # M3c: el LLM escribió "Válido [hasta DD/MM]." y quedaba "Válido ." más la línea de legales.
    for final in ("Válido [hasta DD/MM].", "Válido [DD/MM]."):
        nueva = con_legales_whatsapp("Hola {nombre}. 20 % de descuento en Cocina. 👉 link1.com\n" + final,
                                     "con un 20% de descuento")
        assert "Válido ." not in nueva and nueva.count("Válido") == 1


def test_con_vigencia_escrita_con_palabras_la_pieza_se_puede_guardar():
    datos = {"vigencia": "del 1 al 31 de diciembre de 2026", "link_bases": "bases.com"}
    pieza = con_legales_whatsapp("Hola, {nombre}. 15 % de descuento en Cocina 👉 link1.com", MENSAJES_M3, datos)
    assert pendientes_publicacion(pieza, MENSAJES_M3, "WhatsApp") == [
        "falta confirmar la vigencia de la promoción"]          # sin la vigencia leída, como antes
    assert pendientes_publicacion(pieza, MENSAJES_M3, "WhatsApp",
                                  vigencia_confirmada=datos["vigencia"]) == []
    # Una vigencia que el usuario no escribió no habilita el guardado.
    assert "falta confirmar la vigencia de la promoción" in pendientes_publicacion(
        pieza, MENSAJES_M3, "WhatsApp", vigencia_confirmada="del 1 al 15 de diciembre")


# --- Consultas de la consigna del 2026-12-08 ------------------------------------------------------

def test_primera_compra_es_una_condicion_no_confirmada():
    # Consulta 3: el redactor escribió "15 % de descuento en tu primera compra".
    pieza = ("Hola, {nombre}. Llevate 15 % de descuento en Cocina en tu primera compra.\n\n"
             "Válido hasta 31/12. No acumulable. Bases y condiciones: hornero.com.ar/bases")
    assert "agrega condiciones de la promoción no confirmadas" in pendientes_publicacion(
        pieza, PEDIDO_WA + " vale hasta el 31/12, bases en hornero.com.ar/bases", "WhatsApp")


def test_motivar_la_primera_compra_en_el_brief_no_se_marca():
    brief = "OBJETIVO: Motivar la primera compra en la categoría Cocina."
    assert not any("condiciones de la promoción" in a for a in control_del_brief(brief, PEDIDO_WA))


def test_el_llamado_de_la_guia_no_es_una_afirmacion(monkeypatch):
    # Consulta 1: el verificador marcó "Link en la bio" y el revisor lo cambió por un marcador.
    monkeypatch.setattr(agentes, "llm_sin_tools", LLMQueResponde(
        '["Link en la bio (afirma que hay un enlace)", "Explorala en la app (afirma disponibilidad)"]'))
    dudas, _ = agentes.verificar_afirmaciones("Texto\n\nLink en la bio", "pedido", "Instagram")
    assert dudas == ["Explorala en la app (afirma disponibilidad)"]
    # En otro canal la misma frase no es el llamado de la guía.
    dudas, _ = agentes.verificar_afirmaciones("Texto\n\nLink en la bio", "pedido", "WhatsApp")
    assert len(dudas) == 2


def test_whatsapp_con_bases_no_suma_otro_marcador_de_link():
    # Consulta 3, seguimiento: "👉 [link corto]" dejaba la pieza sin guardar.
    confirmados = (PEDIDO_WA + "\nLa vigencia es del 1 al 31 de diciembre de 2026 y las bases "
                   "están en hornero.com.ar/bases. Guardalo.")
    datos = {"vigencia": "del 1 al 31 de diciembre de 2026", "link_bases": "hornero.com.ar/bases"}
    pieza = con_legales_whatsapp("Hola, {nombre}. Renová tu cocina con 15 % de descuento.\n\n"
                                 "👉 [link corto]\n\nImagen sugerida: una cocina.", confirmados, datos)
    assert "[link" not in pieza and "👉" not in pieza
    assert pendientes_publicacion(pieza, confirmados, "WhatsApp", confirmados,
                                  vigencia_confirmada=datos["vigencia"]) == []


def test_whatsapp_con_link_para_el_llamado_conserva_el_marcador():
    confirmados = "15% de descuento en Cocina, link de la promo hornero.com.ar/cocina y bases en hornero.com.ar/bases"
    pieza = con_legales_whatsapp("Hola 15 % de descuento 👉 [link a Cocina]", confirmados)
    assert "[link a Cocina]" in pieza


def test_la_imagen_sugerida_se_ve_en_el_chat_pero_no_se_guarda(monkeypatch):
    # La consigna pide sugerir la imagen en una línea; antes solo quedaba en el detalle.
    respuesta_revisor = ("VEREDICTO: Aprobada\nCORRECCIONES: ninguna\nNOMBRE INTERNO: Push aires\n"
                         "PIEZA FINAL:\nTítulo: Llegó el calor\nTexto: Mirá los aires en la app.\n\n"
                         "**Imagen sugerida:** un aire acondicionado en un living.")
    monkeypatch.setattr(agentes, "invocar", lambda agente, texto: (respuesta_revisor, {}))
    monkeypatch.setattr(agentes, "verificar_afirmaciones", lambda *a, **k: ([], "Ninguna."))
    guardadas = []
    monkeypatch.setattr(agentes, "guardar_si_corresponde",
                        lambda estado, pieza, titulo, problemas: (guardadas.append(pieza) or "Guardada.", []))
    estado = {"pedido": "Armá un push para Recurrentes sobre aires acondicionados. Guardalo.",
              "brief": "CANAL: Push\nSEGMENTO: Recurrentes", "canal": "Push", "reglas": "",
              "borrador": respuesta_revisor, "quiere_guardar": True, "datos_confirmados": "",
              "detalle": []}
    salida = agentes.nodo_revisor(estado)
    assert "Imagen sugerida: un aire acondicionado en un living." in salida["pieza_final"]
    assert "Imagen" not in salida["pieza_publicable"]
    assert guardadas and "Imagen" not in guardadas[0]


def test_el_mismo_link_repetido_cuenta_como_uno():
    # Seguimiento de la consulta 3: el pedido resuelto y el mensaje traen el mismo link de bases.
    confirmados = ("WhatsApp Nuevos 15% en Cocina, bases en hornero.com.ar/bases.\n"
                   "La vigencia es del 1 al 31 de diciembre de 2026 y las bases están en hornero.com.ar/bases. Guardalo.")
    pieza = con_legales_whatsapp("Hola, {nombre}. 15% de descuento en Cocina. 👉 [link corto]\n\nMás info:",
                                 confirmados, {"vigencia": "del 1 al 31 de diciembre de 2026",
                                               "link_bases": "hornero.com.ar/bases"})
    assert "[link" not in pieza and "Más info" not in pieza
    assert pieza.startswith("Hola, {nombre}. 15% de descuento en Cocina.\n\nVálido del 1 al 31")


def test_la_frase_que_presentaba_el_link_cierra_con_punto():
    pieza = con_legales_whatsapp("Aprovechá 15 % de descuento en Cocina. Comprá fácil en un clic: [link]",
                                 "15% de descuento en Cocina")
    assert pieza.startswith("Aprovechá 15 % de descuento en Cocina. Comprá fácil en un clic.\n\n")


def test_el_link_de_bases_no_se_repite_en_el_cuerpo():
    # Consulta 3, seguimiento del 2026-12-08: "Bases: hornero.com.ar/bases" quedaba dos veces.
    confirmados = "15% en Cocina. Vigencia del 1 al 31 de diciembre de 2026, bases en hornero.com.ar/bases."
    pieza = con_legales_whatsapp("Hola, {nombre}. 15 % de descuento en Cocina. 🍳\n\nBases: hornero.com.ar/bases",
                                 confirmados, {"vigencia": "del 1 al 31 de diciembre de 2026",
                                               "link_bases": "hornero.com.ar/bases"})
    assert pieza.count("hornero.com.ar/bases") == 1


def test_porcentaje_de_ahorro_cuenta_como_promocion():
    # Consulta 3 del 2026-12-08: "15 % de ahorro" no armaba los legales.
    pieza = con_legales_whatsapp("Equipá tu cocina con 15 % de ahorro. 👉 [link a Cocina]\n"
                                 "Válido hasta [fecha]. No acumulable.", PEDIDO_WA)
    assert pieza.endswith("Válido hasta [DD/MM]. No acumulable. Bases y condiciones: [link]")
    assert "[link a Cocina]" not in pieza


def test_primicia_es_exclusividad_no_confirmada():
    # Consulta 1 del 2026-12-08: "Como cliente Premium, tenés la primicia".
    pedido = "Armá un post de Instagram para clientes Premium anunciando la nueva colección de muebles de exterior."
    pieza = "Descubrí la nueva colección de muebles de exterior. Como cliente Premium, tenés la primicia."
    assert "afirma exclusividad no confirmada" in pendientes_publicacion(pieza, pedido, "Instagram")


# --- Repetición con el historial (2026-12-08) ---------------------------------------------------

def _historial_de_prueba(tmp_path, monkeypatch):
    from etapa1 import tools
    ruta = tmp_path / "historial.csv"
    ruta.write_text("fecha,canal,segmento,titulo,texto\n"
                    '2026-12-07 00:12,WhatsApp,Nuevos,WhatsApp 15% Cocina,"Hola, {nombre}. Te damos 15 % de '
                    'descuento en toda la línea de Cocina. Elegí lo que necesites y comprá fácil en Hornero. 🍳\n\n'
                    'Válido hasta 31/12. No acumulable. Bases y condiciones: hornero.com.ar/bases"\n',
                    encoding="utf-8")
    monkeypatch.setattr(tools, "RUTA_HISTORIAL", ruta)


def test_copiar_frases_del_historial_se_marca(tmp_path, monkeypatch):
    _historial_de_prueba(tmp_path, monkeypatch)
    pieza = ("Hola, {nombre}. 🎉 15% de descuento en toda la línea de Cocina. Elegí lo que necesites "
             "y comprá fácil en Hornero.")
    avisos = agentes.frases_del_historial(pieza, "Nuevos", PEDIDO_WA)
    assert len(avisos) == 1 and "WhatsApp 15% Cocina" in avisos[0]
    # Otro segmento no recibió esa pieza.
    assert agentes.frases_del_historial(pieza, "Premium", PEDIDO_WA) == []


def test_saludo_legales_y_descuento_del_pedido_no_cuentan_como_repeticion(tmp_path, monkeypatch):
    _historial_de_prueba(tmp_path, monkeypatch)
    pieza = ("Hola, {nombre}. Te damos 15 % de descuento para renovar tu cocina. 🍳\n\n"
             "Válido hasta 31/12. No acumulable. Bases y condiciones: hornero.com.ar/bases")
    assert agentes.frases_del_historial(pieza, "Nuevos", PEDIDO_WA) == []


def test_lo_que_trae_el_pedido_no_es_repeticion(tmp_path, monkeypatch):
    _historial_de_prueba(tmp_path, monkeypatch)
    pedido = "WhatsApp para Nuevos: 15% de descuento en toda la línea de Cocina."
    pieza = "Hola, {nombre}. Tenés 15% de descuento en toda la línea de Cocina. Vení a elegir. 🍳"
    assert agentes.frases_del_historial(pieza, "Nuevos", pedido) == []


def test_suponer_un_retraso_es_una_afirmacion_no_confirmada():
    # Consulta 2 del 2026-12-08: "El retraso en la entrega fue un error".
    pieza = "Asunto: Sentimos lo ocurrido\nHola, {nombre}:\nEl retraso en la entrega fue un error y te pedimos disculpas."
    assert "supone qué problema tuvo el cliente" in pendientes_publicacion(pieza, PEDIDO_EMAIL, "Email")
    # Si el usuario dijo que fue una demora, no se marca.
    pedido = "Escribí un email para clientes cuya entrega tuvo un retraso."
    assert "supone qué problema tuvo el cliente" not in pendientes_publicacion(
        "Asunto: Perdón\nHola, {nombre}:\nSabemos que tu entrega tuvo un retraso.", pedido, "Email")


def test_la_frase_que_recomienda_la_guia_no_es_repeticion(tmp_path, monkeypatch):
    # Consulta 2: la guía recomienda "Sabemos que tu experiencia no fue la que esperabas" y un email
    # del historial ya la usó; no se puede marcar como repetición.
    from etapa1 import tools
    ruta = tmp_path / "historial.csv"
    ruta.write_text('fecha,canal,segmento,titulo,texto\n2026-10-23 11:00,Email,Recurrentes,Recuperación,'
                    '"Sabemos que tu experiencia no fue la que esperabas, y te pedimos disculpas."\n',
                    encoding="utf-8")
    monkeypatch.setattr(tools, "RUTA_HISTORIAL", ruta)
    monkeypatch.setattr(tools, "CHUNKS", ['Preferimos "Sabemos que tu experiencia no fue la que esperabas".'])
    pieza = "Asunto: Perdón\nHola, {nombre}:\nSabemos que tu experiencia no fue la que esperabas."
    assert agentes.frases_del_historial(pieza, "Todos", PEDIDO_EMAIL) == []


def test_manejar_desde_la_app_es_una_caracteristica_no_confirmada():
    pieza = "Título: Aire nuevo 🌬️\nTexto: Conocé los aires que podés gestionar desde la app."
    assert "atribuye características de producto no confirmadas" in pendientes_publicacion(
        pieza, "Armá un push para clientes Recurrentes sobre aires acondicionados.", "Push")


def _revisor_con_respuestas(monkeypatch, respuestas):
    llamadas = []

    def invocar(agente, texto):
        llamadas.append(texto)
        return respuestas[min(len(llamadas), len(respuestas)) - 1], {}
    monkeypatch.setattr(agentes, "invocar", invocar)
    monkeypatch.setattr(agentes, "verificar_afirmaciones", lambda *a, **k: ([], "Ninguna."))
    monkeypatch.setattr(agentes, "frases_del_historial", lambda *a, **k: [])
    return llamadas


ESTADO_PUSH = {"pedido": "Armá un push para clientes Recurrentes sobre aires acondicionados.",
               "brief": "CANAL: Push\nSEGMENTO: Recurrentes", "canal": "Push", "reglas": "",
               "borrador": "Título: Calor\nTexto: Mirá los aires en la app.", "quiere_guardar": False,
               "datos_confirmados": "", "detalle": []}


def _push(texto):
    return f"VEREDICTO: Aprobada\nNOMBRE INTERNO: Push\nPIEZA FINAL:\nTítulo: Llegó el calor ☀️\nTexto: {texto}"


def test_si_la_correccion_agrega_un_problema_hay_otra_vuelta(monkeypatch):
    # Consulta 4: la segunda corrección escribió "nueva línea"; ahora hay una tercera.
    llamadas = _revisor_con_respuestas(monkeypatch, [
        _push("Mirá los aires que gestionás desde la app."),
        _push("Conocé la nueva línea de aires en la app."),
        _push("Mirá los aires para tu casa en la app.")])
    salida = agentes.nodo_revisor(dict(ESTADO_PUSH))
    assert len(llamadas) == 3
    assert salida["estado"] == "ok" and "nueva línea" not in salida["pieza_final"]


def test_lo_que_el_revisor_no_puede_arreglar_no_dispara_otra_vuelta(monkeypatch):
    # El WhatsApp sin vigencia sigue pendiente después de corregir: no tiene sentido otra vuelta.
    pieza = ("VEREDICTO: Aprobada\nNOMBRE INTERNO: W\nPIEZA FINAL:\nHola, {nombre}. 15 % de descuento "
             "en Cocina. 🍳\n\nVálido hasta [DD/MM]. No acumulable. Bases y condiciones: [link]")
    llamadas = _revisor_con_respuestas(monkeypatch, [pieza])
    estado = {"pedido": PEDIDO_WA, "brief": "CANAL: WhatsApp\nSEGMENTO: Nuevos", "canal": "WhatsApp",
              "reglas": "", "borrador": pieza, "quiere_guardar": False, "datos_confirmados": PEDIDO_WA,
              "detalle": [], "datos_legales": {}}
    agentes.nodo_revisor(estado)
    assert len(llamadas) == 1  # solo la revisión: faltan datos del usuario, no hay qué corregir


def test_el_push_no_lleva_boton(monkeypatch):
    _revisor_con_respuestas(monkeypatch, [_push("Mirá los aires para tu casa en la app.\nBotón: [texto del botón]")])
    salida = agentes.nodo_revisor(dict(ESTADO_PUSH))
    assert "Botón" not in salida["pieza_final"] and salida["estado"] == "ok"


def test_el_aviso_de_repeticion_cita_la_oracion_original(tmp_path, monkeypatch):
    _historial_de_prueba(tmp_path, monkeypatch)
    pieza = "Hola, {nombre}. Este diciembre, 15 % en Cocina. Elegí lo que necesites y comprá fácil. 🍳"
    avisos = agentes.frases_del_historial(pieza, "Nuevos", PEDIDO_WA)
    assert '"Elegí lo que necesites y comprá fácil en Hornero."' in avisos[0]


def test_la_imagen_sugerida_sin_corchetes():
    from etapa1.reglas_marca import linea_de_imagen
    assert linea_de_imagen("Texto\nImagen sugerida: [un living fresco]") == "Imagen sugerida: un living fresco"


def test_tu_primera_compra_y_cuotas_son_condiciones_no_confirmadas():
    confirmados = PEDIDO_WA + " vale hasta el 31/12, bases en hornero.com.ar/bases"
    for frase in ("Tu primera compra en Cocina tiene 15 % de descuento.",
                  "15 % de descuento en Cocina. Elegí lo que necesites y pagá en cuotas."):
        pieza = f"Hola, {{nombre}}. {frase}\n\nVálido hasta 31/12. No acumulable. Bases y condiciones: hornero.com.ar/bases"
        assert "agrega condiciones de la promoción no confirmadas" in pendientes_publicacion(
            pieza, confirmados, "WhatsApp"), frase


def test_una_repeticion_que_sigue_tiene_otra_vuelta(monkeypatch):
    llamadas = _revisor_con_respuestas(monkeypatch, [_push("Uno."), _push("Dos."), _push("Tres.")])
    seguidas = iter([["repite frases de X"], ["repite frases de X"], []])
    monkeypatch.setattr(agentes, "frases_del_historial", lambda *a, **k: next(seguidas, []))
    agentes.nodo_revisor(dict(ESTADO_PUSH))
    assert len(llamadas) == 3


# --- Ronda final del 2026-12-08 -----------------------------------------------------------------

def test_marca_mal_escrita():
    _, problemas = controlar_pieza("Hola, {nombre}. Comprá fácil en Horhornero. 🍳", "WhatsApp", PEDIDO_WA)
    assert any("Horhornero" in p for p in problemas)
    _, problemas = controlar_pieza("Hornero te espera. Ideas para hornear. #HorneroEnCasa hornero.com.ar/x",
                                   "WhatsApp", "hornero.com.ar/x")
    assert not any("marca" in p for p in problemas)


def test_link_de_bases_dentro_de_una_oracion_larga():
    confirmados = PEDIDO_WA + "\nLa vigencia es del 1 al 31 de diciembre de 2026 y las bases están en hornero.com.ar/bases."
    datos = {"vigencia": "del 1 al 31 de diciembre de 2026", "link_bases": "hornero.com.ar/bases"}
    pieza = con_legales_whatsapp("Hola, {nombre}. Renová tu cocina para las fiestas y aprovechá un 15 % de "
                                 "descuento en la categoría Cocina. 👉 hornero.com.ar/bases", confirmados, datos)
    assert pieza.count("hornero.com.ar/bases") == 1 and "👉" not in pieza


def test_ahorro_del_producto_no_confirmado_pero_si_el_descuento():
    pedido = "Armá un push para clientes Recurrentes sobre aires acondicionados."
    pieza = "Título: Aire que cuida tu bolsillo\nTexto: Descubrí modelos con más confort y ahorro."
    assert "atribuye características de producto no confirmadas" in pendientes_publicacion(pieza, pedido, "Push")
    pieza_wa = "Hola, {nombre}. Sumá 15 % de ahorro en Cocina."
    assert "atribuye características de producto no confirmadas" not in pendientes_publicacion(
        pieza_wa, PEDIDO_WA, "WhatsApp")


def test_el_brief_con_lanzamiento_se_reescribe(monkeypatch):
    brief = ("CANAL: Push\nSEGMENTO: Recurrentes\nSITUACIÓN: Lanzamiento de aires\nOBJETIVO: x\n"
             "MENSAJE CLAVE: la nueva generación de aires")
    monkeypatch.setattr(agentes, "invocar", lambda agente, texto: (brief, {"messages": []}))
    monkeypatch.setattr(agentes, "leer_historial", SimpleNamespace(invoke=lambda *_: "nada"))
    monkeypatch.setattr(agentes, "buscar_en_guia", SimpleNamespace(invoke=lambda *_: "guía"))
    salida = agentes.nodo_estratega({"pedido": "Armá un push para Recurrentes sobre aires acondicionados.",
                                     "datos_confirmados": ""})
    assert "SITUACIÓN: contenido (el pedido NO anuncia un lanzamiento" in salida["brief"]


def test_el_push_no_lleva_link(monkeypatch):
    _revisor_con_respuestas(monkeypatch, [_push("Descubrí los aires para tu casa. Entrá [link]")])
    salida = agentes.nodo_revisor(dict(ESTADO_PUSH))
    assert "Entrá a la app" in salida["pieza_final"] and "[link]" not in salida["pieza_final"]


def test_si_el_pedido_anuncia_algo_nuevo_el_lanzamiento_no_se_marca():
    pedido = "Armá un post de Instagram para clientes Premium anunciando la nueva colección de muebles de exterior."
    pieza = "Conocé la nueva línea de muebles de exterior. Link en la bio. #HorneroEnCasa #Deco #Exterior"
    assert "anuncia un lanzamiento no confirmado" not in pendientes_publicacion(pieza, pedido, "Instagram")
    assert not any(a.startswith("anuncia") for a in control_del_brief("SITUACIÓN: Lanzamiento", pedido))
    # Sin novedad en el pedido, sí.
    assert "anuncia un lanzamiento no confirmado" in pendientes_publicacion(
        "Título: Llegó la nueva línea de aires\nTexto: Mirala en la app.",
        "Armá un push para clientes Recurrentes sobre aires acondicionados.", "Push")


def test_fechas_escritas_con_palabras_o_numeros_son_las_mismas():
    assert agentes.fechas_mencionadas("del 1 al 31 de diciembre de 2026") == {"1/12", "31/12"}
    assert agentes.fechas_mencionadas("del 01/12 al 31/12") == {"1/12", "31/12"}
    confirmados = PEDIDO_WA + "\nLa vigencia es del 1 al 31 de diciembre de 2026 y las bases están en hornero.com.ar/bases."
    pieza = ("Hola, {nombre}. 15 % de descuento en Cocina del 01/12 al 31/12. 🍳\n\nVálido del 1 al 31 de "
             "diciembre de 2026. No acumulable. Bases y condiciones: hornero.com.ar/bases")
    assert "incluye fechas no confirmadas en el pedido" not in pendientes_publicacion(
        pieza, confirmados, "WhatsApp", confirmados, vigencia_confirmada="del 1 al 31 de diciembre de 2026")
    assert "incluye fechas no confirmadas en el pedido" in pendientes_publicacion(
        pieza.replace("31/12", "15/01"), confirmados, "WhatsApp", confirmados)


def test_un_link_del_historial_no_pasa_por_compartir_el_dominio():
    # hornero.com.ar/cocina salió del historial; el usuario solo dio hornero.com.ar/bases.
    confirmados = "Las bases están en hornero.com.ar/bases."
    pieza = "Hola, {nombre}. 15 % en Cocina. 👉 hornero.com.ar/cocina"
    assert "incluye enlaces no confirmados por el usuario" in pendientes_publicacion(pieza, confirmados, "WhatsApp")
    assert "incluye enlaces no confirmados por el usuario" not in pendientes_publicacion(
        "Bases y condiciones: hornero.com.ar/bases.", confirmados, "WhatsApp")


def test_la_alerta_al_revisor_dice_la_frase(monkeypatch):
    llamadas = _revisor_con_respuestas(monkeypatch, [
        "VEREDICTO: Aprobada\nNOMBRE INTERNO: P\nPIEZA FINAL:\nTítulo: Aire que cuida tu bolsillo\nTexto: Mirá en la app.",
        _push("Mirá los aires en la app.")])
    agentes.nodo_revisor(dict(ESTADO_PUSH))
    assert "'cuida tu bolsillo'" in llamadas[1]


def test_el_push_no_lleva_marcadores_al_final(monkeypatch):
    _revisor_con_respuestas(monkeypatch, [_push("Entrá y elegí el modelo ideal. [CTA]")])
    salida = agentes.nodo_revisor(dict(ESTADO_PUSH))
    assert "[CTA]" not in salida["pieza_final"] and salida["estado"] == "ok"


def test_el_push_no_deja_lineas_de_marcadores_ni_vinetas_sueltas(monkeypatch):
    # Consulta 4 del 2026-12-08: "[texto del botón CTA] –" y " •" quedaban solos en una línea.
    _revisor_con_respuestas(monkeypatch, [_push("Mirá los aires en la app.\n\n[texto del botón CTA] –\n •")])
    salida = agentes.nodo_revisor(dict(ESTADO_PUSH))
    assert "[texto" not in salida["pieza_final"] and "•" not in salida["pieza_final"]
    assert "\n\n\n" not in salida["pieza_final"] and salida["estado"] == "ok"


def test_la_pieza_no_lleva_negritas_de_markdown(monkeypatch):
    _revisor_con_respuestas(monkeypatch, [_push("**Mirá** los aires en la app.")])
    salida = agentes.nodo_revisor(dict(ESTADO_PUSH))
    assert "**" not in salida["pieza_final"] and "Mirá los aires" in salida["pieza_final"]


def test_la_oferta_del_pedido_no_es_repeticion_pero_el_resto_si(tmp_path, monkeypatch):
    _historial_de_prueba(tmp_path, monkeypatch)
    oferta = "Hola, {nombre}. Tenés 15 % de descuento en toda la línea de Cocina. Renová tu mesa. 🍳"
    assert agentes.frases_del_historial(oferta, "Nuevos", PEDIDO_WA) == []
    copia = "Hola, {nombre}. Renová tu mesa con 15 % en Cocina. Elegí lo que necesites y comprá fácil en Hornero."
    assert len(agentes.frases_del_historial(copia, "Nuevos", PEDIDO_WA)) == 1


ESTADO_IG = {"pedido": "Armá un post de Instagram para clientes Premium anunciando la nueva colección de muebles de exterior.",
             "brief": "CANAL: Instagram\nSEGMENTO: Premium", "canal": "Instagram", "reglas": "",
             "borrador": "x", "quiere_guardar": False, "detalle": [],
             "datos_confirmados": "Armá un post de Instagram para clientes Premium anunciando la nueva colección de muebles de exterior."}


def test_instagram_sin_marcadores_de_link_ni_legales_sin_promo(monkeypatch):
    pieza = ("VEREDICTO: Aprobada\nNOMBRE INTERNO: P\nPIEZA FINAL:\nDescubrí la nueva colección de muebles "
             "de exterior. 🌿\nLink en la bio 👉 [link a la colección]\n#HorneroEnCasa #Deco #Exterior\n"
             "*Consulta términos y condiciones en la app.")
    _revisor_con_respuestas(monkeypatch, [pieza])
    salida = agentes.nodo_revisor(dict(ESTADO_IG))
    assert "[link" not in salida["pieza_final"] and "condiciones" not in salida["pieza_final"]
    assert "Link en la bio" in salida["pieza_final"] and salida["estado"] == "ok"


def test_caracteristicas_de_aires_inventadas():
    pedido = "Armá un push para clientes Recurrentes sobre aires acondicionados."
    for texto in ("Descubrí aires de última generación.", "Descubrí aires más silenciosos.",
                  "Elegí tu modelo y gestioná todo desde la app."):
        assert "atribuye características de producto no confirmadas" in pendientes_publicacion(
            f"Título: Aires\nTexto: {texto}", pedido, "Push"), texto


def test_el_push_no_queda_cortado(monkeypatch):
    _revisor_con_respuestas(monkeypatch, [_push("Entrá a la app y descubrí los modelos: [link a la categoría]")])
    salida = agentes.nodo_revisor(dict(ESTADO_PUSH))
    assert "descubrí los modelos." in salida["pieza_final"]
    _revisor_con_respuestas(monkeypatch, [_push("Elegí tu modelo. Mirá → [link]")])
    salida = agentes.nodo_revisor(dict(ESTADO_PUSH))
    assert salida["pieza_final"].splitlines()[1].endswith("Mirá en la app.")


def test_control_total_es_una_caracteristica_no_confirmada():
    patron = agentes.AFIRMACIONES["atribuye características de producto no confirmadas"]
    for texto in ("Descubrí nuevas ventajas y control total.", "Controlá tu clima con un toque.",
                  "Aire fresco, consumo bajo", "Descubrí aires que cuidan tu confort y el planeta."):
        assert agentes.afirmaciones_sin_confirmar(patron, texto, "Armá un push sobre aires acondicionados.")


def test_si_la_pieza_copia_la_tachadura_del_brief_se_corrige(monkeypatch):
    llamadas = _revisor_con_respuestas(monkeypatch, [
        _push("Descubrí aires [dato no confirmado]. Entrá a la app."),
        _push("Descubrí los aires para tu casa. Entrá a la app.")])
    salida = agentes.nodo_revisor(dict(ESTADO_PUSH))
    assert len(llamadas) == 2 and "dato no confirmado" not in salida["pieza_final"]
    assert salida["estado"] == "ok"


def test_las_afirmaciones_del_brief_se_tachan(monkeypatch):
    brief = ("CANAL: Push\nSEGMENTO: Recurrentes\nSITUACIÓN: contenido\n"
             "MENSAJE CLAVE: aires con eficiencia energética y menor consumo")
    monkeypatch.setattr(agentes, "invocar", lambda agente, texto: (brief, {"messages": []}))
    monkeypatch.setattr(agentes, "leer_historial", SimpleNamespace(invoke=lambda *_: "nada"))
    monkeypatch.setattr(agentes, "buscar_en_guia", SimpleNamespace(invoke=lambda *_: "guía"))
    salida = agentes.nodo_estratega({"pedido": "Armá un push para Recurrentes sobre aires acondicionados.",
                                     "datos_confirmados": ""})
    mensaje = next(l for l in salida["brief"].splitlines() if l.startswith("MENSAJE CLAVE"))
    assert "eficiencia" not in mensaje and "consumo" not in mensaje and "[dato no confirmado]" in mensaje
