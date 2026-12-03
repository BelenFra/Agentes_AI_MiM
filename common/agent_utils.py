"""
agent_utils.py: helpers para invocar agentes y mostrar sus pasos (los mismos de la notebook de la Clase 4).

Uso:
    from common.agent_utils import preguntar, pasos_para_la_app
"""


def preguntar(agente, texto: str, verbose: bool = False) -> str:
    # Invoca un agente y devuelve su respuesta final.
    # Con verbose=True muestra qué tools llamó.
    resultado = agente.invoke({"messages": [{"role": "user", "content": texto}]})
    if verbose:
        mostrar_pasos(resultado)
    return resultado["messages"][-1].content


def mostrar_pasos(resultado) -> list:
    # Imprime las tools que llamó el agente, en orden, y devuelve sus nombres.
    nombres = []
    print("  [PASOS INTERMEDIOS]")
    for msg in resultado["messages"]:
        for tc in getattr(msg, "tool_calls", None) or []:
            print(f"  → Llama tool: {tc['name']}({tc['args']})")
            nombres.append(tc["name"])
    print()
    return nombres


def pasos_para_la_app(resultado) -> list[dict]:
    # Igual que mostrar_pasos, pero devuelve los pasos en el formato que muestra main.py
    return [{"titulo": f"Tool llamada: {tc['name']}", "contenido": str(tc["args"])}
            for msg in resultado["messages"] for tc in (getattr(msg, "tool_calls", None) or [])]
