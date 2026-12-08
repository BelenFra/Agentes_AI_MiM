"""Controles por código de la etapa 1 (sin LLM): teléfonos, sinónimos de promociones,
afirmaciones del brief y legales de WhatsApp. Salen de las consultas 2, 3 y 4 del 2026-12-06.

Desde la raíz: pytest tests/test_controles_etapa1.py
"""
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
