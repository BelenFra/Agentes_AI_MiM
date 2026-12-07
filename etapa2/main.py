"""Chat funcional de Etapa 2. Desde esta carpeta: streamlit run main.py."""

import sys
import json
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from etapa2.agentes import responder
from common.rag import precargar_modelo


st.set_page_config(page_title="Hornero · Asistente interno", page_icon="🏠", layout="centered")


@st.cache_resource
def arrancar_precarga():
    precargar_modelo()


arrancar_precarga()

st.markdown("""<style>
    .stApp {background: radial-gradient(ellipse at 50% 12%, #25213b 0%, #151620 42%, #101119 82%);
            color: #f1f0f7;}
    .block-container {max-width: 790px; padding-top: 2.5rem; padding-bottom: 6rem;}
    h1 {letter-spacing: -.045em; font-weight: 570;}
    div[data-testid="stChatMessage"] {background: #1a1c28; border: 1px solid #323142;
                                       border-radius: 18px; margin-bottom: .8rem;}
    div[data-testid="stChatInput"] {background: #1a1c28; border-radius: 18px;}
    div.stButton > button {border-radius: 14px; border: 1px solid #414052;
                           background: #1c1d2b; color: #f1f0f7;}
    div.stButton > button:hover {border-color: #b7a9ff; color: #b7a9ff;}
    div[data-testid="stExpander"] {border: 1px solid #414052; border-radius: 12px;}
</style>""", unsafe_allow_html=True)

if "historial_etapa2" not in st.session_state:
    st.session_state.historial_etapa2 = []
if "memoria_etapa2" not in st.session_state:
    st.session_state.memoria_etapa2 = None

encabezado, nuevo = st.columns([5, 1])
with encabezado:
    st.title("hornero.")
    st.caption("Asistente interno · Marketing, RRHH y Supply Chain")
with nuevo:
    if st.button("Nuevo chat", help="Borrar esta conversación", use_container_width=True):
        st.session_state.historial_etapa2 = []
        st.session_state.memoria_etapa2 = None
        st.rerun()


def mostrar_detalle(detalle):
    if not detalle:
        return
    with st.expander("Ver pasos y tiempo de respuesta"):
        for paso in detalle:
            st.markdown(f"**{paso['titulo']}**")
            st.text(paso["contenido"])
            if paso["titulo"].startswith("Traza del turno · "):
                eventos = json.loads(paso["contenido"])
                turno_id = eventos[0]["turno_id"]
                st.caption("La traza contiene datos de negocio de este turno; compartila solo para debugging autorizado.")
                st.download_button("Descargar traza (JSON)", paso["contenido"],
                    file_name=f"hornero-traza-{turno_id}.json", mime="application/json",
                    key=f"traza-{turno_id}")


pregunta_ejemplo = None
if not st.session_state.historial_etapa2:
    st.subheader("¿Qué resolvemos hoy?")
    st.write("Conversá sobre Hornero: podemos explorar ideas, consultar datos y retomar lo que venimos hablando.")
    ejemplos = [
        "Armá un post de Instagram para clientes Premium sobre la nueva línea de aires acondicionados.",
        "¿Qué factores explican más las renuncias?",
        "¿Qué categoría vendió más unidades en 2025 y en qué región?",
    ]
    for indice, ejemplo in enumerate(ejemplos):
        if st.button(ejemplo, key=f"ejemplo_{indice}", use_container_width=True):
            pregunta_ejemplo = ejemplo

for mensaje in st.session_state.historial_etapa2:
    with st.chat_message(mensaje["rol"]):
        st.markdown(mensaje["contenido"])
        if mensaje["rol"] == "assistant":
            mostrar_detalle(mensaje["detalle"])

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
        mostrar_detalle(resultado["detalle"])
    st.session_state.historial_etapa2.append({
        "rol": "assistant", "contenido": resultado["respuesta"], "detalle": resultado["detalle"],
    })
    st.session_state.memoria_etapa2 = resultado["memoria"]
