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
