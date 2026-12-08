"""
agentes.py (etapa 1): pipeline de Marketing con tres agentes en secuencia, armado con un StateGraph.

    pedido ──> ESTRATEGA ──> brief ──> REDACTOR ──> borrador ──> REVISOR ──> pieza final

- Estratega: lee el historial del segmento y la guía (RAG), y decide QUÉ comunicar (el brief).
- Redactor: recibe el pedido, el brief, fuentes recuperadas y reglas del canal.
- Revisor: coteja la pieza contra el pedido, fuentes y medidas del código; corrige.
- Si el pedido dice "guardá", el código guarda la pieza aprobada con la tool guardar_pieza.

Para cuidar el límite de Groq (8000 tokens por minuto), solo el estratega busca información.
Las reglas fijas del canal las agrega el código (reglas_de_marca), así el redactor y el revisor
hacen una sola llamada al LLM cada uno.

main.py solo usa la función responder(): mientras respete lo que devuelve, se puede
cambiar todo lo que hay detrás sin tocar la app de Streamlit.
"""

import operator
import json
import re
import time
import unicodedata
from typing import Annotated, TypedDict

from groq import APIStatusError, BadRequestError, RateLimitError
from langchain.agents import create_agent
from langgraph.graph import END, START, StateGraph

from common.agent_utils import pasos_para_la_app, pide_guardado, resultados_de_tools
from common.config import crear_llm
from common.trazabilidad import invocar_observado, registrar, error_publico
from etapa1.reglas_marca import (DIRECCION, REGLAS_POR_CANAL, controlar_pieza, linea_de_imagen,
                                 reglas_de_marca,
                                 sin_imagen_sugerida, telefonos_no_confirmados)
from etapa1.tools import buscar_en_guia, buscar_en_historial, guardar_pieza, leer_historial

# "medium" para los agentes con tools: con "low", gpt-oss-20b a veces arma mal el nombre de la tool.
# "low" para los que no usan tools: gasta menos tokens y responde más rápido.
llm_con_tools = crear_llm(esfuerzo="medium")
llm_estratega = crear_llm(esfuerzo="medium", temperatura=0.2)
llm_sin_tools = crear_llm(esfuerzo="low")
llm_redactor = crear_llm(esfuerzo="low", temperatura=0.5)

NO_INVENTAR = (
    "Nunca inventes datos: precios, porcentajes, plazos de entrega, fechas, códigos de descuento, "
    "stock, condiciones de pago, links o direcciones web, datos de contacto (mails, teléfonos), "
    "garantías ni características de los "
    "productos (tecnologías, materiales, funciones, modelos). Tampoco agregues promociones "
    "(descuentos, cuotas, envío sin cargo) que el pedido no menciona. Usá solo los datos que vienen "
    "en el pedido. Si la pieza necesita un dato que no tenés, dejá un marcador entre corchetes, "
    "por ejemplo [fecha de inicio], [link] o [mail de contacto]."
)

FUERA_DE_ALCANCE = "FUERA DE ALCANCE"

FORMATO_POR_CANAL = (
    "Formato según el canal: Email = 'Asunto: ...' y después el cuerpo; Push = 'Título: ...' y "
    "después 'Texto: ...'; Instagram, WhatsApp y LinkedIn = solo el texto."
)


# --------------------------------------------------------------------------
# 1. Los tres agentes: rol, alcance, tono y tools de cada uno
# --------------------------------------------------------------------------

agente_estratega = create_agent(
    model=llm_estratega,
    tools=[leer_historial, buscar_en_guia],
    system_prompt=f"""Sos el estratega de contenidos del equipo de Marketing de Hornero, un e-commerce
argentino de artículos para el hogar y electro.
Tu tarea: a partir del pedido, decidir QUÉ comunicar. No escribís la pieza final.
Alcance: solo pedidos de piezas de marketing de Hornero (post de Instagram, email, WhatsApp, push o
LinkedIn). Si el pedido es otra cosa (una pregunta general, otra área de la empresa, un tema que no
es Hornero), NO uses tools y respondé solo: "{FUERA_DE_ALCANCE}: " y el motivo en una oración.
Pasos:
1. Identificá el canal (Instagram, Email, WhatsApp, Push o LinkedIn) y el segmento (Nuevos,
   Recurrentes, Premium o Todos). Si el pedido no dice el segmento, usá Todos.
2. Usá leer_historial con ese segmento para ver qué se le comunicó hace poco y no repetirlo.
   El historial sirve para evitar repeticiones: una oferta o característica pasada NO autoriza
   anunciarla de nuevo. Si piden no repetir, contrastá la idea central y no solo las palabras.
   Buscá un ángulo concreto distinto, sin copiar el ejemplo anterior.
3. Usá buscar_en_guia UNA vez, para saber cómo hablarle a ese segmento en esa situación
   (por ejemplo, "cómo hablarle a clientes Premium" o "recuperación de clientes con problemas").
Respondé SOLO con un brief con este formato:
CANAL: (uno solo, escrito tal cual: Instagram, Email, WhatsApp, Push o LinkedIn)
SEGMENTO: ...
SITUACIÓN: (promoción, lanzamiento, recuperación de clientes o contenido)
OBJETIVO: ...
MENSAJE CLAVE: ...
DATOS DEL PEDIDO: (solo los que dio el usuario, como un descuento; si no hay, "ninguno")
DATOS PENDIENTES: (lo que falta confirmar antes de publicar; si no falta nada, "ninguno")
QUÉ NO REPETIR: (ángulos o frases que ya se usaron con este segmento)
CÓMO HABLARLE: (lo que dice la guía para este segmento y esta situación)
{NO_INVENTAR}""",
)

agente_redactor = create_agent(
    model=llm_redactor,
    tools=[],
    system_prompt=f"""Sos el redactor del equipo de Marketing de Hornero.
Tu tarea: escribir UNA pieza a partir del brief y las reglas que te pasan. No cambiás la estrategia.
Cumplí todas las reglas del canal y las reglas generales al pie de la letra.
Tono de Hornero: cercano, cálido, claro y práctico, sin exageraciones.
Conservá exactamente los nombres propios, enlaces y datos que dio el usuario. Un enlace
aportado por el usuario se escribe sin corchetes; eso NO confirma sus legales ni vigencia.
Proponé una idea de campaña concreta y reconocible; adaptá el beneficio comunicativo al
segmento sin convertir esa segmentación en exclusividad del producto. Evitá frases genéricas,
corporativas o forzadas. Si es recuperación por un problema, reconocé lo sucedido y pedí
disculpas explícitamente; no prometas una reparación o beneficio que no esté confirmado.
Usá un único llamado principal a la acción. Una vía de asistencia puede aparecer aparte
si fue confirmada, sin competir con el llamado comercial.
No atribuyas ventajas exclusivas, promociones, disponibilidad ni beneficios de producto
sin respaldo explícito en el brief. Un ejemplo histórico no es respaldo.
{FORMATO_POR_CANAL}
Respondé SOLO con la pieza lista para publicar y, al final, una línea "Imagen sugerida: ..." que
describa la imagen que podría acompañarla.
{NO_INVENTAR}""",
)

agente_revisor = create_agent(
    model=llm_sin_tools,
    # Sin tools: si el pedido dice "guardá", la pieza la guarda el CÓDIGO después de que el revisor
    # la aprueba y el control automático confirma que cumple (ver guardar_si_corresponde).
    tools=[],
    system_prompt=f"""Sos el revisor de marca del equipo de Marketing de Hornero.
Tu tarea: controlar que la pieza cumpla las reglas que te pasan y corregirla si hace falta.
Revisá una por una: largo, hashtags, emojis, llamado a la acción, voseo, palabras prohibidas,
plazos de entrega, legales (solo si hay promoción) y que no haya datos inventados que no estén
en el brief (precios, plazos, fechas, códigos, características de productos).
Comprobá además gramática, naturalidad, una idea propia y adaptación sustantiva al segmento.
No cambies nombres propios ni pongas entre corchetes un enlace ya proporcionado.
Si el usuario pidió no repetir, compará el concepto con el historial, no solo frases literales.
En recuperación por una mala experiencia, exigí una disculpa explícita en el cuerpo; no
agregues cupones, canales de contacto ni medidas correctivas que nadie confirmó.
Comprobá también que no se haya convertido una sugerencia o ejemplo histórico en un hecho
actual y que la pieza no prometa ventajas comerciales no confirmadas.
{FORMATO_POR_CANAL}
Respondé con este formato:
VEREDICTO: Aprobada / Aprobada con cambios
CORRECCIONES: (qué cambiaste y por qué; "ninguna" si no hubo)
NOMBRE INTERNO: (un título corto, de 3 a 6 palabras, que resuma la pieza para el historial)
PIEZA FINAL:
(la pieza completa, ya corregida, con su línea "Imagen sugerida: ...")
{NO_INVENTAR}""",
)

agente_consultas = create_agent(
    model=llm_con_tools,
    tools=[buscar_en_guia, buscar_en_historial],
    system_prompt="""Respondés dudas sobre comunicaciones de Marketing de Hornero usando
la guía y, si es pertinente, el historial de piezas. No redactás una campaña nueva.
Buscá evidencia antes de responder. El historial muestra campañas pasadas: no confirma
direcciones, ofertas, canales ni políticas vigentes. Si no hay un dato de contacto
verificado, decí explícitamente que no figura en las fuentes consultadas y qué dato
se necesita confirmar. No inventes correos, enlaces, teléfonos ni medidas operativas.
Respondé en español rioplatense, claro y breve; citá la fuente consultada por nombre.""",
)


# --------------------------------------------------------------------------
# 2. El estado: lo que viaja de un agente al siguiente
# --------------------------------------------------------------------------

# --------------------------------------------------------------------------
# Patrones de datos que una pieza no puede afirmar si el pedido no los trae
# --------------------------------------------------------------------------

# Promociones y beneficios. "Sin cargo" suelto cuenta: "tu próxima compra, sin cargo" promete un
# beneficio aunque no diga "envío" (pasó en la consulta 2 del 2026-12-06).
# "15 % de ahorro" y "15% OFF" también son el descuento (consulta 3 del 2026-12-08: con "ahorro" no
# se armaban los legales).
PROMOCION = (r"\b(?:\d+(?:[.,]\d+)?\s*%\s*(?:de\s*)?(?:descuento|ahorro|off)|descuento|cup[oó]n|"
             r"bonificaci[oó]n|bonificad[oa]s?|cuotas?\s+sin\s+inter[eé]s|sin\s+cargo|"
             r"sin\s+costo|gratis|de\s+regalo|te\s+regalamos|reintegro)\b")
TIPO_PROMO = (r"\b(?:descuento|cup[oó]n|bonificaci[oó]n|promo(?:ci[oó]n)?|oferta|"
              r"cuotas?\s+sin\s+inter[eé]s|sin\s+cargo|sin\s+costo|gratis|regalo|reintegro)\b")

AFIRMACIONES = {
    "anuncia un lanzamiento no confirmado":
        r"\b(?:nuev[oa]s?\s+(?:gama|l[ií]nea|colecci[oó]n|generaci[oó]n|modelos?)|lanzamiento)\b",
    "atribuye características de producto no confirmadas":
        r"\b(?:inverter|wi[ -]?fi|tecnolog[ií]a|innovaci[oó]n(?:es)?|rendimiento|inteligentes?|"
        r"eficiencia(?:\s+energ[eé]tica)?|ahorr(?:o|[aá]s|a)\s+(?:de\s+)?energ[ií]a|"
        r"desde\s+(?:el|tu)\s+(?:m[oó]vil|celular|tel[eé]fono)|garant[ií]a\s+extendida)\b",
    # Sin exigir "ya": "mejoramos la coordinación con el transportista" también afirma algo de la
    # operación que nadie confirmó (consulta 2 del 2026-12-06).
    "afirma condiciones operativas no confirmadas":
        r"\b(?:(?:ya\s+)?(?:estamos\s+)?(?:reforzando|revisando|mejorando|implementando|"
        r"optimizando)|reforzamos|revisamos|mejoramos|implementamos|optimizamos|incorporamos|"
        r"atenci[oó]n\s+(?:por\s+)?(?:chat|whatsapp)|"
        r"(?:escrib[ií]|contact[aá]|consult[aá]).{0,25}(?:chat|whatsapp|mail)|"
        r"todos\s+los\s+productos)\b",
    # Restricciones que achican la promoción: "15 % de descuento en tu primera compra" cuando el
    # pedido solo decía "15% de descuento en Cocina" (consulta 3 del 2026-12-08). Solo las frases
    # que condicionan el beneficio: "motivar la primera compra" en el objetivo del brief no cuenta.
    "agrega condiciones de la promoción no confirmadas":
        # No incluye "compras superiores a" ni "con tarjetas de": son parte de los legales de la
        # guía (envío sin cargo y cuotas) y se marcarían en piezas correctas.
        r"\b(?:(?:en|para|con)\s+(?:tu|su|la)\s+primera\s+compra|(?:compra|monto)\s+m[ií]nim[oa]|"
        r"solo\s+(?:por\s+)?(?:hoy|esta\s+semana|este\s+fin\s+de\s+semana))\b",
}


def afirmaciones_sin_confirmar(patron: str, texto: str, confirmado: str) -> list[str]:
    """Frases del texto que cumplen el patrón y no aparecen tal cual en lo confirmado.

    Se compara frase por frase y no por categoría: antes, "Escribí un email" en el pedido cumplía
    una parte del patrón de condiciones operativas y eso alcanzaba para dar por confirmado
    "mejoramos la coordinación con el transportista" (consulta 2 del 2026-12-06)."""
    confirmado = confirmado.casefold()
    return [m.group(0) for m in re.finditer(patron, texto, re.IGNORECASE)
            if m.group(0).casefold() not in confirmado]


def control_del_brief(brief: str, pedido: str) -> list[str]:
    """Afirmaciones del brief que el pedido no trae (sin LLM).

    El revisor toma el brief como verdadero: si el estratega inventa "una nueva línea de aires
    inteligentes", el revisor no la saca aunque el control de la pieza la marque (consulta 4 del
    2026-12-06). Por eso el código revisa el brief antes de que llegue al redactor."""
    avisos = []
    for aviso, patron in AFIRMACIONES.items():
        frases = afirmaciones_sin_confirmar(patron, brief, pedido)
        if frases:
            avisos.append(f'{aviso} ("{frases[0]}")')
    promo = re.search(PROMOCION, brief, re.IGNORECASE)
    if promo and not re.search(TIPO_PROMO, pedido, re.IGNORECASE):
        avisos.append(f'propone una promoción que el pedido no trae ("{promo.group(0)}")')
    for telefono in telefonos_no_confirmados(brief, pedido):
        avisos.append(f'incluye un teléfono que el pedido no trae ("{telefono}")')
    return avisos


# --------------------------------------------------------------------------
# Verificador: la parte "agente" del control de datos no confirmados
# --------------------------------------------------------------------------

VERIFICADOR = """Sos el verificador de datos de Hornero. Comparás una pieza de marketing con lo que
el usuario confirmó y listás las AFIRMACIONES DE LA PIEZA QUE EL USUARIO NO CONFIRMÓ:
beneficios o promociones (aunque usen sinónimos: "sin costo", "de regalo", "te lo bonificamos"),
características o funciones de productos, lanzamientos o productos nuevos, medidas de la empresa
("mejoramos", "sumamos controles"), plazos, precios, porcentajes, fechas, stock, datos de contacto.

NO marques:
- lo que está en lo confirmado, aunque esté dicho con otras palabras ("15% en Cocina" confirma
  "15 % de descuento en la categoría Cocina");
- marcadores entre corchetes ([link], [DD/MM], [beneficio]): son huecos para completar, no datos;
- la línea de legales ("Válido hasta...", "No acumulable", "Bases y condiciones: ..."): la arma el
  código con los datos confirmados;
- invitaciones o frases de tono sin datos concretos ("descubrí", "comprá fácil", "pensada para vos");
- el llamado a la acción que pide la guía para el canal ("Link en la bio", "Encontralo en la app",
  "Entrá a la app"): es el formato del canal, no un dato;
- lo que un producto hace por definición (un aire acondicionado enfría, una silla sirve para sentarse).
Ante la duda, no marques: solo afirmaciones concretas que alguien podría reclamar.

Respondé SOLO un array JSON de strings, cada uno con la frase textual de la pieza y entre
paréntesis qué afirma. Si no hay nada que marcar, respondé []."""


def llamados_de_la_guia(canal: str) -> list[str]:
    """Las frases de llamado a la acción que la guía da para el canal ("Link en la bio"...)."""
    return re.findall(r'"([^"]+)"', REGLAS_POR_CANAL.get(canal, {}).get("llamado", ""))


def es_llamado_de_la_guia(duda: str, canal: str) -> bool:
    """True si lo que marcó el verificador es solo el llamado a la acción de la guía.

    En la consulta 1 del 2026-12-08 el verificador marcó "Link en la bio", el revisor lo cambió por
    "[link a la bio]" y la pieza quedó como borrador pendiente, aunque la guía pide esa frase."""
    frase = _comparable(re.split(r"\s+\(", duda, maxsplit=1)[0]).strip(" .!¡\"'")
    return any(frase == _comparable(llamado) for llamado in llamados_de_la_guia(canal))


def verificar_afirmaciones(pieza: str, confirmados: str, canal: str = "") -> tuple[list[str], str]:
    """Pide al LLM las afirmaciones de la pieza que el usuario no confirmó.

    El código busca palabras exactas ("envío sin cargo"); el LLM entiende sinónimos ("sin costo",
    "de regalo"). Devuelve (dudas, texto para el detalle). Lo que marca va al revisor como
    corrección pendiente, pero no bloquea el guardado. Si falla, lo deja escrito en el detalle."""
    mensajes = [{"role": "system", "content": VERIFICADOR},
                {"role": "user", "content": f"LO QUE EL USUARIO CONFIRMÓ:\n{confirmados}\n\n"
                                            f"PIEZA:\n{sin_imagen_sugerida(pieza)}"}]
    try:
        respuesta = llm_sin_tools.invoke(mensajes).content
        lista = json.loads(re.search(r"\[.*\]", respuesta, re.DOTALL).group(0))
        dudas = [str(d).strip() for d in lista if str(d).strip()]
        dudas = [d for d in dudas if not es_llamado_de_la_guia(d, canal)]
    except Exception as error:  # noqa: BLE001 - el verificador es una ayuda, no un requisito
        return [], f"No se pudo verificar ({type(error).__name__}); queda el control por código."
    return dudas, ("\n".join(f"- {d}" for d in dudas) if dudas else
                   "Ninguna afirmación sin confirmar.")


# --------------------------------------------------------------------------
# Legales de WhatsApp: los arma el código
# --------------------------------------------------------------------------

# Sacar los legales de un texto: marcadores tipo "[link a bases y condiciones]" y oraciones con
# vigencia, "no acumulable", "bases y condiciones" o "agotar stock".
_MARCADOR_LEGAL = re.compile(r"\[[^\]\n]*(?:bases|condiciones|legal|vigencia|DD/MM)[^\]\n]*\]",
                             re.IGNORECASE)
# Una oración termina en ".", "!" o "?" seguido de espacio o del final: así un link como
# "hornero.com.ar/bases" no se corta en el primer punto.
_LETRA = r"(?:[^.!?\n]|[.!?](?=[^\s.!?]))"
# "Válido" suelto al final de una oración: queda cuando el LLM escribió "Válido [hasta DD/MM]." y
# se borró el marcador (auditoría del 2026-12-08, M3c: "Válido ." antes de la línea de legales).
_ORACION_LEGAL = re.compile(_LETRA + r"*\b(?:v[aá]lid[oa]s?\s+(?:del?|hasta)|vigencia|no\s+acumulable|"
                            r"bases\s+y\s+condiciones|agotar\s+stock|t[eé]rminos\s+y\s+condiciones|"
                            r"v[aá]lid[oa]s?(?=[ \t]*(?:[.!?\n]|$)))"
                            + _LETRA + r"*[.!?]?", re.IGNORECASE)
_MARCADOR_LINK = re.compile(r"\[[^\]\n]*\b(?:link|enlace|url)\b[^\]\n]*\]", re.IGNORECASE)
_FECHA = r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b"
_LINK = re.compile(r"(?:https?://)?(?<![@\w])[\w-]+(?:\.[\w-]+)+/\S*|https?://\S+", re.IGNORECASE)

# La vigencia y el link de las bases los encuentra el LLM y los verifica el código.
# Antes los buscaba solo el código, con patrones: "del 1 al 31 de diciembre de 2026" y "bases.com"
# no los reconocía y la pieza quedaba con [DD/MM] y [link] (auditoría del 2026-12-08: M3, M3.a,
# M3.b y M3c). Agregar patrones siempre deja afuera otra forma de escribirlo; entender qué parte del
# mensaje es la vigencia es trabajo de lenguaje. El código solo acepta lo que está literal en los
# mensajes del usuario: el LLM puede no encontrar un dato, pero no puede inventar uno.
EXTRACTOR_LEGALES = """Leés los mensajes de un usuario que pide una pieza de marketing con una promoción.
Buscá dos datos, solo si el usuario los escribió:
- "vigencia": desde y/o hasta cuándo vale la promoción (por ejemplo "del 1 al 31 de diciembre",
  "hasta el 15/12", "todo diciembre"). "Hasta agotar stock" no es una fecha: no lo incluyas.
- "link_bases": el enlace a las bases y condiciones. No uses el enlace del llamado a la acción
  (el de la tienda o la categoría) ni un correo.
Copiá cada valor LETRA POR LETRA como aparece en los mensajes: no cambies el formato de las fechas
ni completes nada. Si un dato no está, dejalo vacío. Si el usuario lo cambió, usá el último.
Respondé SOLO un objeto JSON: {"vigencia": "...", "link_bases": "..."}"""


def _comparable(texto: str) -> str:
    # Para comparar con los mensajes: sin mayúsculas, comillas ni diferencias de espacios.
    return " ".join(re.sub(r"[\"“”'‘’]", "", texto).casefold().split())


def dato_literal(valor, confirmados: str) -> str:
    """El valor si aparece tal cual en los mensajes del usuario; si no, vacío."""
    valor = re.sub(r"^[\s\"“”'‘’]+|[\s\"“”'‘’.,;]+$", "", str(valor or ""))
    return valor if valor and _comparable(valor) in _comparable(confirmados) else ""


def extraer_datos_legales(confirmados: str) -> tuple[dict, str]:
    """Pide al LLM la vigencia y el link de las bases; devuelve solo lo que el código verificó.

    Devuelve (datos, texto para el detalle). Si el LLM falla, datos queda vacío y los legales se
    arman como antes, con los patrones del código."""
    mensajes = [{"role": "system", "content": EXTRACTOR_LEGALES},
                {"role": "user", "content": f"MENSAJES DEL USUARIO:\n{confirmados}"}]
    try:
        respuesta = llm_sin_tools.invoke(mensajes).content
        leido = json.loads(re.search(r"\{.*\}", respuesta, re.DOTALL).group(0))
    except Exception as error:  # noqa: BLE001 - es una ayuda: sin ella quedan los patrones
        return {}, f"No se pudieron leer ({type(error).__name__}); se usan los patrones del código."
    datos = {"vigencia": dato_literal(leido.get("vigencia"), confirmados),
             "link_bases": dato_literal(leido.get("link_bases"), confirmados)}
    if "@" in datos["link_bases"] or " " in datos["link_bases"] or "." not in datos["link_bases"]:
        datos["link_bases"] = ""
    lineas = []
    for campo in ("vigencia", "link_bases"):
        propuesto = str(leido.get(campo) or "").strip()
        if datos[campo]:
            lineas.append(f"{campo}: {datos[campo]}")
        elif propuesto:
            lineas.append(f"{campo}: descartado ({propuesto!r} no está tal cual en los mensajes)")
        else:
            lineas.append(f"{campo}: no figura")
    return datos, "\n".join(lineas)


_INICIO_VIGENCIA = re.compile(r"\b(?:del?|desde|hasta|durante|tod[oa]s?|a\s+partir)\b", re.IGNORECASE)


def _nucleo_vigencia(fragmento: str) -> str:
    # "La vigencia es del 1 al 31 de diciembre" -> "del 1 al 31 de diciembre".
    inicio = _INICIO_VIGENCIA.search(fragmento)
    return fragmento[inicio.start():] if inicio else fragmento


def _vigencia_legible(fragmento: str) -> str:
    nucleo = _nucleo_vigencia(fragmento)
    return "Válido " + nucleo if _INICIO_VIGENCIA.match(nucleo) else "Válido hasta " + nucleo


def linea_legal_whatsapp(confirmados: str, datos: dict | None = None) -> str:
    """Arma los legales cortos de un WhatsApp con promoción, solo con datos confirmados.

    `datos` son la vigencia y el link que leyó el LLM (extraer_datos_legales). Se vuelven a
    verificar acá; si faltan, se buscan con los patrones del código, como antes."""
    datos = datos or {}
    vigencia_leida = dato_literal(datos.get("vigencia"), confirmados)
    fechas = list(dict.fromkeys(re.findall(_FECHA, confirmados)))  # sin repetidas, en orden
    if vigencia_leida:
        vigencia = _vigencia_legible(vigencia_leida)
    elif len(fechas) >= 2:
        vigencia = f"Válido del {fechas[0]} al {fechas[1]}"
    else:
        vigencia = f"Válido hasta {fechas[0] if fechas else '[DD/MM]'}"
    if (re.search(r"agotar\s+stock", confirmados, re.IGNORECASE)
            and not re.search(r"agotar\s+stock", vigencia, re.IGNORECASE)):
        vigencia += " o hasta agotar stock"
    links = [l.rstrip(".,;") for l in _LINK.findall(confirmados)]
    # Si el usuario dio varios links, va el de las bases (el otro es el del llamado a la acción).
    link = dato_literal(datos.get("link_bases"), confirmados) or next(
        (l for l in links if re.search(r"bases|condiciones|legales", l, re.IGNORECASE)),
        links[0] if len(links) == 1 else "[link]")
    return f"{vigencia}. No acumulable. Bases y condiciones: {link}"


def con_legales_whatsapp(pieza: str, confirmados: str, datos: dict | None = None) -> str:
    """Reemplaza los legales que haya escrito el LLM por la línea fija que arma el código.

    Antes, el revisor agregaba los legales completos de la guía y la pieza pasaba de 300
    caracteres (302 en la consulta 3 del 2026-12-06); la segunda corrección no la acortaba porque
    el LLM no cuenta caracteres. Ahora los legales son siempre los mismos y el control le dice al
    revisor cuántos caracteres le quedan para el resto."""
    if not re.search(PROMOCION, pieza, re.IGNORECASE):
        return pieza
    lineas = pieza.strip().splitlines()
    imagen = [l for l in lineas if re.match(r"^\W*imagen sugerida", l, re.IGNORECASE)]
    texto = "\n".join(l for l in lineas if l not in imagen)
    texto = _ORACION_LEGAL.sub("", _MARCADOR_LEGAL.sub("", texto))
    # La guía permite un solo link corto en WhatsApp, y con promoción ese link es el de las bases.
    # Si el usuario no dio otro link para el llamado, se sacan los marcadores de link del cuerpo:
    # antes, "👉 [link corto]" dejaba la pieza sin guardar aunque el usuario ya hubiera dado la
    # vigencia y el link de las bases (consulta 3 del 2026-12-08).
    # Links distintos: el mismo link aparece dos veces cuando el pedido resuelto repite el mensaje.
    if len({l.rstrip(".,;").casefold() for l in _LINK.findall(confirmados)}) < 2:
        texto = _MARCADOR_LINK.sub("", texto)
        # Lo que presentaba el link y quedó solo ("Más info:", "Entrá acá:").
        texto = re.sub(r"(?m)^[^\S\n]*[^\n:]{0,20}:[^\S\n]*👉?[^\S\n]*$", "", texto)
        # Una frase que terminaba en el link ("Comprá fácil en un clic: [link]") cierra con punto.
        texto = re.sub(r"(?m)(\w)[^\S\n]*:[^\S\n]*👉?[^\S\n]*$", r"\1.", texto)
    texto = "\n".join(re.sub(r"[ \t]+", " ", l).strip().rstrip(" 👉→").strip() for l in texto.splitlines())
    legales = linea_legal_whatsapp(confirmados, datos)
    # El link de las bases ya va en los legales: si el LLM también lo puso en el cuerpo
    # ("Bases: hornero.com.ar/bases"), quedaba repetido (consulta 3 del 2026-12-08).
    link_bases = legales.rsplit("Bases y condiciones: ", 1)[-1]
    if not link_bases.startswith("["):
        texto = "\n".join(l for l in texto.splitlines()
                          if link_bases.casefold() not in l.casefold() or len(l) > 80)
    texto = re.sub(r"\n{3,}", "\n\n", texto).strip()
    return "\n\n".join([texto, legales] + imagen)


def _legales_en_respuesta(respuesta: str, estado: "EstadoMarketing") -> str:
    # Aplica los legales fijos solo a la parte "PIEZA FINAL" de la respuesta del revisor.
    if estado.get("canal") != "WhatsApp":
        return respuesta
    confirmados = estado["pedido"] + "\n" + (estado.get("datos_confirmados") or "")
    datos = estado.get("datos_legales")
    partes = re.split(r"(PIEZA FINAL\W*:\**)", respuesta, maxsplit=1, flags=re.IGNORECASE)
    if len(partes) == 3:
        return partes[0] + partes[1] + "\n" + con_legales_whatsapp(partes[2], confirmados, datos)
    return con_legales_whatsapp(respuesta, confirmados, datos)


class EstadoMarketing(TypedDict):
    pedido: str
    quiere_guardar: bool
    datos_confirmados: str
    referencia_editorial: str
    pedir_variante: bool
    canal: str
    brief: str
    fuentes: str
    reglas: str
    borrador: str
    pieza_final: str
    pieza_publicable: str
    pedido_validacion: str
    estado: str
    pendientes: list[str]
    metadatos: dict
    promocion_solicitada: bool | None
    datos_legales: dict  # vigencia y link de bases verificados (solo WhatsApp con promoción)
    # Annotated + operator.add: cada nodo SUMA sus pasos a la lista en vez de reemplazarla
    detalle: Annotated[list[dict], operator.add]


def invocar(agente, texto: str, intentos: int = 2):
    # Llama a un agente con un único mensaje y devuelve (respuesta, resultado completo).
    # gpt-oss-20b a veces falla de forma aleatoria: arma mal el nombre de una tool (Groq responde
    # 400 "tool_use_failed") o devuelve una respuesta vacía. Reintentar suele alcanzar.
    for intento in range(1, intentos + 1):
        try:
            nombre = {id(agente_estratega): "marketing.estratega", id(agente_redactor): "marketing.redactor",
                      id(agente_revisor): "marketing.revisor", id(agente_consultas): "marketing.consultas"}.get(id(agente), "marketing")
            resultado = invocar_observado(agente, {"messages": [{"role": "user", "content": texto}]}, nombre)
        except BadRequestError as error:
            if "tool_use_failed" not in str(error) or intento == intentos:
                raise
            registrar("reintento", agente="marketing", intento=intento, motivo="tool_use_failed")
            continue
        respuesta = resultado["messages"][-1].content
        if isinstance(respuesta, str) and respuesta.strip():
            return respuesta, resultado
        if intento < intentos:
            registrar("reintento", agente="marketing", intento=intento, motivo="respuesta_vacia")
    raise ValueError("El agente de Marketing no produjo una respuesta de texto")


# --------------------------------------------------------------------------
# 3. Los nodos: el código decide qué recibe cada agente
# --------------------------------------------------------------------------

def nodo_estratega(estado: EstadoMarketing) -> dict:
    # Recibe el pedido del usuario, tal cual.
    brief, resultado = invocar(agente_estratega, estado["pedido"])
    pasos = pasos_para_la_app(resultado) + [{"titulo": "Estratega: brief", "contenido": brief}]

    # Pedido fuera de alcance: se corta acá, sin llamar al redactor ni al revisor
    if FUERA_DE_ALCANCE in brief.upper():
        motivo = brief.split(":", 1)[-1].strip()
        respuesta = ("Solo puedo ayudarte con piezas de marketing de Hornero: posts de Instagram, "
                     "emails, mensajes de WhatsApp, push o LinkedIn. " + motivo[:1].upper() + motivo[1:])
        return {"brief": brief, "pieza_final": respuesta, "detalle": pasos,
                "estado": "rechazado"}

    # El código lee el canal del brief y agrega las reglas fijas de ese canal
    encontrado = re.search(r"CANAL:\s*\**\s*(\w+)", brief)
    canal = encontrado.group(1).capitalize() if encontrado else ""
    canal = {"Whatsapp": "WhatsApp", "Linkedin": "LinkedIn"}.get(canal, canal)
    segmento = re.search(r"SEGMENTO:\s*\**\s*(\w+)", brief, re.IGNORECASE)
    segmento = segmento.group(1).capitalize() if segmento else "Todos"
    if segmento not in SEGMENTOS:
        segmento = "Todos"
    avisos = control_del_brief(brief, estado["pedido"] + "\n" + (estado.get("datos_confirmados") or ""))
    if avisos:
        control = ("CONTROL DEL CÓDIGO SOBRE EL BRIEF: el pedido no confirma lo siguiente. "
                   "NO lo uses en la pieza; si hace falta, dejá un marcador entre corchetes.\n"
                   + "\n".join(f"- {a}" for a in avisos))
        brief = f"{brief}\n\n{control}"
        pasos.append({"titulo": "Control automático del brief", "contenido": control})
    respuestas_tools = resultados_de_tools(resultado)
    usadas = {nombre for nombre, _ in respuestas_tools}
    fuentes = [f"{nombre}: {contenido}" for nombre, contenido in respuestas_tools]
    if "leer_historial" not in usadas:
        contenido = leer_historial.invoke({"segmento": segmento})
        fuentes.append(f"leer_historial: {contenido}")
        pasos.append({"titulo": "Tool llamada por el código: leer_historial", "contenido": contenido})
    if "buscar_en_guia" not in usadas:
        contenido = buscar_en_guia.invoke({"consulta": f"{canal} {segmento} {estado['pedido']}"})
        fuentes.append(f"buscar_en_guia: {contenido}")
        pasos.append({"titulo": "Tool llamada por el código: buscar_en_guia", "contenido": contenido})
    # Legales de WhatsApp: el LLM lee la vigencia y el link de las bases, el código los verifica.
    datos_legales = {}
    confirmados = estado["pedido"] + "\n" + (estado.get("datos_confirmados") or "")
    promocion = estado.get("promocion_solicitada")
    if promocion is None:
        promocion = bool(re.search(TIPO_PROMO, confirmados, re.IGNORECASE))
    if canal == "WhatsApp" and promocion:
        datos_legales, texto_legales = extraer_datos_legales(confirmados)
        pasos.append({"titulo": "Legales: vigencia y link de bases (leídos por el LLM, "
                                "verificados por el código)", "contenido": texto_legales})
    return {"brief": brief, "canal": canal, "reglas": reglas_de_marca(canal),
            "fuentes": "\n\n".join(fuentes)[:7000], "datos_legales": datos_legales,
            "detalle": pasos}


def despues_del_estratega(estado: EstadoMarketing) -> str:
    # Decide el próximo paso: si el pedido quedó fuera de alcance, termina; si no, sigue al redactor
    return END if FUERA_DE_ALCANCE in estado["brief"].upper() else "redactor"


def nodo_redactor(estado: EstadoMarketing) -> dict:
    texto = (f"PEDIDO ORIGINAL:\n{estado['pedido']}\n\nBRIEF:\n{estado['brief']}\n\n"
             f"FUENTES RECUPERADAS (antecedentes, no ofertas vigentes):\n"
             f"{estado.get('fuentes', '')}\n\n{estado['reglas']}\n\n"
             "Escribí la pieza con un ángulo propio, distinto de antecedentes similares. "
             "Si el brief contradice el pedido, "
             "seguí el pedido y no inventes datos.")
    if estado.get("referencia_editorial"):
        texto += ("\n\nPIEZA ANTERIOR (solo referencia editorial; NO confirma ofertas, "
                  "vigencia, enlaces ni hechos):\n" + estado["referencia_editorial"])
        if estado.get("pedir_variante"):
            texto += ("\nEscribí una alternativa con otro enfoque o idea central, "
                      "manteniendo las condiciones confirmadas del pedido actual; "
                      "no parafrasees la pieza anterior.")
        else:
            texto += ("\nAdaptá la pieza al pedido actual conservando las condiciones "
                      "que el usuario no haya cambiado.")
    borrador, resultado = invocar(agente_redactor, texto)
    borrador = _legales_en_respuesta(borrador, estado)
    return {"borrador": borrador,
            "detalle": [{"titulo": "Redactor: borrador", "contenido": borrador}]}


def solo_la_pieza(respuesta_revisor: str) -> str:
    # El revisor responde VEREDICTO / CORRECCIONES / PIEZA FINAL: para medir, solo interesa la pieza.
    partes = re.split(r"PIEZA FINAL\W*:\**", respuesta_revisor, maxsplit=1, flags=re.IGNORECASE)
    return partes[-1].strip()


def normalizar_direcciones_confirmadas(pieza: str, pedido: str) -> str:
    """Quita corchetes editoriales de enlaces que el usuario ya proporcionó."""
    for direccion in DIRECCION.findall(pedido):
        pieza = pieza.replace(f"[{direccion}]", direccion)
    return pieza


def pendientes_publicacion(pieza: str, pedido: str, canal: str = "",
                           datos_confirmados: str | None = None,
                           promocion_solicitada: bool | None = None,
                           vigencia_confirmada: str = "") -> list[str]:
    """Condiciones comprobables que impiden guardar una pieza como aprobada.

    `vigencia_confirmada` es la vigencia que leyó el LLM (extraer_datos_legales), por ejemplo
    "del 1 al 31 de diciembre". Solo cuenta si está tal cual en los mensajes del usuario."""
    pieza = sin_imagen_sugerida(pieza)
    # El pedido consolidado puede ser redactado por un resolvedor. Una condición
    # comercial solo es autorizada si figura también en mensajes del usuario.
    confirmados = pedido if datos_confirmados is None else datos_confirmados
    vigencia_leida = dato_literal(vigencia_confirmada, confirmados)
    pendientes = []
    if re.search(r"\[[^\]\n]+\]|\bDD/MM\b|\$X\b", pieza, re.IGNORECASE):
        pendientes.append("contiene marcadores o fechas/importes sin completar")
    # PROMOCION y TIPO_PROMO (arriba) incluyen los sinónimos: "sin cargo", "gratis", "de regalo"...
    # promocion_solicitada viene del orquestador de la etapa 2 (Sofi): si el usuario retiró la
    # promoción en un turno posterior, manda False aunque la palabra siga en el pedido viejo.
    promocion_pieza = re.search(PROMOCION, pieza, re.IGNORECASE)
    promocion_pedida = re.search(TIPO_PROMO, pedido, re.IGNORECASE)
    if promocion_solicitada is not None:
        promocion_pedida = promocion_solicitada
    promocion = promocion_pieza or promocion_pedida
    if promocion_pedida and not promocion_pieza:
        pendientes.append("la pieza omite la promoción solicitada")
    if promocion_pieza and (not promocion_pedida or
                            not re.search(TIPO_PROMO, confirmados, re.IGNORECASE)):
        pendientes.append("incluye una promoción no solicitada")
    pieza_sin_legal_tasa = re.sub(r"CFTEA\s+0\s*%", "", pieza, flags=re.IGNORECASE)
    porcentajes_pieza = set(re.findall(r"\b\d+(?:[.,]\d+)?\s*%", pieza_sin_legal_tasa))
    porcentajes_pedido = set(re.findall(r"\b\d+(?:[.,]\d+)?\s*%", pedido))
    porcentajes_confirmados = set(re.findall(r"\b\d+(?:[.,]\d+)?\s*%", confirmados))
    normalizar = lambda valores: {re.sub(r"\s+", "", valor) for valor in valores}
    if (normalizar(porcentajes_pieza) - normalizar(porcentajes_pedido) or
            normalizar(porcentajes_pieza) - normalizar(porcentajes_confirmados)):
        pendientes.append("incluye un porcentaje no confirmado en el pedido")
    if promocion_pedida and normalizar(porcentajes_pedido) - normalizar(porcentajes_pieza):
        pendientes.append("la pieza omite el porcentaje vigente solicitado")
    fechas = r"\b(?:\d{1,2}/\d{1,2}(?:/\d{2,4})?|20\d{2}-\d{2}-\d{2})\b"
    if (set(re.findall(fechas, pieza)) - set(re.findall(fechas, pedido)) or
            set(re.findall(fechas, pieza)) - set(re.findall(fechas, confirmados))):
        pendientes.append("incluye fechas no confirmadas en el pedido")
    if any(direccion not in confirmados for direccion in DIRECCION.findall(pieza)):
        pendientes.append("incluye enlaces no confirmados por el usuario")
    if telefonos_no_confirmados(pieza, confirmados):
        pendientes.append("incluye teléfonos no confirmados por el usuario")
    # "Como cliente Premium, tenés la primicia" promete acceso anticipado: la guía lo sugiere para
    # Premium, pero solo vale si el pedido lo confirma (consulta 1 del 2026-12-08).
    exclusividad = (r"\b(?:exclusiv[oa]s?|solo para|únicamente para|primicia|"
                    r"acceso\s+anticipado|antes\s+que\s+nadie|preventa)\b")
    if re.search(exclusividad, pieza, re.IGNORECASE) and (
            not re.search(exclusividad, pedido, re.IGNORECASE) or
            not re.search(exclusividad, confirmados, re.IGNORECASE)):
        pendientes.append("afirma exclusividad no confirmada")
    for aviso, patron in AFIRMACIONES.items():
        if (afirmaciones_sin_confirmar(patron, pieza, pedido) or
                afirmaciones_sin_confirmar(patron, pieza, confirmados)):
            pendientes.append(aviso)
    if promocion and canal == "WhatsApp" and not re.search(
            r"bases\s+y\s+condiciones\s*:?\s*(?:https?://\S+|\b\w+\.\w{2,}(?:/\S*)?)",
            pieza, re.IGNORECASE):
        pendientes.append("faltan las bases y condiciones en un enlace confirmado")
    vigencia = (r"\b(?:\d{1,2}/\d{1,2}|20\d{2}-\d{2}-\d{2}|"
                r"vigencia\s+confirmada|hasta\s+agotar\s+stock)\b")
    if promocion and not vigencia_leida and (not re.search(vigencia, pedido, re.IGNORECASE) or
                                             not re.search(vigencia, confirmados, re.IGNORECASE)):
        pendientes.append("falta confirmar la vigencia de la promoción")
    if promocion and canal == "WhatsApp":
        vigencias = re.findall(r"\b(?:\d{1,2}/\d{1,2}(?:/\d{2,4})?|"
                               r"20\d{2}-\d{2}-\d{2})\b", pedido)
        if (any(fecha not in pieza for fecha in vigencias) or
                (vigencia_leida and
                 _comparable(_nucleo_vigencia(vigencia_leida)) not in _comparable(pieza))):
            pendientes.append("la pieza omite la vigencia confirmada")
        if (re.search(r"\bhasta\s+agotar\s+stock\b", confirmados, re.IGNORECASE) and
                not re.search(r"\bhasta\s+agotar\s+stock\b", pieza, re.IGNORECASE)):
            pendientes.append("la pieza omite la condición de vigencia confirmada")
        if re.search(r"\bdescuento\b", pieza, re.IGNORECASE) and not re.search(
                r"\bno\s+acumulable\b", pieza, re.IGNORECASE):
            pendientes.append("la pieza omite la condición legal de no acumulabilidad")
    if promocion and canal in {"Email", "Instagram", "LinkedIn"} and not re.search(
            r"v[aá]lido\s+del\s+\d{1,2}/\d{1,2}\s+al\s+\d{1,2}/\d{1,2}",
            pieza, re.IGNORECASE):
        pendientes.append("falta la vigencia confirmada de la promoción")
    if canal == "WhatsApp" and "{nombre}" in pieza and len(
            pieza.replace("{nombre}", "NombreDeClienteDeTreintaCaracteres")) > 300:
        pendientes.append("el texto puede superar 300 caracteres al personalizar el nombre")
    return pendientes


def control_automatico(pieza: str, canal: str, pedido: str = "") -> tuple[str, list[str]]:
    # Mide la pieza en código (largos, emojis, hashtags) y arma el texto que se le pasa al revisor.
    medidas, problemas = controlar_pieza(pieza, canal, pedido)
    if not medidas:
        return "Canal no soportado: no se puede aprobar la pieza.", [
            "El canal no es Instagram, Email, WhatsApp, Push ni LinkedIn."]
    texto = ("CONTROL AUTOMÁTICO (lo midió el código y es exacto: no lo vuelvas a contar vos):\n"
             + "\n".join(f"- {medida}" for medida in medidas) + "\n"
             + ("PROBLEMAS QUE TENÉS QUE CORREGIR:\n" + "\n".join(f"- {p}" for p in problemas)
                if problemas else "Largos, emojis y hashtags: cumplen."))
    return texto, problemas


def nodo_revisor(estado: EstadoMarketing) -> dict:
    # Recibe el brief, las reglas, el borrador y las medidas que tomó el código; no ve el historial.
    pedido_validacion = estado.get("pedido_validacion", estado["pedido"])
    control, _ = control_automatico(estado["borrador"], estado["canal"], pedido_validacion)
    texto = (f"PEDIDO ORIGINAL (fuente de hechos vigentes):\n{estado['pedido']}\n\n"
             f"BRIEF:\n{estado['brief']}\n\nFUENTES RECUPERADAS (el historial NO "
             f"autoriza ofertas actuales):\n{estado.get('fuentes', '')}\n\n"
             f"{estado['reglas']}\n\n{control}\n\n"
             f"PIEZA A REVISAR:\n{estado['borrador']}")
    if estado.get("pedir_variante") and estado.get("referencia_editorial"):
        texto += ("\n\nPIEZA ANTERIOR (referencia editorial, NO fuente de hechos):\n" +
                  estado["referencia_editorial"] +
                  "\nLa nueva versión debe tener una idea central diferente, "
                  "sin cambiar las condiciones confirmadas.")
    pieza_final, _ = invocar(agente_revisor, texto)
    pieza_final = _legales_en_respuesta(pieza_final, estado)
    detalle = [{"titulo": "Control automático del borrador", "contenido": control},
               {"titulo": "Revisor: pieza final", "contenido": pieza_final}]
    confirmados = estado["pedido"] + "\n" + (estado.get("datos_confirmados") or "")
    nombre = re.search(r"NOMBRE INTERNO\W*:\**\s*(.+)", pieza_final, re.IGNORECASE)

    # El código vuelve a medir la pieza corregida. Si todavía no cumple, el revisor tiene UNA
    # oportunidad más (sin la tool de guardar: es solo para corregir). No se repite más para
    # cuidar el cupo de Groq.
    control, problemas = control_automatico(solo_la_pieza(pieza_final), estado["canal"],
                                           pedido_validacion)
    detalle.append({"titulo": "Control automático de la pieza final", "contenido": control})
    vigencia_leida = (estado.get("datos_legales") or {}).get("vigencia", "")
    alertas = [a for a in pendientes_publicacion(solo_la_pieza(pieza_final), pedido_validacion,
                                                 estado["canal"], estado.get("datos_confirmados"),
                                                 estado.get("promocion_solicitada"), vigencia_leida)
               if a != "contiene marcadores o fechas/importes sin completar"]
    # Verificador (LLM): encuentra afirmaciones sin confirmar que el código no ve por palabras
    # exactas (sinónimos de "sin cargo", medidas de la empresa dichas de otra forma). Es un
    # consejero: lo que marca va al revisor para que lo corrija, pero NO bloquea el guardado.
    # En la prueba del 2026-12-07 marcó cosas confirmadas (el 15% del pedido, "No acumulable"):
    # como bloqueo, ninguna pieza se habría guardado. El guardado lo deciden los controles por código.
    dudas, texto_dudas = verificar_afirmaciones(solo_la_pieza(pieza_final), confirmados,
                                               estado.get("canal", ""))
    detalle.append({"titulo": "Verificador de datos (LLM)", "contenido": texto_dudas})
    alertas += [f"afirmación no confirmada: {d}" for d in dudas]
    # Pedido de "otra versión" (orquestador de la etapa 2): la alternativa no puede ser una copia.
    anterior = estado.get("referencia_editorial", "") if estado.get("pedir_variante") else ""
    def es_copia(texto: str) -> bool:
        return bool(anterior and " ".join(sin_imagen_sugerida(texto).casefold().split()) ==
                    " ".join(sin_imagen_sugerida(anterior).casefold().split()))

    if es_copia(solo_la_pieza(pieza_final)):
        alertas.append("la pieza repite exactamente la anterior")
    if problemas or alertas:
        texto = (f"PEDIDO ORIGINAL:\n{estado['pedido']}\n\nBRIEF:\n{estado['brief']}\n\n"
                 f"FUENTES:\n{estado.get('fuentes', '')}\n\n{estado['reglas']}\n\n"
                 f"{control}\n\nAFIRMACIONES A QUITAR O CORREGIR:\n" +
                 "\n".join(f"- {a}" for a in alertas) +
                 f"\n\nPIEZA A REVISAR:\n{solo_la_pieza(pieza_final)}")
        if anterior:
            texto += ("\n\nPIEZA ANTERIOR (solo referencia editorial, no fuente de hechos):\n" +
                      anterior + "\nLa alternativa no debe repetir esta pieza.")
        pieza_final, _ = invocar(agente_revisor, texto)
        pieza_final = _legales_en_respuesta(pieza_final, estado)
        control, problemas = control_automatico(solo_la_pieza(pieza_final), estado["canal"],
                                               pedido_validacion)
        detalle += [{"titulo": "Revisor: segunda corrección", "contenido": pieza_final},
                    {"titulo": "Control automático después de la segunda corrección", "contenido": control}]

    # La sugerencia visual no es parte del texto publicable: no se mide, no se guarda en el CSV y no
    # entra en "pieza". Sí se muestra en el chat, debajo de la pieza: la consigna pide que el sistema
    # sugiera en una línea qué imagen podría acompañarla (antes solo se veía en el detalle).
    imagen = linea_de_imagen(solo_la_pieza(pieza_final))
    pieza_visible = sin_imagen_sugerida(solo_la_pieza(pieza_final))
    pieza_visible = normalizar_direcciones_confirmadas(
        pieza_visible, estado.get("datos_confirmados", estado["pedido"]))
    control_final, problemas = control_automatico(pieza_visible, estado["canal"], pedido_validacion)
    if es_copia(pieza_visible):
        problemas.append("La alternativa repite exactamente la pieza anterior.")
        detalle.append({"titulo": "Control de variante", "contenido": problemas[-1]})
    detalle.append({"titulo": "Control automático del texto publicable", "contenido": control_final})
    if not re.search(r"PIEZA FINAL\W*:", pieza_final, re.IGNORECASE):
        problemas.append("El revisor no devolvió una PIEZA FINAL identificable.")
        pieza_visible = "No pude obtener una pieza final confiable. Revisá el detalle e intentá de nuevo."
        imagen = ""
    pieza_publicable = pieza_visible
    if imagen:
        pieza_visible += "\n\n" + imagen
    pendientes = pendientes_publicacion(pieza_publicable, pedido_validacion, estado["canal"],
                                       estado.get("datos_confirmados"), estado.get("promocion_solicitada"),
                                       vigencia_leida)
    nombre = re.search(r"NOMBRE INTERNO\W*:\**\s*(.+)", pieza_final, re.IGNORECASE)
    titulo = nombre.group(1).strip(" *") if nombre else estado["canal"]
    segmento = re.search(r"SEGMENTO:\s*\**\s*(\w+)", estado["brief"])
    segmento = segmento.group(1).capitalize() if segmento else "Todos"
    estado_resultado = "pendiente" if problemas or pendientes else "ok"
    if estado["quiere_guardar"]:
        aviso, pasos = guardar_si_corresponde(estado, pieza_publicable, titulo, problemas)
        pieza_visible += "\n\n" + aviso
        detalle += pasos
        if pasos:
            estado_resultado = "guardado"
    elif problemas or pendientes:
        avisos = pendientes + (["todavía incumple las reglas del canal"] if problemas else [])
        pieza_visible += ("\n\n⚠️ Borrador pendiente: " +
                          "; ".join(avisos) + ". No está listo para publicar.")
    return {"pieza_final": pieza_visible, "pieza_publicable": pieza_publicable,
            "detalle": detalle, "estado": estado_resultado, "pendientes": pendientes + problemas,
            "metadatos": {"canal": estado["canal"], "segmento": segmento, "titulo": titulo}}


SEGMENTOS = ["Nuevos", "Recurrentes", "Premium", "Todos"]


def guardar_si_corresponde(estado: EstadoMarketing, pieza: str, titulo: str,
                           problemas: list[str]) -> tuple[str, list[dict]]:
    # Guarda la pieza con la tool guardar_pieza, pero la llama el CÓDIGO, no un agente: así se guarda
    # exactamente una vez y exactamente la pieza aprobada. Cuando la llamaba el revisor, a veces
    # guardaba dos veces, guardaba una versión distinta de la que mostraba, o escribía la llamada
    # como texto y no guardaba nada.
    # Devuelve (aviso para el chat, pasos para el detalle).
    if problemas:
        return ("⚠️ No la guardé en el historial porque todavía no cumple las reglas del canal "
                "(ver el control automático en el detalle). Corregila y pedime que la guarde."), []
    pendientes = pendientes_publicacion(pieza, estado.get("pedido_validacion", estado["pedido"]), estado["canal"],
                                       estado.get("datos_confirmados"), estado.get("promocion_solicitada"),
                                       (estado.get("datos_legales") or {}).get("vigencia", ""))
    if pendientes:
        return ("⚠️ No la guardé como aprobada: " + "; ".join(pendientes) +
                ". Completá o confirmá esos datos y volvé a pedir el guardado."), []
    segmento = re.search(r"SEGMENTO:\s*\**\s*(\w+)", estado["brief"])
    segmento = segmento.group(1).capitalize() if segmento else "Todos"
    datos = {"canal": estado["canal"], "segmento": segmento if segmento in SEGMENTOS else "Todos",
             "titulo": titulo, "texto": sin_imagen_sugerida(pieza)}
    registrar("escritura_entrada", herramienta="guardar_pieza", datos=datos)
    resultado = guardar_pieza.invoke(datos)
    registrar("escritura_salida", herramienta="guardar_pieza", resultado=resultado)
    return f"✅ {resultado}", [{"titulo": "Tool llamada por el código: guardar_pieza",
                               "contenido": f"{datos}\n→ {resultado}"}]


# --------------------------------------------------------------------------
# 4. El grafo: estratega -> redactor -> revisor (o fin, si el pedido está fuera de alcance)
# --------------------------------------------------------------------------

grafo = StateGraph(EstadoMarketing)
grafo.add_node("estratega", nodo_estratega)
grafo.add_node("redactor", nodo_redactor)
grafo.add_node("revisor", nodo_revisor)
grafo.add_edge(START, "estratega")
grafo.add_conditional_edges("estratega", despues_del_estratega, ["redactor", END])
grafo.add_edge("redactor", "revisor")
grafo.add_edge("revisor", END)
flujo_marketing = grafo.compile()


def responder(pregunta: str, *, modo: str | None = None,
              quiere_guardar: bool | None = None,
              datos_confirmados: str | None = None,
              referencia_editorial: str | None = None,
              pedir_variante: bool = False, pieza_existente: str | None = None,
              metadatos_pieza: dict | None = None,
              condiciones_vigentes: dict | None = None,
              requisitos_vigentes: str | None = None,
              promocion_solicitada: bool | None = None) -> dict:
    """Punto de entrada que usa main.py.

    Devuelve un diccionario con:
      - "respuesta": el texto final que se muestra en el chat.
      - "detalle": lista de pasos intermedios para mostrar en la app, cada uno como
        {"titulo": str, "contenido": str}. Sirve para ver qué agente o tool actuó.
    """
    inicio = time.perf_counter()
    pedido_validacion = ("\n".join(f"{campo}: {valor}" for campo, valor in condiciones_vigentes.items())
                         if condiciones_vigentes is not None else pregunta)
    if requisitos_vigentes is not None:
        pedido_validacion = requisitos_vigentes
    try:
        if pieza_existente is not None:
            if not quiere_guardar:
                raise ValueError("Falta autorización para guardar la pieza existente")
            meta = metadatos_pieza or {}
            canal = meta.get("canal", "")
            _, problemas = control_automatico(pieza_existente, canal, pedido_validacion)
            # Guardar sin regenerar no llama al LLM: la vigencia es la que registró el
            # orquestador, y pendientes_publicacion solo la acepta si está literal en los mensajes.
            vigencia_registrada = str((condiciones_vigentes or {}).get("vigencia") or "")
            estado_guardado = {"pedido": pregunta, "pedido_validacion": pedido_validacion,
                               "promocion_solicitada": promocion_solicitada,
                               "datos_confirmados": datos_confirmados if datos_confirmados is not None else pregunta,
                               "datos_legales": {"vigencia": vigencia_registrada},
                               "canal": canal, "brief": f"SEGMENTO: {meta.get('segmento', 'Todos')}"}
            aviso, pasos = guardar_si_corresponde(estado_guardado, pieza_existente,
                                                 meta.get("titulo", canal), problemas)
            pendientes = pendientes_publicacion(pieza_existente, pedido_validacion, canal,
                                                datos_confirmados, promocion_solicitada,
                                                vigencia_registrada) + problemas
            return {"respuesta": pieza_existente + "\n\n" + aviso, "pieza": pieza_existente,
                    "detalle": pasos + [{"titulo": "Tiempo de respuesta", "contenido":
                                         f"{time.perf_counter() - inicio:.1f} s"}],
                    "modo": "pieza", "estado": "guardado" if pasos else "pendiente",
                    "pendientes": pendientes, "metadatos": meta}
        if modo == "consulta" or (modo is None and es_consulta_de_marketing(pregunta)):
            guia = buscar_en_guia.invoke({"consulta": pregunta})
            historial = buscar_en_historial.invoke({"consulta": pregunta})
            consulta = (f"PREGUNTA:\n{pregunta}\n\nGUÍA DE MARCA:\n{guia}\n\n"
                        f"HISTORIAL (no confirma vigencia):\n{historial}\n\n"
                        "Respondé solo con datos respaldados. Si falta un correo o contacto "
                        "vigente, decilo y pedí confirmar ese dato.")
            respuesta, resultado = invocar(agente_consultas, consulta)
            correos = re.findall(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", respuesta)
            if any(correo not in pregunta and correo not in guia for correo in correos):
                respuesta = ("No encontré un correo de contacto vigente confirmado en la "
                             "guía para esa consulta. Un antecedente del historial no "
                             "alcanza para afirmar una dirección actual; hace falta "
                             "confirmar el canal con Marketing.")
            detalle = [{"titulo": "Tool llamada por el código: buscar_en_guia",
                        "contenido": guia},
                       {"titulo": "Tool llamada por el código: buscar_en_historial",
                        "contenido": historial}]
            return {"respuesta": respuesta.strip(), "detalle": detalle + pasos_para_la_app(resultado) + [
                {"titulo": "Tiempo de respuesta", "contenido":
                 f"{time.perf_counter() - inicio:.1f} s"}], "modo": "consulta", "estado": "ok",
                    "evidencias": [{"herramienta": "buscar_en_guia", "contenido": guia},
                                    {"herramienta": "buscar_en_historial", "contenido": historial}]}
        estado = flujo_marketing.invoke({
            "pedido": pregunta,
            "quiere_guardar": quiere_guardar if quiere_guardar is not None else
                            pide_guardado(pregunta),
            "datos_confirmados": datos_confirmados if datos_confirmados is not None else pregunta,
            "pedido_validacion": pedido_validacion,
            "promocion_solicitada": promocion_solicitada,
            "referencia_editorial": referencia_editorial or "",
            "pedir_variante": pedir_variante,
            "detalle": [],
        })
    except (RateLimitError, APIStatusError) as error:
        registrar("especialista_error", agente="marketing", **error_publico(error))
        # Límite de Groq (429 por minuto o por día, 413 pedido muy grande): mensaje claro en vez del error
        return {"respuesta": "Se agotó el cupo de tokens de Groq. Probá de nuevo en unos minutos o "
                             "cambiá el modelo con GROQ_MODELO en el .env (ver CLAUDE.md).",
                "detalle": [{"titulo": "Error de Groq", "contenido": str(error)[:500]}], "estado": "error"}
    except Exception as error:
        registrar("especialista_error", agente="marketing", **error_publico(error))
        return {"respuesta": "No pude completar la pieza con la información disponible. "
                            "No voy a presentarla como aprobada ni guardarla.",
                "detalle": [{"titulo": "Error de Marketing", "contenido": str(error)[:500]}], "estado": "error"}
    segundos = time.perf_counter() - inicio
    detalle = estado["detalle"] + [{"titulo": "Tiempo de respuesta", "contenido": f"{segundos:.1f} s"}]
    return {"respuesta": estado["pieza_final"], "detalle": detalle, "modo": "pieza",
            "pieza": estado.get("pieza_publicable"), "estado": estado.get("estado", "pendiente"),
            "pendientes": estado.get("pendientes", []), "metadatos": estado.get("metadatos", {})}


def es_consulta_de_marketing(pregunta: str) -> bool:
    """Distingue una duda de apoyo de un pedido de producir una pieza."""
    if "?" not in pregunta:
        return False
    accion = r"\b(?:arm|hac|escrib|redact|propon|crea|gener|prepar|elabor|guard)\w*\b"
    pieza = r"\b(?:post|email|e-mail|whatsapp|push|linkedin|pieza|mensaje|campaña|copy)\b"
    return not (re.search(accion + r".{0,100}" + pieza, pregunta, re.IGNORECASE | re.DOTALL)
                or re.search(pieza + r".{0,100}" + accion, pregunta,
                             re.IGNORECASE | re.DOTALL))


if __name__ == "__main__":
    salida = responder("Armá un post de Instagram para clientes Premium anunciando la nueva "
                       "colección de muebles de exterior.")
    for paso in salida["detalle"]:
        print(f"--- {paso['titulo']}\n{paso['contenido']}\n")
    print("=== RESPUESTA ===\n" + salida["respuesta"])
