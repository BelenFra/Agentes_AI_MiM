"""
agentes.py (etapa 1): pipeline de Marketing con tres agentes en secuencia, armado con un StateGraph.

    pedido ──> ESTRATEGA ──> brief ──> REDACTOR ──> borrador ──> REVISOR ──> pieza final

- Estratega: lee el historial del segmento y la guía (RAG), y decide QUÉ comunicar (el brief).
- Redactor: recibe SOLO el brief y las reglas fijas del canal, y escribe la pieza.
- Revisor: recibe SOLO el brief, las reglas, el borrador y las medidas que tomó el código; corrige.
- Si el pedido dice "guardá", el código guarda la pieza aprobada con la tool guardar_pieza.

Para cuidar el límite de Groq (8000 tokens por minuto), solo el estratega busca información.
Las reglas fijas del canal las agrega el código (reglas_de_marca), así el redactor y el revisor
hacen una sola llamada al LLM cada uno.

main.py solo usa la función responder(): mientras respete lo que devuelve, se puede
cambiar todo lo que hay detrás sin tocar la app de Streamlit.
"""

import operator
import re
import time
from typing import Annotated, TypedDict

from groq import APIStatusError, BadRequestError, RateLimitError
from langchain.agents import create_agent
from langgraph.graph import END, START, StateGraph

from common.agent_utils import pasos_para_la_app
from common.config import crear_llm
from etapa1.reglas_marca import controlar_pieza, reglas_de_marca, sin_imagen_sugerida
from etapa1.tools import buscar_en_guia, guardar_pieza, leer_historial

# "medium" para los agentes con tools: con "low", gpt-oss-20b a veces arma mal el nombre de la tool.
# "low" para los que no usan tools: gasta menos tokens y responde más rápido.
llm_con_tools = crear_llm(esfuerzo="medium")
llm_sin_tools = crear_llm(esfuerzo="low")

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
    model=llm_con_tools,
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
3. Usá buscar_en_guia UNA vez, para saber cómo hablarle a ese segmento en esa situación
   (por ejemplo, "cómo hablarle a clientes Premium" o "recuperación de clientes con problemas").
Respondé SOLO con un brief con este formato:
CANAL: (uno solo, escrito tal cual: Instagram, Email, WhatsApp, Push o LinkedIn)
SEGMENTO: ...
SITUACIÓN: (promoción, lanzamiento, recuperación de clientes o contenido)
OBJETIVO: ...
MENSAJE CLAVE: ...
DATOS DEL PEDIDO: (solo los que dio el usuario, como un descuento; si no hay, "ninguno")
QUÉ NO REPETIR: (ángulos o frases que ya se usaron con este segmento)
CÓMO HABLARLE: (lo que dice la guía para este segmento y esta situación)
{NO_INVENTAR}""",
)

agente_redactor = create_agent(
    model=llm_sin_tools,
    tools=[],
    system_prompt=f"""Sos el redactor del equipo de Marketing de Hornero.
Tu tarea: escribir UNA pieza a partir del brief y las reglas que te pasan. No cambiás la estrategia.
Cumplí todas las reglas del canal y las reglas generales al pie de la letra.
Tono de Hornero: cercano, cálido, claro y práctico, sin exageraciones.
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
{FORMATO_POR_CANAL}
Respondé con este formato:
VEREDICTO: Aprobada / Aprobada con cambios
CORRECCIONES: (qué cambiaste y por qué; "ninguna" si no hubo)
NOMBRE INTERNO: (un título corto, de 3 a 6 palabras, que resuma la pieza para el historial)
PIEZA FINAL:
(la pieza completa, ya corregida, con su línea "Imagen sugerida: ...")
{NO_INVENTAR}""",
)


# --------------------------------------------------------------------------
# 2. El estado: lo que viaja de un agente al siguiente
# --------------------------------------------------------------------------

class EstadoMarketing(TypedDict):
    pedido: str
    quiere_guardar: bool
    canal: str
    brief: str
    reglas: str
    borrador: str
    pieza_final: str
    # Annotated + operator.add: cada nodo SUMA sus pasos a la lista en vez de reemplazarla
    detalle: Annotated[list[dict], operator.add]


def invocar(agente, texto: str, intentos: int = 3):
    # Llama a un agente con un único mensaje y devuelve (respuesta, resultado completo).
    # gpt-oss-20b a veces falla de forma aleatoria: arma mal el nombre de una tool (Groq responde
    # 400 "tool_use_failed") o devuelve una respuesta vacía. Reintentar suele alcanzar.
    for intento in range(1, intentos + 1):
        try:
            resultado = agente.invoke({"messages": [{"role": "user", "content": texto}]})
        except BadRequestError as error:
            if "tool_use_failed" not in str(error) or intento == intentos:
                raise
            continue
        respuesta = resultado["messages"][-1].content
        if respuesta.strip() or intento == intentos:
            return respuesta, resultado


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
        return {"brief": brief, "pieza_final": respuesta, "detalle": pasos}

    # El código lee el canal del brief y agrega las reglas fijas de ese canal
    encontrado = re.search(r"CANAL:\s*\**\s*(\w+)", brief)
    canal = encontrado.group(1).capitalize() if encontrado else ""
    canal = {"Whatsapp": "WhatsApp", "Linkedin": "LinkedIn"}.get(canal, canal)
    return {"brief": brief, "canal": canal, "reglas": reglas_de_marca(canal), "detalle": pasos}


def despues_del_estratega(estado: EstadoMarketing) -> str:
    # Decide el próximo paso: si el pedido quedó fuera de alcance, termina; si no, sigue al redactor
    return END if FUERA_DE_ALCANCE in estado["brief"].upper() else "redactor"


def nodo_redactor(estado: EstadoMarketing) -> dict:
    # Recibe SOLO el brief y las reglas: ni el historial ni el pedido original.
    texto = f"BRIEF:\n{estado['brief']}\n\n{estado['reglas']}\n\nEscribí la pieza."
    borrador, resultado = invocar(agente_redactor, texto)
    return {"borrador": borrador,
            "detalle": [{"titulo": "Redactor: borrador", "contenido": borrador}]}


def solo_la_pieza(respuesta_revisor: str) -> str:
    # El revisor responde VEREDICTO / CORRECCIONES / PIEZA FINAL: para medir, solo interesa la pieza.
    partes = re.split(r"PIEZA FINAL\W*:\**", respuesta_revisor, maxsplit=1, flags=re.IGNORECASE)
    return partes[-1].strip()


def control_automatico(pieza: str, canal: str) -> tuple[str, list[str]]:
    # Mide la pieza en código (largos, emojis, hashtags) y arma el texto que se le pasa al revisor.
    medidas, problemas = controlar_pieza(pieza, canal)
    if not medidas:   # canal desconocido: no hay nada que medir
        return "", []
    texto = ("CONTROL AUTOMÁTICO (lo midió el código y es exacto: no lo vuelvas a contar vos):\n"
             + "\n".join(f"- {medida}" for medida in medidas) + "\n"
             + ("PROBLEMAS QUE TENÉS QUE CORREGIR:\n" + "\n".join(f"- {p}" for p in problemas)
                if problemas else "Largos, emojis y hashtags: cumplen."))
    return texto, problemas


def nodo_revisor(estado: EstadoMarketing) -> dict:
    # Recibe el brief, las reglas, el borrador y las medidas que tomó el código; no ve el historial.
    control, _ = control_automatico(estado["borrador"], estado["canal"])
    texto = (f"BRIEF:\n{estado['brief']}\n\n{estado['reglas']}\n\n{control}\n\n"
             f"PIEZA A REVISAR:\n{estado['borrador']}")
    pieza_final, _ = invocar(agente_revisor, texto)
    detalle = [{"titulo": "Control automático del borrador", "contenido": control},
               {"titulo": "Revisor: pieza final", "contenido": pieza_final}]
    nombre = re.search(r"NOMBRE INTERNO\W*:\**\s*(.+)", pieza_final, re.IGNORECASE)

    # El código vuelve a medir la pieza corregida. Si todavía no cumple, el revisor tiene UNA
    # oportunidad más (sin la tool de guardar: es solo para corregir). No se repite más para
    # cuidar el cupo de Groq.
    control, problemas = control_automatico(solo_la_pieza(pieza_final), estado["canal"])
    detalle.append({"titulo": "Control automático de la pieza final", "contenido": control})
    if problemas:
        texto = (f"{estado['reglas']}\n\n{control}\n\nPIEZA A REVISAR:\n{solo_la_pieza(pieza_final)}")
        pieza_final, _ = invocar(agente_revisor, texto)
        control, problemas = control_automatico(solo_la_pieza(pieza_final), estado["canal"])
        detalle += [{"titulo": "Revisor: segunda corrección", "contenido": pieza_final},
                    {"titulo": "Control automático después de la segunda corrección", "contenido": control}]

    if estado["quiere_guardar"]:
        titulo = nombre.group(1).strip(" *") if nombre else estado["canal"]
        aviso, pasos = guardar_si_corresponde(estado, solo_la_pieza(pieza_final), titulo, problemas)
        pieza_final += "\n\n" + aviso
        detalle += pasos
    return {"pieza_final": pieza_final, "detalle": detalle}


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
    segmento = re.search(r"SEGMENTO:\s*\**\s*(\w+)", estado["brief"])
    segmento = segmento.group(1).capitalize() if segmento else "Todos"
    datos = {"canal": estado["canal"], "segmento": segmento if segmento in SEGMENTOS else "Todos",
             "titulo": titulo, "texto": sin_imagen_sugerida(pieza)}
    resultado = guardar_pieza.invoke(datos)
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


def responder(pregunta: str) -> dict:
    """Punto de entrada que usa main.py.

    Devuelve un diccionario con:
      - "respuesta": el texto final que se muestra en el chat.
      - "detalle": lista de pasos intermedios para mostrar en la app, cada uno como
        {"titulo": str, "contenido": str}. Sirve para ver qué agente o tool actuó.
    """
    inicio = time.perf_counter()
    try:
        estado = flujo_marketing.invoke({
            "pedido": pregunta,
            "quiere_guardar": "guard" in pregunta.lower(),   # "guardalo", "guardala", "guardar"...
            "detalle": [],
        })
    except (RateLimitError, APIStatusError) as error:
        # Límite de Groq (429 por minuto o por día, 413 pedido muy grande): mensaje claro en vez del error
        return {"respuesta": "Se agotó el cupo de tokens de Groq. Probá de nuevo en unos minutos o "
                             "cambiá el modelo con GROQ_MODELO en el .env (ver CLAUDE.md).",
                "detalle": [{"titulo": "Error de Groq", "contenido": str(error)[:500]}]}
    segundos = time.perf_counter() - inicio
    detalle = estado["detalle"] + [{"titulo": "Tiempo de respuesta", "contenido": f"{segundos:.1f} s"}]
    return {"respuesta": estado["pieza_final"], "detalle": detalle}


if __name__ == "__main__":
    salida = responder("Armá un post de Instagram para clientes Premium anunciando la nueva "
                       "colección de muebles de exterior.")
    for paso in salida["detalle"]:
        print(f"--- {paso['titulo']}\n{paso['contenido']}\n")
    print("=== RESPUESTA ===\n" + salida["respuesta"])