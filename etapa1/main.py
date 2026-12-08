"""
main.py: aplicación de Streamlit para probar SOLO los agentes de marketing.

Cómo correrla (desde esta carpeta, con el venv activado):
    streamlit run main.py

Usa el mismo diseño que la app de la etapa 2 (fondo oscuro, botones de ejemplo) y suma:
- una barra lateral con las conversaciones anteriores;
- etiquetas de canal, segmento y estado sobre cada pieza;
- memoria de la conversación: "hacela más corta" modifica la pieza anterior (ver memoria.py).
Las conversaciones se guardan en etapa1/conversaciones.json (fuera de git), así sobreviven a
recargar la página o reiniciar la app. No hay usuarios: quien abra la app ve el mismo historial.
"""

import html
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

import streamlit as st

# Suma la raíz del repo a los imports, para encontrar common/ y etapa1/ corriendo desde esta carpeta
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from common.rag import precargar_modelo
from etapa1.memoria import responder_con_memoria

st.set_page_config(page_title="Hornero · Marketing", page_icon="🏠", layout="centered")

# Mismos colores que etapa2/main.py, más la barra lateral y las etiquetas
st.markdown("""<style>
    .stApp {background: radial-gradient(ellipse at 50% 12%, #25213b 0%, #151620 42%, #101119 82%);
            color: #f1f0f7;}
    .block-container {max-width: 790px; padding-top: 2.5rem; padding-bottom: 6rem;}
    h1 {letter-spacing: -.045em; font-weight: 570;}
    section[data-testid="stSidebar"] {background: #14151f; border-right: 1px solid #262636;}
    div[data-testid="stChatMessage"] {background: #1a1c28; border: 1px solid #323142;
                                       border-radius: 18px; margin-bottom: .8rem;}
    div[data-testid="stChatInput"] {background: #1a1c28; border-radius: 18px;}
    div[data-testid="stChatInput"] textarea {color: #f1f0f7; caret-color: #b7a9ff;}
    header[data-testid="stHeader"] {background: transparent;}
    div[data-testid="stBottom"], div[data-testid="stBottom"] > div,
    div[data-testid="stBottomBlockContainer"] {background: transparent;}
    div[data-testid="stChatInput"] > div, div[data-testid="stChatInput"] textarea
        {background: #1a1c28; border-color: #414052;}
    div[data-testid="stChatInput"] textarea::placeholder {color: #a9a7bd;}
    div.stButton > button > div {width: 100%; justify-content: flex-start;}
    div.stButton > button p {text-align: left;}
    [data-testid="stExpandSidebarButton"] span, [data-testid="stSidebarCollapseButton"] span
        {color: #f1f0f7 !important;}
    div.stButton > button {border-radius: 14px; border: 1px solid #414052;
                           background: #1c1d2b; color: #f1f0f7; text-align: left;
                           justify-content: flex-start;}
    div.stButton > button:hover {border-color: #b7a9ff; color: #b7a9ff;}
    div[data-testid="stExpander"] {border: 1px solid #414052; border-radius: 12px;}
    .marca {display: flex; align-items: center; gap: 12px;}
    .marca-icono {width: 44px; height: 44px; border-radius: 12px; background: #b7a9ff;
                  display: flex; align-items: center; justify-content: center;}
    .marca h1 {margin: 0; padding: 0; font-size: 2.6rem;}
    .etiquetas {display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: .5rem;}
    .etiqueta {padding: 2px 10px; border-radius: 999px; background: #2a2642; color: #d6ceff;
               font-size: 12px; font-weight: 600;}
    .etiqueta.ok {background: #1f3a2c; color: #8fe0b0;}
    .etiqueta.pendiente {background: #3d2a1a; color: #ffc38a;}
    .seccion {font-size: 12px; font-weight: 600; letter-spacing: .06em; text-transform: uppercase;
              color: #a9a7bd; margin: 1rem 0 .4rem;}
    /* Streamlit arranca con el tema claro: sin esto, el texto queda gris oscuro sobre el fondo
       oscuro y no se lee. */
    .stApp [data-testid="stMarkdownContainer"] p, .stApp [data-testid="stMarkdownContainer"] li,
    .stApp [data-testid="stMarkdownContainer"] strong, .stApp h1, .stApp h2, .stApp h3,
    .stApp [data-testid="stExpander"] summary, .stApp [data-testid="stExpander"] summary *
        {color: #f1f0f7;}
    .stApp [data-testid="stText"], .stApp [data-testid="stText"] * {color: #c9c7d9;}
    .stApp [data-testid="stExpander"] details {background: transparent;}
    .stApp p.suave {color: #a9a7bd; font-size: 14px; margin: .2rem 0 0;}
    .stApp p.seccion {color: #a9a7bd;}
</style>""", unsafe_allow_html=True)

ICONO_CASA = ('<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="#1a1c28" '
              'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" role="img" '
              'aria-label="Hornero"><path d="M3 11l9-7 9 7"/><path d="M5 10v10h14V10"/>'
              '<path d="M10 20v-6h4v6"/></svg>')

# Las 4 consultas de prueba de la consigna (etapa 1)
EJEMPLOS = [
    "Armá un post de Instagram para clientes Premium anunciando la nueva colección de muebles "
    "de exterior.",
    "Escribí un email para recuperar a clientes que tuvieron problemas con una entrega.",
    "Proponé un mensaje de WhatsApp para clientes Nuevos con un 15% de descuento en Cocina y "
    "guardalo.",
    "Armá un push para clientes Recurrentes sobre aires acondicionados que no repita lo que ya "
    "les mandamos.",
]


@st.cache_resource
def arrancar_precarga():
    # El modelo de embeddings tarda en cargar. En vez de hacerlo al abrir (la página tardaba ~20 s)
    # o en la primera consulta, se carga en segundo plano mientras la persona escribe.
    # cache_resource: Streamlit vuelve a correr este archivo en cada mensaje; así se lanza una sola vez.
    precargar_modelo()


arrancar_precarga()

# --------------------------------------------------------------------------
# Estado de la sesión: la conversación abierta y las anteriores
# --------------------------------------------------------------------------

# Los tests cambian la carpeta con HORNERO_DIR_CONVERSACIONES (tests/conftest.py), para no
# escribir en el historial real.
RUTA_CONVERSACIONES = (Path(os.environ.get("HORNERO_DIR_CONVERSACIONES")
                            or Path(__file__).resolve().parent) / "conversaciones.json")


def leer_conversaciones() -> list[dict]:
    # Si el archivo no existe o está roto, se arranca con la lista vacía (no se pierde la app)
    try:
        return json.loads(RUTA_CONVERSACIONES.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return []


def escribir_conversaciones():
    # Se escribe primero un archivo temporal y después se reemplaza el original: si la app se corta
    # a mitad de la escritura, el archivo anterior queda entero.
    temporal = RUTA_CONVERSACIONES.with_suffix(".tmp")
    temporal.write_text(json.dumps(st.session_state.conversaciones, ensure_ascii=False, indent=1),
                        encoding="utf-8")
    temporal.replace(RUTA_CONVERSACIONES)


if "conversaciones" not in st.session_state:
    # [{"id", "hora", "mensajes"}], la más nueva primero. Se lee del archivo una vez por sesión.
    st.session_state.conversaciones = leer_conversaciones()
if "historial" not in st.session_state:
    st.session_state.historial = []        # mensajes de la conversación abierta
if "contexto" not in st.session_state:
    st.session_state.contexto = None       # pedido activo de la conversación abierta (memoria.py)
if "conversacion_actual" not in st.session_state:
    st.session_state.conversacion_actual = None   # id de la conversación abierta, si ya se guardó
if "siguiente_id" not in st.session_state:
    st.session_state.siguiente_id = 1 + max((c["id"] for c in st.session_state.conversaciones),
                                            default=0)


def guardar_conversacion_actual():
    # Pasa la conversación abierta a la lista de anteriores (o la actualiza si ya estaba)
    if not st.session_state.historial:
        return
    actual = st.session_state.conversacion_actual
    for conversacion in st.session_state.conversaciones:
        if conversacion["id"] == actual:
            conversacion["mensajes"] = list(st.session_state.historial)
            conversacion["contexto"] = st.session_state.contexto
            break
    else:
        st.session_state.conversaciones.insert(0, {
            "id": st.session_state.siguiente_id,
            "hora": datetime.now().strftime("%d/%m %H:%M"),
            "mensajes": list(st.session_state.historial),
            "contexto": st.session_state.contexto,
        })
        st.session_state.siguiente_id += 1
    escribir_conversaciones()


def nuevo_chat():
    guardar_conversacion_actual()
    st.session_state.historial = []
    st.session_state.contexto = None
    st.session_state.conversacion_actual = None


def abrir_conversacion(conversacion: dict):
    guardar_conversacion_actual()
    st.session_state.historial = list(conversacion["mensajes"])
    st.session_state.contexto = conversacion.get("contexto")
    st.session_state.conversacion_actual = conversacion["id"]


def resumen(conversacion: dict) -> tuple[str, str]:
    # Título (el primer pedido, recortado) y subtítulo (hora, canal y segmento) para la barra lateral
    pedido = next((m["contenido"] for m in conversacion["mensajes"] if m["rol"] == "user"), "")
    titulo = pedido if len(pedido) <= 42 else pedido[:40].rstrip() + "…"
    pieza = next((m for m in conversacion["mensajes"] if m.get("canal")), None)
    subtitulo = conversacion["hora"] + (f" · {pieza['canal']} · {pieza['segmento']}" if pieza else "")
    return titulo, subtitulo


# --------------------------------------------------------------------------
# Etiquetas de cada pieza: salen del brief del estratega y del aviso final
# --------------------------------------------------------------------------

def etiquetas_de(resultado: dict) -> dict:
    # No cambia lo que devuelve responder(): lee el brief que ya viene en el detalle.
    brief = next((p["contenido"] for p in resultado.get("detalle", [])
                  if p["titulo"] == "Estratega: brief"), "")
    canal = re.search(r"CANAL:\s*\**\s*(\w+)", brief)
    if not canal or resultado.get("modo") == "consulta":
        return {}   # dudas sobre la guía o pedidos fuera de alcance: sin etiquetas
    segmento = re.search(r"SEGMENTO:\s*\**\s*(\w+)", brief, re.IGNORECASE)
    texto = resultado["respuesta"]
    if "✅" in texto:
        estado, clase = "Guardada en el historial", "ok"
    elif "⚠️" in texto or texto.startswith("No pude"):
        estado, clase = "Borrador pendiente", "pendiente"
    else:
        estado, clase = "Lista para publicar", "ok"
    nombre_canal = canal.group(1).capitalize()
    return {"canal": {"Whatsapp": "WhatsApp", "Linkedin": "LinkedIn"}.get(nombre_canal, nombre_canal),
            "segmento": segmento.group(1).capitalize() if segmento else "Todos",
            "estado": estado, "clase": clase}


def mostrar_etiquetas(mensaje: dict):
    if not mensaje.get("canal"):
        return
    st.markdown(
        '<div class="etiquetas">'
        f'<span class="etiqueta">{html.escape(mensaje["canal"])}</span>'
        f'<span class="etiqueta">{html.escape(mensaje["segmento"])}</span>'
        f'<span class="etiqueta {mensaje["clase"]}">{html.escape(mensaje["estado"])}</span>'
        '</div>', unsafe_allow_html=True)


def mostrar_detalle(detalle: list[dict]):
    if not detalle:
        return
    with st.expander("Ver pasos y tiempo de respuesta"):
        for paso in detalle:
            st.markdown(f"**{paso['titulo']}**")
            st.text(paso["contenido"])


# --------------------------------------------------------------------------
# Barra lateral: nuevo chat y conversaciones anteriores
# --------------------------------------------------------------------------

with st.sidebar:
    st.button("＋ Nuevo chat", on_click=nuevo_chat, use_container_width=True)
    st.markdown('<p class="seccion">Conversaciones anteriores</p>', unsafe_allow_html=True)
    if not st.session_state.conversaciones:
        st.markdown('<p class="suave">Todavía no hay conversaciones.</p>', unsafe_allow_html=True)
    for conversacion in st.session_state.conversaciones:
        titulo, subtitulo = resumen(conversacion)
        abierta = conversacion["id"] == st.session_state.conversacion_actual
        st.button(f"{'▸ ' if abierta else ''}{titulo}  \n{subtitulo}",
                  key=f"conversacion_{conversacion['id']}", on_click=abrir_conversacion,
                  args=(conversacion,), use_container_width=True)

# --------------------------------------------------------------------------
# Encabezado, ejemplos y conversación
# --------------------------------------------------------------------------

st.markdown(f'<div class="marca"><div class="marca-icono">{ICONO_CASA}</div>'
            '<h1>hornero.</h1></div>', unsafe_allow_html=True)
st.markdown('<p class="suave">Asistente de Marketing · Etapa 1</p>', unsafe_allow_html=True)

pregunta_ejemplo = None
if not st.session_state.historial:
    st.subheader("¿Qué pieza armamos hoy?")
    st.write("Pedí un post, email, WhatsApp, push o LinkedIn. El estratega define qué comunicar, "
             "el redactor escribe y el revisor controla la guía de marca. Si decís \"guardala\", "
             "queda en el historial.")
    st.markdown('<p class="seccion">Probá con un ejemplo</p>', unsafe_allow_html=True)
    for indice, ejemplo in enumerate(EJEMPLOS):
        if st.button(ejemplo, key=f"ejemplo_{indice}", use_container_width=True):
            pregunta_ejemplo = ejemplo

for mensaje in st.session_state.historial:
    with st.chat_message(mensaje["rol"]):
        if mensaje["rol"] == "assistant":
            mostrar_etiquetas(mensaje)
        st.markdown(mensaje["contenido"])
        if mensaje["rol"] == "assistant":
            mostrar_detalle(mensaje.get("detalle", []))

entrada = st.chat_input("Pedile una pieza a Marketing...")
pregunta = pregunta_ejemplo or entrada
if pregunta:
    st.session_state.historial.append({"rol": "user", "contenido": pregunta})
    with st.chat_message("user"):
        st.markdown(pregunta)

    with st.chat_message("assistant"):
        with st.spinner("El estratega, el redactor y el revisor están trabajando..."):
            resultado, st.session_state.contexto = responder_con_memoria(
                pregunta, st.session_state.contexto)
        mensaje = {"rol": "assistant", "contenido": resultado["respuesta"],
                   "detalle": resultado.get("detalle", []), **etiquetas_de(resultado)}
        mostrar_etiquetas(mensaje)
        st.markdown(mensaje["contenido"])
        mostrar_detalle(mensaje["detalle"])

    st.session_state.historial.append(mensaje)
    guardar_conversacion_actual()
    if st.session_state.conversacion_actual is None:
        # Recién guardada: queda marcada como la abierta en la barra lateral
        st.session_state.conversacion_actual = st.session_state.conversaciones[0]["id"]
    st.rerun()   # para que la barra lateral muestre la conversación al instante
