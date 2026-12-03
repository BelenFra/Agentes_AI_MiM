"""
main.py: aplicación de Streamlit para probar SOLO los agentes de marketing.

Cómo correrla (desde esta carpeta, con el venv activado):
    streamlit run main.py
"""

import sys
from pathlib import Path

import streamlit as st

# Suma la raíz del repo a los imports, para encontrar common/ y etapa1/ corriendo desde esta carpeta
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from common.rag import precargar_modelo
from etapa1.agentes import responder

st.set_page_config(page_title="Asistente Hornero", page_icon="🏠")


@st.cache_resource
def arrancar_precarga():
    # El modelo de embeddings tarda en cargar. En vez de hacerlo al abrir (la página tardaba ~20 s)
    # o en la primera consulta, se carga en segundo plano mientras la persona escribe.
    # cache_resource: Streamlit vuelve a correr este archivo en cada mensaje; así se lanza una sola vez.
    precargar_modelo()


arrancar_precarga()
st.title("🏠 Asistente Hornero")
st.caption("TP Aplicaciones de IA Generativa: sistema multiagente")

if "historial" not in st.session_state:
    st.session_state.historial = []


def mostrar_detalle(detalle: list[dict]):
    if not detalle:
        return
    with st.expander("Ver detalle (agentes y tools)"):
        for paso in detalle:
            st.markdown(f"**{paso['titulo']}**")
            st.text(paso["contenido"])


# Mostrar la conversación
for mensaje in st.session_state.historial:
    with st.chat_message(mensaje["rol"]):
        st.markdown(mensaje["contenido"])
        mostrar_detalle(mensaje.get("detalle", []))

# Nueva pregunta
if pregunta := st.chat_input("Escribí tu consulta..."):
    st.session_state.historial.append({"rol": "user", "contenido": pregunta})
    with st.chat_message("user"):
        st.markdown(pregunta)

    with st.chat_message("assistant"):
        with st.spinner("Pensando..."):
            resultado = responder(pregunta)
        st.markdown(resultado["respuesta"])
        mostrar_detalle(resultado.get("detalle", []))

    st.session_state.historial.append({
        "rol": "assistant",
        "contenido": resultado["respuesta"],
        "detalle": resultado.get("detalle", []),
    })
