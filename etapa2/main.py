"""
main.py: chat de la etapa 2 (supervisor con Marketing, RRHH y Supply Chain).

Cómo correrla (desde esta carpeta, con el venv activado):
    streamlit run main.py

Mismo diseño que la app de la etapa 1 (etapa1/main.py). La conversación vive en la sesión:
"Nuevo chat" o recargar la página la borran.
"""

import json
import sys
from pathlib import Path

import streamlit as st
import streamlit.components.v1 as components

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from etapa2.agentes import responder
from common.rag import precargar_modelo


st.set_page_config(page_title="Hornero · Asistente interno", page_icon="🏠", layout="centered")


@st.cache_resource
def arrancar_precarga():
    # Carga el modelo de embeddings en segundo plano una sola vez (ver etapa1/main.py)
    precargar_modelo()


arrancar_precarga()

# Mismos estilos que etapa1/main.py
st.markdown("""<style>
    .stApp {background: radial-gradient(ellipse at 50% 12%, #25213b 0%, #151620 42%, #101119 82%);
            color: #f1f0f7;}
    .block-container {max-width: 790px; padding-top: 2.5rem; padding-bottom: 6rem;}
    h1 {letter-spacing: -.045em; font-weight: 570;}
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
    /* "button" sin ">": el botón con ayuda (Nuevo chat) queda dentro de un tooltip */
    div.stButton button, div.stDownloadButton button
        {border-radius: 14px; border: 1px solid #414052; background: #1c1d2b; color: #f1f0f7;}
    div.stButton button:hover, div.stDownloadButton button:hover
        {border-color: #b7a9ff; color: #b7a9ff;}
    div[data-testid="stExpander"] {border: 1px solid #414052; border-radius: 12px;}
    .marca {display: flex; align-items: center; gap: 12px;}
    .marca-icono {width: 44px; height: 44px; border-radius: 12px; background: #b7a9ff;
                  display: flex; align-items: center; justify-content: center;}
    .marca h1 {margin: 0; padding: 0; font-size: 2.6rem;}
    .seccion {font-size: 12px; font-weight: 600; letter-spacing: .06em; text-transform: uppercase;
              color: #a9a7bd; margin: 1rem 0 .4rem;}
    /* Streamlit arranca con el tema claro: sin esto, el texto queda gris oscuro sobre el fondo
       oscuro y no se lee. */
    .stApp [data-testid="stMarkdownContainer"] p, .stApp [data-testid="stMarkdownContainer"] li,
    .stApp [data-testid="stMarkdownContainer"] strong, .stApp h1, .stApp h2, .stApp h3,
    .stApp [data-testid="stMarkdownContainer"] td, .stApp [data-testid="stMarkdownContainer"] th,
    .stApp [data-testid="stExpander"] summary, .stApp [data-testid="stExpander"] summary *
        {color: #f1f0f7;}
    .stApp [data-testid="stText"], .stApp [data-testid="stText"] *,
    .stApp [data-testid="stCaptionContainer"] {color: #c9c7d9;}
    .stApp [data-testid="stExpander"] details {background: transparent;}
    .stApp p.suave {color: #a9a7bd; font-size: 14px; margin: .2rem 0 0;}
    .stApp p.seccion {color: #a9a7bd;}
</style>""", unsafe_allow_html=True)

ICONO_CASA = ('<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="#1a1c28" '
              'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" role="img" '
              'aria-label="Hornero"><path d="M3 11l9-7 9 7"/><path d="M5 10v10h14V10"/>'
              '<path d="M10 20v-6h4v6"/></svg>')

if "historial_etapa2" not in st.session_state:
    st.session_state.historial_etapa2 = []
if "memoria_etapa2" not in st.session_state:
    st.session_state.memoria_etapa2 = None

encabezado, nuevo = st.columns([5, 1], vertical_alignment="center")
with encabezado:
    st.markdown(f'<div class="marca"><div class="marca-icono">{ICONO_CASA}</div>'
                '<h1>hornero.</h1></div>', unsafe_allow_html=True)
    st.markdown('<p class="suave">Asistente interno · Marketing, RRHH y Supply Chain</p>',
                unsafe_allow_html=True)
with nuevo:
    if st.button("Nuevo chat", help="Borrar esta conversación", use_container_width=True):
        st.session_state.historial_etapa2 = []
        st.session_state.memoria_etapa2 = None
        st.rerun()


def boton_copiar(texto):
    # st.download_button no copia al portapapeles: un botón chico en un iframe con JS. El iframe
    # de Streamlit tiene permiso clipboard-write; si el navegador lo niega, se usa execCommand.
    components.html(f"""
        <button id="b" style="font: 14px 'Source Sans Pro', sans-serif; padding: 6px 14px;
            border-radius: 14px; border: 1px solid #414052; background: #1c1d2b; color: #f1f0f7;
            cursor: pointer;">Copiar traza</button>
        <script>
        const texto = {json.dumps(texto).replace("</", "<\\/")};
        const boton = document.getElementById("b");
        // El aviso va en el mismo botón: el iframe es angosto y un texto al costado no se ve
        const aviso = (t) => {{ boton.textContent = t;
                               setTimeout(() => boton.textContent = "Copiar traza", 2500); }};
        boton.onclick = async () => {{
            try {{ await navigator.clipboard.writeText(texto); }}
            catch (e) {{
                const area = document.createElement("textarea");
                area.value = texto; document.body.appendChild(area); area.select();
                const ok = document.execCommand("copy"); area.remove();
                if (!ok) {{ aviso("No se pudo: descargala"); return; }}
            }}
            aviso("¡Copiada!");
        }};
        </script>""", height=42)


def cerrar_pasos(clave):
    st.session_state[clave] = False


def mostrar_detalle(detalle, clave):
    """Pasos del turno en un desplegable con estado.

    Antes la traza (JSON de ~160.000 caracteres) se mostraba entera con st.text: al abrir el
    desplegable la página se hacía muy larga y no había forma práctica de volver a cerrarlo. Ahora
    el desplegable tiene un botón "Ocultar pasos" al final, la traza va en un cuadro de alto fijo
    con scroll, y solo se dibuja con el desplegable abierto.
    """
    if not detalle:
        return
    pasos = st.expander("Ver pasos y tiempo de respuesta", key=clave, on_change="rerun")
    if not pasos.open:
        return
    with pasos:
        for paso in detalle:
            st.markdown(f"**{paso['titulo']}**")
            if paso["titulo"].startswith("Traza del turno · "):
                eventos = json.loads(paso["contenido"])
                turno_id = eventos[0]["turno_id"]
                st.caption("La traza contiene datos de negocio de este turno; compartila solo para debugging autorizado.")
                st.code(paso["contenido"], language="json", height=320)
                copiar, descargar = st.columns([1, 2], vertical_alignment="center")
                with copiar:
                    boton_copiar(paso["contenido"])
                with descargar:
                    st.download_button("Descargar traza (JSON)", paso["contenido"],
                        file_name=f"hornero-traza-{turno_id}.json", mime="application/json",
                        key=f"traza-{turno_id}")
            else:
                st.text(paso["contenido"])
        st.button("Ocultar pasos", key=f"{clave}-cerrar", on_click=cerrar_pasos, args=(clave,))


pregunta_ejemplo = None
if not st.session_state.historial_etapa2:
    st.subheader("¿Qué resolvemos hoy?")
    st.write("Conversá sobre Hornero: podemos explorar ideas, consultar datos y retomar lo que venimos hablando.")
    st.markdown('<p class="seccion">Probá con un ejemplo</p>', unsafe_allow_html=True)
    ejemplos = [
        "Armá un post de Instagram para clientes Premium sobre la nueva línea de aires acondicionados.",
        "¿Qué factores explican más las renuncias?",
        "¿Qué categoría vendió más unidades en 2025 y en qué región?",
    ]
    for indice, ejemplo in enumerate(ejemplos):
        if st.button(ejemplo, key=f"ejemplo_{indice}", use_container_width=True):
            pregunta_ejemplo = ejemplo

# La clave del desplegable es la posición del mensaje en el historial: es la misma en el turno en
# que se responde y en las recargas siguientes, así que abierto o cerrado se conserva.
for indice, mensaje in enumerate(st.session_state.historial_etapa2):
    with st.chat_message(mensaje["rol"]):
        st.markdown(mensaje["contenido"])
        if mensaje["rol"] == "assistant":
            mostrar_detalle(mensaje["detalle"], f"pasos-{indice}")

entrada = st.chat_input("Preguntale algo a Hornero...")
pregunta = pregunta_ejemplo or entrada
if pregunta:
    historial_previo = list(st.session_state.historial_etapa2)
    st.session_state.historial_etapa2.append({"rol": "user", "contenido": pregunta})
    with st.chat_message("user"):
        st.markdown(pregunta)
    with st.chat_message("assistant"):
        with st.spinner("Hornero está pensando..."):
            resultado = responder(pregunta, historial=historial_previo,
                                  memoria=st.session_state.memoria_etapa2)
        st.markdown(resultado["respuesta"])
        mostrar_detalle(resultado["detalle"], f"pasos-{len(st.session_state.historial_etapa2)}")
    st.session_state.historial_etapa2.append({
        "rol": "assistant", "contenido": resultado["respuesta"], "detalle": resultado["detalle"],
    })
    st.session_state.memoria_etapa2 = resultado["memoria"]
