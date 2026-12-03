"""
agentes.py: acá se definen los agentes y cómo se conectan entre sí.

Por ahora hay un único agente muy simple, con un system prompt trivial y una sola
tool. Para el TP lo tienen que reemplazar por el sistema multiagente que diseñen.

main.py solo usa la función responder(): mientras respeten lo que devuelve,
pueden cambiar todo lo que hay detrás sin tocar la app de Streamlit.
"""

from langchain.agents import create_agent

from common.agent_utils import pasos_para_la_app, preguntar
from common.config import crear_llm
from etapa1.tools import fecha_de_hoy

llm = crear_llm()


# --------------------------------------------------------------------------
# Agente de ejemplo
# --------------------------------------------------------------------------

agente_simple = create_agent(
    model=llm,
    tools=[fecha_de_hoy],
    system_prompt="Sos un asistente amable de Hornero. Respondé en forma breve.",
)


def responder(pregunta: str) -> dict:
    """Punto de entrada que usa main.py.

    Devuelve un diccionario con:
      - "respuesta": el texto final que se muestra en el chat.
      - "detalle": lista de pasos intermedios para mostrar en la app, cada uno como
        {"titulo": str, "contenido": str}. Sirve para ver qué agente o tool actuó.
    """
    resultado = agente_simple.invoke({"messages": [{"role": "user", "content": pregunta}]})
    return {"respuesta": resultado["messages"][-1].content, "detalle": pasos_para_la_app(resultado)}


if __name__ == "__main__":
    print(preguntar(agente_simple, "¿Qué día es hoy?", verbose=True))
