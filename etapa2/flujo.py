"""Supervisor de flujo fijo: reformular → ejecutar → componer.

Alternativa al supervisor libre de agentes.py (un LLM con 8 herramientas en loop). Acá el LLM
interviene en dos puntos acotados y el código hace el resto:

1. Reformular y enrutar (LLM, sin herramientas): lee la conversación reciente y el mensaje nuevo y
   devuelve qué hacer y, para cada área, UNA pregunta completa y autosuficiente. Es el paso que
   reemplaza las citas literales, los `cambios`, `tarea_id` y `depende_de` del diseño libre.
2. Ejecutar (código): llama a los especialistas en orden; el guardado lo decide `pide_guardado` con
   el mensaje del usuario; entre Supply y Marketing pasa solo la categoría (`compartible`).
3. Componer (código + LLM acotado): la respuesta de cada especialista se muestra tal cual. El LLM
   solo escribe una frase de apertura y una de cierre, y el código las descarta si traen cifras,
   contactos, tuteo, promesas de acciones o afirmaciones de guardado.

Es el diseño por defecto. El libre se activa con HORNERO_SUPERVISOR=libre en el .env; ver
DECISIONES.md y etapa2/SUPERVISOR_LIBRE.md.
"""

import json
import re
import time

from common.agent_utils import pide_guardado
from common.trazabilidad import error_publico, registrar
from etapa2.tools import delegar, fecha_actual

AREAS = ("Marketing", "RRHH", "Supply Chain")
HERRAMIENTA_DE = {"Marketing": "delegar_marketing", "RRHH": "delegar_rrhh",
                  "Supply Chain": "delegar_supply"}
MAX_TAREAS = 3
MENSAJES_RECIENTES = 10           # mensajes de la conversación que ve el paso de reformular
LARGO_RESPUESTA_PREVIA = 700      # caracteres de cada respuesta anterior del asistente
FUERA_DE_ALCANCE = ("Esa consulta está fuera de mi alcance: puedo ayudarte con Marketing, RRHH y "
                    "Supply Chain de Hornero y con lo que venimos conversando.")

REFORMULAR = """Sos el coordinador del asistente de Hornero, un e-commerce argentino de artículos
para el hogar. No respondés vos las consultas de negocio: decidís qué especialista las resuelve y
le escribís la pregunta. Especialistas:
- Marketing: crear, adaptar o guardar piezas (Instagram, email, WhatsApp, push, LinkedIn) y dudas
  sobre la guía de marca o piezas anteriores (canales, contactos, legales).
- RRHH: políticas del manual de empleados (remoto, licencias, beneficios), datos de empleados,
  renuncias, riesgo de renuncia y escenarios (por ejemplo, subir sueldos).
- Supply Chain: histórico de ventas por semana, categoría y región, modelo de ventas, escenarios
  (por ejemplo, precio del cobre) y pronóstico con el clima.

Respondé SOLO un objeto JSON:
{"tipo": "tareas" | "conversacion" | "fecha" | "fuera_de_alcance" | "aclaracion",
 "tareas": [{"area": "Marketing" | "RRHH" | "Supply Chain",
             "pedido": "pregunta completa y autosuficiente para el especialista",
             "modo": "pieza" | "consulta",
             "sigue_pieza_anterior": true | false,
             "solo_guardar": true | false,
             "usa_categoria_de_supply": true | false}],
 "respuesta": "solo para conversacion y aclaracion: el texto para el usuario"}

Cómo decidir:
- "tareas": toda consulta de negocio de esas áreas, aunque no nombre a Hornero. Una seguidilla
  corta ("¿y los de 2026?", "¿y si el cobre sube 20%?", "ahora para Premium") es una tarea: armá
  la pregunta completa con lo que se venía hablando.
- "fecha": si pregunta qué día es hoy.
- "fuera_de_alcance": temas ajenos a Hornero y a esta conversación (deportes, cultura general...).
- "conversacion": saludos, qué podés hacer, o preguntas sobre lo ya conversado que se responden
  con la conversación (qué te pregunté, qué me respondiste). Respondé breve, con voseo, sin datos
  nuevos: si hace falta un dato, es una tarea.
- "aclaracion": solo si no se puede saber a qué área o a qué pieza se refiere. Si el mensaje trae
  datos para la pieza en curso (nombres, enlaces, fechas), es una tarea aunque falten otros datos:
  Marketing arma la pieza y marca lo que falta.

Cómo escribir cada pedido:
- Que el especialista lo entienda sin ver la conversación: incluí lo que el usuario dijo antes y
  sigue vigente (por ejemplo, el año, la categoría, el canal, el segmento, el descuento).
- Completá solo lo que el mensaje deja implícito. Si el mensaje cambia de tema ("¿y si me caso?"
  después de una pregunta sobre vacaciones), el pedido es sobre el tema nuevo: no arrastres el
  tema anterior. El especialista también va a ver el mensaje del usuario tal cual.
- Usá solo datos que escribió el usuario, copiados tal cual (no cambies el formato de fechas,
  montos ni enlaces). Nunca pongas en el pedido cifras ni conclusiones que dieron los
  especialistas (ventas, porcentajes de un análisis, datos de empleados).
- No escribas la pieza ni propongas textos, códigos de descuento, títulos ni ideas: eso lo hace
  Marketing. El pedido dice QUÉ pieza hace falta y con qué datos.
- Pedí solo lo que el usuario pide en ESTE mensaje: una seguidilla sobre una cifra ("¿y los de
  2026?") no vuelve a pedir la pieza del mensaje anterior.
- Si el usuario cambió un dato, va el último valor.
- Marketing, pieza nueva o adaptación: modo "pieza". Escribí el pedido completo de la pieza como
  un pedido de redacción ("Armá un mensaje de WhatsApp para…", "Adaptá el post para…"): canal,
  segmento, tema, promoción y TODOS los datos que dio el usuario para esa pieza (nombres, enlaces,
  vigencia), copiados tal cual. No pongas "guardar" en el pedido: el guardado lo decide el sistema
  con el mensaje del usuario.
- sigue_pieza_anterior=true si el mensaje modifica, completa o guarda la pieza de Marketing en curso.
- solo_guardar=true si el mensaje SOLO pide guardar la pieza en curso y no trae ningún dato nuevo.
- Marketing, una duda (dónde escribe un cliente, qué legales lleva un canal): modo "consulta".
- Si una pieza depende de un resultado de Supply Chain (por ejemplo, "la categoría que más
  vendió"), poné primero la tarea de Supply Chain y después la de Marketing con
  usa_categoria_de_supply=true; en su pedido decí "la categoría que indique Supply Chain".
- Si el mensaje pide cosas de varias áreas, una tarea por área, en el orden en que se necesitan.
- Para RRHH y Supply Chain, modo "consulta", sigue_pieza_anterior y solo_guardar en false."""

CONECTOR = """Sos el asistente de Hornero. Ya se resolvió el pedido del usuario: los resultados se
le van a mostrar tal cual, debajo de lo que escribas. Escribí solo dos frases cortas, en español
rioplatense con voseo:
- "apertura": presenta lo que sigue (por ejemplo, "Acá tenés el post para clientes Premium.").
- "cierre": una invitación breve a seguir (por ejemplo, "Si querés, lo ajustamos para otro canal.").
Reglas: no repitas ni resumas cifras, fechas, porcentajes ni datos de los resultados; no
agregues datos, contactos ni enlaces; no digas que algo se guardó; no ofrezcas hacer cosas fuera
de esta conversación (contactar áreas, pedir confirmaciones, enviar mensajes). Si un resultado
tiene pendientes, el cierre puede pedir esos datos. Cada frase, como máximo 25 palabras.
Respondé SOLO un JSON: {"apertura": "...", "cierre": "..."}"""

# Controles de las frases del conector: si alguna falla, esa frase no se muestra.
TUTEO = re.compile(r"\b(?:tienes|puedes|quieres|necesitas|avísame|avisame|dime|pídeme|"
                   r"aquí\s+tienes|desees|prefieres|sabes)\b", re.IGNORECASE)
PROMESA = re.compile(r"\b(?:puedo|podemos|voy\s+a|vamos\s+a|me\s+encargo\s+de)\s+(?:\w+\s+){0,2}"
                     r"(?:solicitar|pedir|contactar|consultar\s+con|verificar|confirmar|averiguar|"
                     r"enviar|mandar|escalar|derivar|llamar|comunicar)|"
                     # Primera prueba con Groq: "confirmamos el mail con Marketing y te lo paso"
                     r"\b(?:confirmamos|consultamos|verificamos|averiguamos|contactamos|escalamos|"
                     r"derivamos|solicitamos|confirmo|consulto|verifico|averiguo)\b|"
                     r"\bte\s+(?:lo|la|los|las)\s+(?:paso|mando|envío|envio)\b|\bte\s+aviso\b",
                     re.IGNORECASE)
GUARDADO = re.compile(r"\b(?:guardad|registrad)[oa]s?\b|\bguard[ée]\b|\bse\s+guard[óo]\b",
                      re.IGNORECASE)
CONTACTO = re.compile(r"@|https?://|www\.|\b[\w-]+\.(?:com|ar|net|org)\b|\d")


def _texto_conversacion(historial):
    recientes = [m for m in (historial or []) if m.get("rol") in {"user", "assistant"}][-MENSAJES_RECIENTES:]
    lineas = []
    for mensaje in recientes:
        contenido = mensaje.get("contenido", "")
        if mensaje["rol"] == "assistant" and len(contenido) > LARGO_RESPUESTA_PREVIA:
            contenido = contenido[:LARGO_RESPUESTA_PREVIA] + " […]"
        lineas.append(("USUARIO: " if mensaje["rol"] == "user" else "ASISTENTE: ") + contenido)
    return "\n\n".join(lineas) or "(sin mensajes anteriores)"


def _json(texto):
    encontrado = re.search(r"\{.*\}", texto or "", re.DOTALL)
    if not encontrado:
        raise ValueError("El modelo no devolvió un JSON")
    return json.loads(encontrado.group(0))


def _llamar(llm, sistema, usuario, paso):
    """Una llamada al LLM, con su entrada y salida en la traza (cuenta como ronda del supervisor)."""
    mensajes = [{"role": "system", "content": sistema}, {"role": "user", "content": usuario}]
    comienzo = time.perf_counter()
    registrar("supervisor_entrada", paso=paso, mensajes=mensajes,
              modelo=getattr(llm, "model_name", None))
    respuesta = llm.invoke(mensajes)
    uso = getattr(respuesta, "usage_metadata", None) or {}
    registrar("supervisor_salida", paso=paso, mensajes=[{"role": "assistant", "content": respuesta.content}],
              uso=uso, segundos=round(time.perf_counter() - comienzo, 4))
    return respuesta.content if isinstance(respuesta.content, str) else ""


def validar_plan(plan):
    """Normaliza el JSON del paso de reformular; descarta lo que no respeta el formato."""
    if not isinstance(plan, dict) or plan.get("tipo") not in {
            "tareas", "conversacion", "fecha", "fuera_de_alcance", "aclaracion"}:
        raise ValueError("Plan con un tipo desconocido")
    tareas = []
    for tarea in plan.get("tareas") or []:
        if not isinstance(tarea, dict) or tarea.get("area") not in AREAS:
            continue
        pedido = str(tarea.get("pedido") or "").strip()
        if not pedido:
            continue
        marketing = tarea["area"] == "Marketing"
        tareas.append({"area": tarea["area"], "pedido": pedido,
                       "modo": tarea.get("modo") if marketing and tarea.get("modo") in {"pieza", "consulta"}
                       else ("pieza" if marketing else "consulta"),
                       "sigue_pieza_anterior": marketing and tarea.get("sigue_pieza_anterior") is True,
                       "solo_guardar": marketing and tarea.get("solo_guardar") is True,
                       "usa_categoria_de_supply": marketing and tarea.get("usa_categoria_de_supply") is True})
    if plan["tipo"] == "tareas" and not tareas:
        raise ValueError("Plan de tareas sin ninguna tarea válida")
    return {"tipo": plan["tipo"], "tareas": tareas[:MAX_TAREAS],
            "respuesta": str(plan.get("respuesta") or "").strip()}


def cifras_ajenas(pedido, textos_usuario):
    """Palabras con dígitos del pedido que el usuario no escribió tal cual.

    Un pedido para Marketing no puede llevar cifras internas (ventas que dio Supply: terminarían
    en una pieza pública) ni datos reformateados o inventados por el paso de reformular (en la
    primera prueba con Groq escribió el código "NUEVO15" y pasó "del 1 al 31 de diciembre" a
    "01/12/2026"). Se compara cada palabra con dígitos, sin separadores de miles."""
    def normal(texto):
        return re.sub(r"(?<=\d)[.\s  ](?=\d{3}\b)", "", texto).casefold()
    escrito = normal(" ".join(textos_usuario))
    palabras = (p.strip(".,;:") for p in re.findall(r"[\w/.,%-]*\d[\w/.,%-]*", normal(pedido)))
    return [p for p in palabras if p and p not in escrito]


def con_pregunta_del_usuario(pedido, pregunta):
    """Para RRHH y Supply: el mensaje del usuario tal cual, y el pedido reformulado como ayuda.

    Casos reservados (H3.b): "y si me caso cuantos dias tengo?" llegó a RRHH reformulado como
    "¿Cuántos días de vacaciones corresponden a… que se casa?", y RRHH respondió sobre vacaciones.
    El coordinador puede completar lo implícito ("¿y los de 2026?" necesita la conversación), pero
    no imponer un tema: manda la pregunta del usuario. Es el mismo criterio que Supply ya usa con
    su agente SQL (con_pregunta_original). Marketing tiene su propio control (cifras_ajenas)."""
    if " ".join(pedido.split()).casefold() == " ".join(pregunta.split()).casefold():
        return pedido
    return (f"PREGUNTA DEL USUARIO, tal cual (puede traer partes para otras áreas y depender de la "
            f"conversación anterior):\n{pregunta.strip()}\n\n"
            f"TU PARTE, según el coordinador:\n{pedido.strip()}\n\n"
            "Resolvé tu parte. El coordinador solo completa lo que la pregunta deja implícito (el "
            "tema que se venía hablando, el año, la categoría). Si tu parte agrega un tema que la "
            "pregunta del usuario no menciona ni deja implícito, o la contradice, seguí la pregunta "
            "del usuario. No respondas las partes de otras áreas.")


def frase_segura(frase):
    """La frase del conector, o vacío si tiene algo que no le corresponde decir."""
    frase = " ".join(str(frase or "").split())
    if not frase or len(frase) > 220:
        return ""
    if TUTEO.search(frase) or PROMESA.search(frase) or GUARDADO.search(frase) or CONTACTO.search(frase):
        return ""
    return frase


class Flujo:
    def __init__(self, pregunta, historial, memoria, llm=None):
        self.pregunta = pregunta
        self.historial = historial or []
        self.memoria = memoria
        self.detalle = []
        self._llm = llm

    @property
    def llm(self):
        if self._llm is None:
            from common.config import crear_llm
            self._llm = crear_llm(esfuerzo="medium")
        return self._llm

    # 1. Reformular y enrutar -----------------------------------------------------------------
    def planificar(self):
        pieza = self.memoria.get("marketing") or {}
        contexto = (f"CONVERSACIÓN RECIENTE:\n{_texto_conversacion(self.historial)}\n\n" +
                    (f"PIEZA DE MARKETING EN CURSO ({pieza.get('estado')}; "
                     f"{json.dumps(pieza.get('metadatos') or {}, ensure_ascii=False)}):\n{pieza['pieza']}\n\n"
                     if pieza.get("pieza") else "") +
                    f"MENSAJE NUEVO DEL USUARIO:\n{self.pregunta}")
        ultimo_error = None
        for intento in range(2):
            texto = _llamar(self.llm, REFORMULAR, contexto, "reformular")
            try:
                plan = validar_plan(_json(texto))
                break
            except (ValueError, json.JSONDecodeError) as error:
                ultimo_error = error
                registrar("reintento", agente="supervisor", paso="reformular", intento=intento + 1,
                          motivo=str(error))
        else:
            raise ValueError(f"No se pudo interpretar el pedido: {ultimo_error}")
        self.detalle.append({"titulo": "Supervisor · pedidos para los especialistas",
                             "contenido": json.dumps(plan, ensure_ascii=False, indent=2)})
        return plan

    # 2. Ejecutar -------------------------------------------------------------------------------
    def _mensajes_de_la_pieza(self, tarea):
        """Mensajes del usuario que confirman datos de la pieza (para los controles de Marketing)."""
        anteriores = (self.memoria.get("marketing") or {}).get("mensajes", []) if tarea["sigue_pieza_anterior"] else []
        return anteriores + [self.pregunta]

    def ejecutar(self, tarea, categoria):
        area, pedido = tarea["area"], tarea["pedido"]
        opciones = {}
        mensajes_pieza = None
        if area == "Marketing":
            mensajes_pieza = self._mensajes_de_la_pieza(tarea)
            ajenas = cifras_ajenas(pedido, mensajes_pieza)
            if ajenas:
                # El pedido trae cifras que el usuario no escribió: se usa su mensaje tal cual.
                # Respaldo: los mensajes del usuario sobre esta pieza, en orden y tal cual.
                registrar("control_pedido", area=area, cifras=ajenas, pedido_descartado=pedido)
                self.detalle.append({"titulo": "Control del pedido para Marketing", "contenido":
                    f"El pedido reformulado traía datos que el usuario no escribió ({', '.join(ajenas)}): "
                    "se usaron sus mensajes tal cual."})
                pedido = "\n".join(mensajes_pieza)
            if tarea["usa_categoria_de_supply"]:
                if not categoria:
                    return {"respuesta": "No armé la pieza porque Supply Chain no confirmó la categoría.",
                            "estado": "error", "detalle": []}, pedido
                pedido += f"\nCategoría (dato confirmado por Supply Chain): {categoria}"
                mensajes_pieza = mensajes_pieza + [f"Categoría: {categoria}"]
            anterior = self.memoria.get("marketing") or {}
            seguir = tarea["sigue_pieza_anterior"] and anterior.get("pieza")
            opciones = {"modo": tarea["modo"], "quiere_guardar": pide_guardado(self.pregunta),
                        "datos_confirmados": "\n".join(mensajes_pieza),
                        "referencia_editorial": anterior.get("pieza") if seguir else None}
            # "Guardar sin cambios" solo si el mensaje no trae datos nuevos (cifras, fechas,
            # enlaces): en la prueba, "La vigencia es del 1 al 31… Guardalo" llegó como solo_guardar.
            datos_nuevos = re.search(r"\d|@|\b[\w-]+\.(?:com|ar|net|org|ly)\b", self.pregunta)
            if tarea["solo_guardar"] and seguir and opciones["quiere_guardar"] and not datos_nuevos:
                opciones.update(pieza_existente=anterior["pieza"],
                                metadatos_pieza=anterior.get("metadatos") or {})
        else:
            pedido = con_pregunta_del_usuario(pedido, self.pregunta)
        llamada = f"{HERRAMIENTA_DE[area]}"
        registrar("herramienta_entrada", nombre=llamada, argumentos={"pedido": pedido, **{
            k: v for k, v in opciones.items() if k in {"modo", "quiere_guardar"}},
            "solo_guardar": "pieza_existente" in opciones})
        registrar("delegacion_entrada", area=area, entrada=pedido, opciones=opciones)
        comienzo = time.perf_counter()
        try:
            resultado = delegar(area, pedido, **opciones)
            if (not isinstance(resultado, dict) or not isinstance(resultado.get("respuesta"), str)
                    or not isinstance(resultado.get("detalle"), list)):
                raise ValueError("El especialista no devolvió un resultado válido")
        except Exception as error:  # noqa: BLE001 - un especialista caído no corta el turno
            registrar("delegacion_error", area=area, **error_publico(error))
            resultado = {"respuesta": f"No pude completar la consulta de {area}.", "estado": "error",
                         "detalle": []}
        segundos = round(time.perf_counter() - comienzo, 4)
        registrar("delegacion_salida", area=area,
                  resultado={k: v for k, v in resultado.items() if k != "detalle"}, segundos=segundos)
        registrar("herramienta_salida", nombre=llamada, salida={"estado": resultado.get("estado")},
                  segundos=segundos)
        self.detalle += [{"titulo": f"Delegado a {area}", "contenido": pedido}, *resultado["detalle"],
                         {"titulo": f"Tiempo de {area}", "contenido": f"{segundos:.1f} s"}]
        if area == "Marketing" and tarea["modo"] == "pieza":
            # Los mensajes del usuario sobre la pieza se guardan aunque Marketing falle: en la
            # prueba, M3.a ("bases.com") falló y el dato no llegó a M3.b.
            previa = self.memoria.get("marketing") or {}
            nueva_pieza = resultado.get("pieza") if resultado.get("estado") not in {"error", "rechazado"} else None
            self.memoria["marketing"] = {
                "pieza": nueva_pieza or previa.get("pieza"),
                "estado": resultado.get("estado") if nueva_pieza or resultado.get("estado") == "guardado"
                else previa.get("estado"),
                "metadatos": (resultado.get("metadatos") if nueva_pieza else None) or previa.get("metadatos") or {},
                "mensajes": mensajes_pieza}
        return resultado, pedido

    # 3. Componer -------------------------------------------------------------------------------
    def conector(self, resultados):
        resumen = "\n\n".join(f"RESULTADO DE {area} (estado: {r.get('estado')}):\n{r['respuesta'][:900]}"
                              for area, r in resultados)
        try:
            frases = _json(_llamar(self.llm, CONECTOR,
                                   f"PEDIDO DEL USUARIO:\n{self.pregunta}\n\n{resumen}", "conector"))
        except Exception as error:  # noqa: BLE001 - sin conector, la respuesta sale igual
            registrar("control_conector", motivo="sin_frases", error=str(error)[:200])
            return "", ""
        apertura, cierre = frase_segura(frases.get("apertura")), frase_segura(frases.get("cierre"))
        descartadas = [f for f, segura in ((frases.get("apertura"), apertura), (frases.get("cierre"), cierre))
                       if f and not segura]
        if descartadas:
            registrar("control_conector", motivo="frase_descartada", frases=descartadas)
            self.detalle.append({"titulo": "Control de las frases del supervisor", "contenido":
                "No se mostraron porque traían cifras, contactos, tuteo, promesas o afirmaciones de "
                "guardado: " + json.dumps(descartadas, ensure_ascii=False)})
        return apertura, cierre

    def responder(self):
        plan = self.planificar()
        if plan["tipo"] == "fecha":
            registrar("herramienta_entrada", nombre="fecha_de_hoy", argumentos={})
            fecha = fecha_actual()
            registrar("herramienta_salida", nombre="fecha_de_hoy", salida={"fecha": fecha})
            return f"Hoy es {fecha}."
        if plan["tipo"] == "fuera_de_alcance":
            return FUERA_DE_ALCANCE
        if plan["tipo"] in {"conversacion", "aclaracion"}:
            return self._respuesta_propia(plan["respuesta"])
        resultados, categoria = [], None
        for tarea in plan["tareas"]:
            resultado, _ = self.ejecutar(tarea, categoria)
            resultados.append((tarea["area"], resultado))
            if tarea["area"] == "Supply Chain":
                categoria = ((resultado.get("compartible") or {}).get("Marketing") or {}).get("categoria") or categoria
        apertura, cierre = self.conector(resultados)
        bloques = [apertura] + [r["respuesta"].strip() for _, r in resultados] + [cierre]
        return "\n\n".join(b for b in bloques if b)

    def _respuesta_propia(self, texto):
        """Conversación o aclaración: la escribe el LLM, sin datos que no estén en la conversación."""
        conversacion = " ".join(m.get("contenido", "") for m in self.historial) + " " + self.pregunta
        nuevas = [n for n in re.findall(r"\d[\d.,]*", texto) if n.strip(".,") not in conversacion]
        if not texto or nuevas or re.search(r"@|https?://|www\.", texto):
            registrar("control_conversacion", motivo="datos_nuevos" if texto else "vacia", cifras=nuevas)
            return ("No tengo ese dato en lo que venimos conversando. Si querés, contame qué necesitás "
                    "y lo consulto con el área que corresponde.")
        return texto


def nueva_memoria(memoria):
    if isinstance(memoria, dict) and memoria.get("diseno") == "flujo":
        return memoria
    return {"diseno": "flujo", "turno": 0, "marketing": None}


def responder_flujo(pregunta, historial=None, memoria=None, llm=None):
    """Mismo contrato que agentes._responder: {"respuesta", "detalle", "memoria"}."""
    inicio = time.perf_counter()
    estado = nueva_memoria(json.loads(json.dumps(memoria, default=str)) if memoria else None)
    estado["turno"] += 1
    flujo = Flujo(pregunta, historial, estado, llm)
    if not isinstance(pregunta, str) or not pregunta.strip():
        registrar("terminacion", motivo="entrada_vacia")
        texto = "Escribí tu consulta de Hornero."
    else:
        try:
            texto = flujo.responder()
            registrar("terminacion", motivo="respuesta_final")
        except Exception as error:  # noqa: BLE001
            registrar("terminacion", motivo="excepcion", clase=type(error).__name__,
                      error=error_publico(error))
            texto = "No pude procesar el pedido en este momento. La conversación se conservó."
    flujo.detalle.append({"titulo": "Tiempo total de respuesta (Etapa 2)",
                          "contenido": f"{time.perf_counter() - inicio:.1f} s"})
    return {"respuesta": texto, "detalle": flujo.detalle, "memoria": estado}
