"""
agent_utils.py: helpers para invocar agentes y mostrar sus pasos (los mismos de la notebook de la Clase 4).

Uso:
    from common.agent_utils import preguntar, pasos_para_la_app
"""


def pide_guardado(mensaje: str) -> bool:
    """Barrera de escritura: orden explícita actual y ausencia de una negación."""
    import re
    import unicodedata
    texto = unicodedata.normalize("NFKD", mensaje.casefold())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    orden = r"\bguard(?:a|alo|ala|ar|arlo|arla|ame|anos|en|emos(?:la|lo)?)\b"
    negada = r"\b(?:no|sin)\b(?:\s+\w+){0,3}\s+guard\w*\b"
    return bool(re.search(orden, texto) and not re.search(negada, texto))


def preguntar(agente, texto: str, verbose: bool = False) -> str:
    # Invoca un agente y devuelve su respuesta final.
    # Con verbose=True muestra qué tools llamó.
    from common.trazabilidad import invocar_observado
    resultado = invocar_observado(agente, {"messages": [{"role": "user", "content": texto}]}, "agente_sql")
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


def resultados_de_tools(resultado) -> list[tuple[str, object]]:
    """Asocia cada respuesta de tool a su llamada, aun si ToolMessage no trae name."""
    nombres = {tc["id"]: tc["name"] for mensaje in resultado["messages"]
               for tc in (getattr(mensaje, "tool_calls", None) or [])
               if tc.get("id") and tc.get("name")}
    return [(getattr(mensaje, "name", None) or
             nombres.get(getattr(mensaje, "tool_call_id", None), ""), mensaje.content)
            for mensaje in resultado["messages"] if mensaje.type == "tool"]


def pasos_con_resultados(resultado) -> list[dict]:
    """Detalle por tool_call_id: el orden de llegada no asocia resultados a llamadas."""
    import json
    from common.trazabilidad import seguro
    respuestas = {getattr(m, "tool_call_id", None): m for m in resultado["messages"]
                  if getattr(m, "type", None) == "tool" and getattr(m, "tool_call_id", None)}
    pasos = []
    for mensaje in resultado["messages"]:
        for llamada in getattr(mensaje, "tool_calls", None) or []:
            respuesta = respuestas.get(llamada.get("id"))
            datos = {"call_id": llamada.get("id"), "argumentos": llamada.get("args", {}),
                     "estado": getattr(respuesta, "status", "success") if respuesta else "sin_respuesta",
                     "resultado": getattr(respuesta, "content", None)}
            pasos.append({"titulo": f"Tool llamada: {llamada['name']}",
                          "contenido": json.dumps(seguro(datos), ensure_ascii=False)})
    return pasos


def evidencias_de_tools(resultado) -> list[dict]:
    """Datos de ejecución reutilizables: herramienta, parámetros, contenido y fecha."""
    from datetime import datetime, timezone
    llamadas = {tc["id"]: tc for mensaje in resultado["messages"]
                for tc in (getattr(mensaje, "tool_calls", None) or []) if tc.get("id")}
    evidencias = []
    for mensaje in resultado["messages"]:
        if mensaje.type != "tool":
            continue
        llamada = llamadas.get(getattr(mensaje, "tool_call_id", None), {})
        evidencias.append({"herramienta": getattr(mensaje, "name", None) or llamada.get("name"),
                           "parametros": llamada.get("args", {}), "contenido": mensaje.content,
                           "estado": getattr(mensaje, "status", "success"),
                           "fecha": datetime.now(timezone.utc).isoformat()})
    return evidencias
