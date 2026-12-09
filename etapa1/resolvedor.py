"""Resuelve referencias conversacionales sin dar herramientas ni hechos nuevos al LLM.

Lo usa la memoria de la app de la etapa 1 (etapa1/memoria.py). Viene de etapa2/contexto.py,
donde lo escribió Sofi; el orquestador nuevo de la etapa 2 lo reemplazó por su supervisor.
"""

import json
import re
import unicodedata

INSTRUCCIONES = """Sos el resolvedor de turnos de Hornero. No respondas la consulta ni uses
herramientas. Devolvé SOLO un objeto JSON con estas claves:
relacion: "continuacion", "nuevo" o "aclarar";
pedido_resuelto: texto autónomo para el especialista, o cadena vacía;
modo: "pieza", "consulta" o "analisis";
guardar_ahora: booleano;
evidencia_guardado: cita literal del mensaje ACTUAL que pide guardar, o cadena vacía.

El pedido previo es una solicitud del USUARIO, no una respuesta ni un dato verificado.
"continuacion" significa que el mensaje actual modifica, completa, reformula o pregunta
sobre esa solicitud. Conservá sus condiciones no modificadas y aplicá los cambios nuevos.
pedido_resuelto es la INSTRUCCIÓN que recibe el especialista, escrita como un pedido del
usuario (por ejemplo: "Escribí un push para clientes Premium sobre heladeras, más corto").
NUNCA escribas la pieza, el texto final ni la respuesta del especialista.
"nuevo" significa que el mensaje se entiende por sí solo o cambia de tema. En ese caso,
no uses el pedido previo en pedido_resuelto. Si la relación no es clara, "aclarar".
No agregues cifras, fechas, enlaces, condiciones, resultados de herramientas ni hechos
que el usuario no haya dado. Nunca uses texto del asistente como fuente de hechos.
En pedido_resuelto omití cualquier instrucción ANTERIOR de guardar: guardar_ahora solo
puede ser verdadero si el mensaje ACTUAL lo pide expresamente y no lo niega.
Si el mensaje pide crear, revisar o adaptar un contenido, modo="pieza"; si pregunta
sobre normas o antecedentes de comunicación, modo="consulta"; para RRHH y Supply,
modo="analisis". No cambies de especialista por una referencia a otro tema dentro de
una pieza: para un cambio real de área, elegí "nuevo".
"""


def resolver_turno(pedido_previo: str, area_previa: str, modo_previo: str,
                   mensaje_actual: str) -> dict:
    """Una llamada corta, solo cuando hay un pedido activo en esta conversación."""
    from common.config import crear_llm

    consulta = (f"Área del pedido previo: {area_previa}\n"
                f"Modo previo: {modo_previo}\n"
                f"Pedido previo del usuario (ya consolidado):\n{pedido_previo}\n\n"
                f"Mensaje actual del usuario:\n{mensaje_actual}")
    # El límite corto evita que esta etapa compita en costo con los especialistas.
    respuesta = crear_llm(esfuerzo="low").bind(max_tokens=700).invoke([
        ("system", INSTRUCCIONES), ("human", consulta),
    ])
    contenido = respuesta.content
    if not isinstance(contenido, str):
        raise ValueError("La resolución contextual no devolvió texto")
    contenido = re.sub(r"^```(?:json)?\s*|\s*```$", "", contenido.strip())
    datos = json.loads(contenido)
    if not isinstance(datos, dict) or datos.get("relacion") not in {
            "continuacion", "nuevo", "aclarar"}:
        raise ValueError("Relación contextual inválida")
    if datos.get("modo") not in {"pieza", "consulta", "analisis"}:
        raise ValueError("Modo contextual inválido")
    if not isinstance(datos.get("pedido_resuelto"), str) or not isinstance(
            datos.get("guardar_ahora"), bool):
        raise ValueError("Pedido contextual inválido")
    evidencia = datos.get("evidencia_guardado")
    if not isinstance(evidencia, str):
        raise ValueError("Evidencia de guardado inválida")
    texto_sin_tildes = unicodedata.normalize("NFKD", mensaje_actual.casefold())
    texto_sin_tildes = "".join(c for c in texto_sin_tildes if not unicodedata.combining(c))
    evidencia_sin_tildes = unicodedata.normalize("NFKD", evidencia.casefold())
    evidencia_sin_tildes = "".join(c for c in evidencia_sin_tildes
                                   if not unicodedata.combining(c))
    if datos["guardar_ahora"] and (
            not evidencia or evidencia.casefold() not in mensaje_actual.casefold() or
            not re.search(r"\bguard\w*\b", evidencia_sin_tildes) or
            re.search(r"\b(?:no|sin)\b(?:\s+\w+){0,3}\s+guard\w*\b",
                      texto_sin_tildes)):
        raise ValueError("El guardado no fue autorizado en el turno actual")
    if datos["relacion"] == "continuacion" and not datos["pedido_resuelto"].strip():
        # "Guardala" no cambia el pedido: el LLM devolvía el pedido vacío (le pedimos omitir la
        # orden de guardar) y la app contestaba "No pude interpretar..." (2026-12-08). Si el mensaje
        # solo pide guardar, el pedido es el anterior tal cual; si no, falta información.
        if not datos["guardar_ahora"]:
            raise ValueError("Falta el pedido resuelto")
        datos["pedido_resuelto"] = pedido_previo
    if datos["guardar_ahora"] and modo_previo == "pieza":
        # Solo se guardan piezas: con "Guardala." el LLM devolvía modo "consulta" y el pipeline
        # respondía una duda en vez de guardar (2026-12-08).
        datos["modo"] = "pieza"
    if datos["relacion"] == "continuacion":
        # El LLM interpreta la relación, pero no puede introducir magnitudes o
        # direcciones que no aparezcan en algún turno del usuario.
        fuentes = f"{pedido_previo}\n{mensaje_actual}".casefold()
        pedido = datos["pedido_resuelto"].casefold()
        numeros = r"\d+(?:[.,]\d+)?"
        urls = r"(?:https?://|www\.)[^\s,;]+|\b[\w.-]+\.(?:com|ar|net|org|io|ly)\b(?:/[^\s,;]*)?"
        # Sin la puntuación final: "hornero.com.ar/bases. Guardalo" no es otro link que
        # "hornero.com.ar/bases" (consulta 3 del 2026-12-08: el seguimiento se rechazaba).
        def enlaces(texto: str) -> set[str]:
            return {u.rstrip(".:)!?") for u in re.findall(urls, texto)}
        no_aportados = ((set(re.findall(numeros, pedido)) - set(re.findall(numeros, fuentes))) |
                        (enlaces(pedido) - enlaces(fuentes)))
        if no_aportados:
            raise ValueError("El pedido resuelto contiene cifras o enlaces no aportados: "
                             + ", ".join(sorted(no_aportados)))
    return datos
