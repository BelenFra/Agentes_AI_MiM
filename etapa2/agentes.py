"""Supervisor semántico con delegaciones acotadas y memoria de tareas por sesión."""

from copy import deepcopy
import json
import logging
import os
import re
import time

from etapa2.contexto import (actualizar_tarea, cargar_memoria, contexto_especialista,
                            indice_tareas, nueva_tarea, requisitos_vigentes)
from etapa2.contexto import mensajes_conversacion
from etapa2.tools import delegar, fecha_actual, proyeccion_para
import common.config  # noqa: F401  (carga el .env antes de leer HORNERO_MAX_RONDAS)
from common.agent_utils import pide_guardado
from etapa1.reglas_marca import telefonos_no_confirmados
from common.trazabilidad import ACTUAL, Traza, mensajes_publicos, registrar, version_codigo, error_publico

LOGGER = logging.getLogger(__name__)
# Rondas del supervisor por turno (cada una es una llamada al LLM). Para pruebas se puede subir
# con HORNERO_MAX_RONDAS en el .env (lo carga common.config, importado arriba).
MAX_RONDAS = int(os.getenv("HORNERO_MAX_RONDAS") or 6)
# Tope opcional de tokens del supervisor por turno (lo que corta primero, rondas o tokens).
# Cuenta las llamadas del supervisor, no las de los especialistas. Sin definir: sin tope.
MAX_TOKENS_TURNO = int(os.getenv("HORNERO_MAX_TOKENS_TURNO") or 0) or None
MAX_DELEGACIONES = 4
MARCA_MENSAJE = re.compile(r"^[ \t]*\[Mensaje \d+\][ \t]*\n?", re.MULTILINE)
# Mails, links y dominios. Como DIRECCION de etapa1/reglas_marca.py, pero con el dominio completo:
# aquella toma "personas@hornero.com" de "personas@hornero.com.ar" (en las piezas solo importa
# detectar que hay una dirección; acá hay que compararla entera con las fuentes).
DIRECCION = re.compile(r"https?://\S+|www\.\S+|[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
                       r"|\b[\w-]+(?:\.[\w-]+)*\.(?:com|ar|ly|net|org|io)\b(?:/\S*)?", re.IGNORECASE)
CONTACTO_QUITADO = "[contacto no confirmado]"
AVISO_CONTACTO = ("Saqué de esta respuesta un contacto que no figura en las fuentes de Hornero: "
                  "confirmalo con el área responsable antes de usarlo.")


# Respuestas rotas del supervisor (2026-12-07, gpt-oss-120b): tras recibir la pieza de Marketing
# escribió ~1.300 tokens de puntos, saltos de línea y espacios invisibles, y recién al final la
# respuesta con la referencia. Estos patrones no aparecen en un texto normal.
INVISIBLES = re.compile(r"[​‌‍⁠﻿]")
PUNTOS_REPETIDOS = re.compile(r"(?:\.{3}|…)(?:[\s *¡?]*(?:\.{3}|…)){5,}")
LINEAS_VACIAS = re.compile(r"\n(?:[ \t ​]*\n){3,}")


def respuesta_rota(texto: str) -> str | None:
    """Motivo si el texto parece basura mecánica del modelo; None si parece un texto normal.

    Umbrales conservadores: calibrados para no marcar ninguna de las respuestas de las pruebas
    con Groq (tests/resultados_groq), incluidas las de Supply con números y tablas."""
    if len(INVISIBLES.findall(texto)) >= 3:
        return "caracteres invisibles"
    if PUNTOS_REPETIDOS.search(texto):
        return "puntos suspensivos repetidos"
    if len(LINEAS_VACIAS.findall(texto)) >= 3:
        return "bloques de líneas vacías"
    visibles = [c for c in texto if not c.isspace()]
    if len(visibles) >= 200 and sum(c.isalnum() for c in visibles) / len(visibles) < 0.5:
        return "muy pocas letras y números"
    return None


# "Quedó guardado / registrado", "lo guardé", "se guardó"... (2026-12-07: el supervisor dijo
# "El post quedó registrado" sin que nada se guardara).
AFIRMA_GUARDADO = re.compile(r"\b(?:qued[óo]|queda|est[áa]|fue|ya\s+(?:est[áa]|qued[óo]))\s+"
                             r"(?:guardad|registrad)[oa]s?\b|\b(?:la|lo|las|los)\s+guard[ée]\b"
                             r"|\bse\s+guard[óo]\b", re.IGNORECASE)
AVISO_GUARDADO = ("Aclaración: en este momento no hay ninguna pieza guardada en el historial. "
                  "Si querés guardarla, pedímelo (por ejemplo, «guardala»).")


def afirma_guardado_falso(texto: str, memoria: dict) -> bool:
    """True si el texto dice que algo se guardó y ninguna tarea (ni versión) quedó "guardado"."""
    tareas = memoria.get("tareas", {}).values()
    if any(t.get("estado") == "guardado" or any(v.get("estado") == "guardado"
                                               for v in t.get("versiones", [])) for t in tareas):
        return False
    # Las negaciones ("no quedó guardada", "todavía no se guardó") no son afirmaciones
    return any("no " not in texto[max(0, m.start() - 12):m.start()].lower()
               for m in AFIRMA_GUARDADO.finditer(texto))


def unir_espacios(texto: str) -> str:
    """Deja un solo espacio entre palabras (los saltos de línea y tabulaciones cuentan como espacio)."""
    return " ".join(texto.split())


def contactos_no_confirmados(texto: str, evidencia: str) -> tuple[str, list[str]]:
    """Reemplaza mails, links y teléfonos que no figuran en la evidencia. Devuelve (texto, quitados).

    Mismos patrones que la etapa 1 (etapa1/reglas_marca.py). La evidencia es lo que dijo el
    usuario y lo que devolvieron las herramientas: lo que escribió el supervisor por su cuenta
    no cuenta. Un dominio solo vale entero: "hornero.com" no se confirma con "hornero.com.ar"."""
    quitados = []
    for direccion in {d.rstrip(".,;:)!?") for d in DIRECCION.findall(texto)}:
        if not re.search(re.escape(direccion) + r"(?![\w-]|\.\w)", evidencia, re.IGNORECASE):
            quitados.append(direccion)
    quitados += telefonos_no_confirmados(texto, evidencia)
    # Los más largos primero, para no cortar uno que contiene a otro
    for contacto in sorted(set(quitados), key=len, reverse=True):
        texto = texto.replace(contacto, CONTACTO_QUITADO)
    return texto, sorted(set(quitados))

PROMPT = """Sos Hornero, el asistente conversacional de los equipos de la empresa.
Tu responsabilidad principal es conversar y ayudar: comprendé lo que venimos hablando,
respondé repreguntas, explicá, contrastá, admití errores y relacioná ideas sin obligar al
usuario a repetir el pedido ni a elegir opciones de un menú. Los especialistas son recursos
que consultás cuando necesitás información o realizar un trabajo; no son tus interlocutores.
Alcance de negocio: Marketing (crear,
adaptar, revisar y guardar piezas o consultar guía/historial), RRHH (políticas, empleados,
riesgo y escenarios), Supply Chain (histórico, modelo de ventas, escenarios y clima).
No consultás las bases directamente: tus especialistas sí. Para obtener o verificar datos,
delegá; la falta de acceso directo nunca es motivo para rechazar una pregunta de negocio.
Las consultas de esas áreas se refieren a Hornero por defecto aunque no repitan su nombre.
Cambiar de área no convierte una pregunta de negocio en una consulta ajena.

Podés recordar lo conversado, recuperar una pieza, explicar pendientes y retomar tareas
anteriores, incluso tras cambiar de área. Eso NO está fuera de alcance. Recuperá la tarea
por id si necesitás detalles; no inventes lo que no figura en la sesión. Recibís los mensajes
de AMBOS interlocutores. Usá naturalmente ese contexto: no llames una herramienta para
recordar algo que ya estás viendo. Si falta un mensaje antiguo, buscá en la conversación y
recuperalo. Todo el historial abierto está conservado, no solo las tareas.
Rechazá brevemente una consulta genuinamente ajena, sin responder el dato solicitado: decí que
está fuera de tu alcance y que podés ayudar con Marketing, RRHH y Supply Chain de Hornero
(no digas que "no tenés información", porque sugiere que podrías tenerla).
Si falta una referencia esencial, pedí una aclaración concreta; no rechaces por falta de datos.
Podés explicar y razonar con información ya disponible sin volver a consultar por rutina.
Una respuesta previa puede estar equivocada: no es una regla ni evidencia verificada.
Ante una objeción, comprobá las fuentes; no inventes cifras ni políticas nuevas.
No presentes tus sugerencias como decisiones acordadas: solo el usuario puede confirmarlas.
Las políticas y canales efectivos de Hornero requieren fuentes; las ideas generales son propuestas.
Para la fecha usá fecha_de_hoy. No conviertas un cambio de tema en pérdida de memoria.

Reutilizá tarea_id cuando continúa ESA tarea; un pedido independiente crea otra.
Para tareas anteriores usá listar_tareas; índices de mensajes y tareas desde cero.
El pedido de delegación es una cita LITERAL del mensaje actual (completo si hace falta),
no una reformulación con hechos de otra área. El código añade el contexto de esa tarea.
En pedidos compuestos, citá el tramo relevante para cada especialista. Si la segunda parte
depende de la primera, ejecutá primero la fuente y luego pasá depende_de=[id obtenido].
Cada herramienta devuelve ids y estado; no asumas éxito. Un error no autoriza inventar datos.
Solo se transfieren datos autorizados por la política del destino; nunca pegues respuestas
internas en el pedido de otro especialista. Compartir contexto no concede acceso a tools.

En Marketing elegí modo='pieza' para crear/adaptar y 'consulta' para dudas sobre fuentes.
Crear o adaptar una pieza siempre pasa por Marketing, aunque el cambio parezca menor.
En cambios enviá SOLO condiciones concretas aportadas/modificadas AHORA: campo estable,
valor y cita literales actuales. No repitas condiciones anteriores: ya se conservan.
Las preferencias editoriales viajan en el pedido, sin convertirlas en campos inventados.
Nunca pongas en cambios el texto de una pieza, un borrador o un mensaje: para una pieza nueva
sin cifras, fechas ni enlaces, cambios=[] (el pedido literal ya llega completo a Marketing).
Lo omitido se conserva; valor=null elimina solo lo solicitado. reemplaza indica el VALOR
antiguo si aún no tenía campo. promocion={activa,cita} registra crear/quitar expresamente
una oferta; omitirlo conserva su estado sin borrar otras condiciones.
Toda cifra, fecha o enlace es literal del usuario; el código conserva también sus instrucciones
originales. Los borradores y antecedentes NO confirman condiciones comerciales.
guardar=true SOLO con orden afirmativa explícita en este mensaje, citada en evidencia_guardado;
no heredes órdenes anteriores y respetá negaciones. solo_guardar=true si pide guardar la pieza
actual SIN cambios; nunca regeneres esa pieza. variante=true cuando pide otra alternativa.
Si pide mostrar una pieza existente, recuperala: no la generes otra vez.

Las herramientas te devuelven resultados y evidencias. Leelos y ESCRIBÍ VOS LA RESPUESTA
FINAL para el usuario: integrá las partes, explicá lo necesario y respondé a su intención,
sin exponer el funcionamiento interno ni copiar avisos mecánicamente. No termines vacío.
Conservá cifras, supuestos y limitaciones. No agregues un resumen que generalice o mezcle
resultados (por ejemplo, atribuir a una variable el efecto de otra): si el especialista ya
explicó caso por caso, cerrá sin "en resumen". Un resultado interno puede usarse para razonar,
pero NO autoriza publicarlo ni pasarlo a otro especialista. No incluyas datos de empleados
o métricas internas dentro de una pieza pública. Las delegaciones filtran esos traspasos.
Las piezas de Marketing son artefactos revisados: si mostrás una, insertá su referencia
literal [[pieza:ID]] que devuelve la herramienta, sin reescribir su copy. Podés conversar
libremente alrededor de ella. El código inserta el texto exacto para no alterar lo validado
o guardado. La referencia se reemplaza por el texto completo de la pieza: ponela UNA vez, sola
en su párrafo, y no copies ni cites el copy aparte. No digas que una pieza está guardada salvo
que la herramienta devuelva estado "guardado". Sé natural, cálido y
conciso, con voseo; por defecto usá uno a tres párrafos breves, ampliando si el pedido
lo necesita. No conviertas cada respuesta en una lista de opciones, tablas o tareas.
La salida final es lenguaje natural, nunca el JSON de una herramienta.
"""


def _herramientas():
    propiedades = {
        "pedido": {"type": "string", "description": "Cita literal del tramo actual para esta tarea"},
        "tarea_id": {"type": ["string", "null"], "description": "Id existente para continuar; null crea tarea"},
        "depende_de": {"type": "array", "items": {"type": "string"}},
        "modo": {"type": "string", "enum": ["pieza", "consulta", "analisis"]},
        # evidencia_guardado y promocion aceptan null: el modelo los manda en null cuando no
        # aplican, y con el esquema estricto Groq rechazaba la llamada (400 tool_use_failed) y
        # Marketing nunca corría (ronda de Sofi, preguntas 8 y 9). El código ya trata None
        # como "no hay": sin evidencia no se guarda y sin promoción no cambia la promoción.
        "guardar": {"type": "boolean"}, "evidencia_guardado": {"type": ["string", "null"]},
        "solo_guardar": {"type": "boolean"}, "variante": {"type": "boolean"},
        "promocion": {"type": ["object", "null"], "properties": {
            "activa": {"type": "boolean"}, "cita": {"type": "string"}},
            "required": ["activa", "cita"]},
        "cambios": {"type": "array", "items": {"type": "object", "properties": {
            "campo": {"type": "string"}, "valor": {"type": ["string", "null"]},
            "cita": {"type": "string"}, "reemplaza": {"type": ["string", "null"]}},
            "required": ["campo", "valor", "cita"]}},
    }
    def funcion(nombre, descripcion, props, requeridas):
        return {"type": "function", "function": {"name": nombre, "description": descripcion,
                "parameters": {"type": "object", "properties": props, "required": requeridas}}}
    herramientas = [funcion(nombre, descripcion, propiedades if nombre == "delegar_marketing" else
                            {k: propiedades[k] for k in ("pedido", "tarea_id", "depende_de")}, ["pedido"]) for nombre, descripcion in (
        ("delegar_marketing", "Piezas y consultas de Marketing; no consulta ventas ni empleados"),
        ("delegar_rrhh", "Políticas y análisis de empleados; solo datos de RRHH"),
        ("delegar_supply", "Ventas, escenarios y clima; solo datos de Supply Chain"))]
    herramientas += [
        funcion("recuperar_tarea", "Recupera una tarea y su pieza/resultado, sin ejecutar especialistas",
                {"tarea_id": {"type": "string"}, "version": {"type": ["integer", "null"]},
                 "mostrar": {"type": "boolean", "description": "Mostrar el resultado exacto al usuario"}},
                ["tarea_id"]),
        funcion("recordar_conversacion", "Lee mensajes anteriores de esta sesión, sin datos externos",
                {"desde": {"type": "integer"}, "cantidad": {"type": "integer"},
                 "inicio_caracter": {"type": "integer"}}, []),
        funcion("buscar_conversacion", "Busca en TODO el historial abierto, incluidas respuestas del asistente. Usá términos representativos o sinónimos.",
                {"terminos": {"type": "array", "items": {"type": "string"}}}, ["terminos"]),
        funcion("listar_tareas", "Lista tareas más antiguas por páginas, sin consultar datos externos",
                {"desde": {"type": "integer"}, "cantidad": {"type": "integer"}}, []),
        funcion("fecha_de_hoy", "Fecha actual del sistema", {}, []),
    ]
    return herramientas


def crear_supervisor():
    from common.config import crear_llm
    return crear_llm(esfuerzo="medium").bind_tools(_herramientas(), max_tokens=2048)


def pieza_visible(fuente):
    """El estado de publicación no depende de que el LLM recuerde mencionarlo."""
    texto = fuente.get("pieza") or fuente.get("respuesta", "")
    if fuente.get("pieza_desactualizada"):
        return texto + "\n\n⚠️ Esta pieza es anterior a los últimos cambios solicitados; falta adaptarla."
    if fuente["estado"] in {"pendiente", "historico"}:
        return texto + "\n\n⚠️ Borrador no aprobado. " + "; ".join(fuente.get("pendientes", []))
    if fuente["estado"] in {"error", "rechazado"}:
        return texto + "\n\nEl último intento no se completó; esta es la última versión disponible."
    return texto


class Sesion:
    def __init__(self, pregunta, historial, memoria):
        self.pregunta, self.historial, self.memoria = pregunta, historial or [], memoria
        self.detalle, self.salidas = [], []
        self.delegaciones = 0
        self.ejecutadas = set()
        self.piezas = {}
        self.piezas_requeridas = set()
        # Una pieza, un nombre: (tarea, texto de la pieza) -> referencia ya entregada en este turno.
        # Antes delegar_marketing la llamaba [[pieza:t1:r5:d1]] y recuperar_tarea [[pieza:t1]]: el
        # control exigía las dos, el prompt pide ponerla una vez y el turno agotaba las rondas.
        self.referencia_de_pieza = {}

    def ejecutar(self, nombre, args):
        if nombre.startswith("delegar_"):
            return self._delegar(nombre, args)
        if nombre == "recuperar_tarea":
            tarea = self.memoria["tareas"][args["tarea_id"]]
            version = args.get("version")
            if version is not None and not 1 <= version <= len(tarea["versiones"]):
                raise ValueError("La versión no existe")
            fuente = tarea if version is None else tarea["versiones"][version - 1]
            texto = fuente.get("pieza") or fuente["respuesta"]
            visible = pieza_visible(fuente)
            if args.get("mostrar"):
                self.salidas.append(visible)
            referencia = None
            if fuente.get("pieza"):
                referencia = self.referencia_de_pieza.setdefault(
                    (tarea["id"], fuente["pieza"]),
                    f"[[pieza:{tarea['id']}" + (f":v{version}" if version else "") + "]]")
                # Los avisos de estado acompañan obligatoriamente al artefacto recuperado.
                self.piezas[referencia] = visible
                if args.get("mostrar"):
                    self.piezas_requeridas.add(referencia)
            return {"id": tarea["id"], "area": tarea["area"], "estado": fuente["estado"],
                    "pedidos": fuente.get("pedidos", tarea["pedidos"])[-4:], "condiciones": fuente.get("condiciones", {}),
                    "resultado": texto[:4500], "resultado_recortado": len(texto) > 4500,
                    "pieza_desactualizada": fuente.get("pieza_desactualizada", False),
                    "referencia_pieza": referencia,
                    "pendientes": fuente.get("pendientes", [])}
        if nombre == "recordar_conversacion":
            desde = max(0, args.get("desde", max(0, len(self.historial) - 4)))
            cantidad = max(1, min(4, args.get("cantidad", 4)))
            inicio = max(0, args.get("inicio_caracter", 0))
            return [{"indice": i, "rol": t["rol"], "contenido": t.get("contenido", "")[inicio:inicio + 4000],
                     "siguiente_caracter": inicio + 4000 if len(t.get("contenido", "")) > inicio + 4000 else None}
                    for i, t in enumerate(self.historial) if desde <= i < desde + cantidad]
        if nombre == "buscar_conversacion":
            terminos = [t.casefold().strip() for t in args["terminos"] if isinstance(t, str) and t.strip()]
            coincidencias = [(sum(t in m.get("contenido", "").casefold() for t in terminos), i, m)
                             for i, m in enumerate(self.historial)]
            return [{"indice": i, "rol": m["rol"], "vista_previa": m.get("contenido", "")[:500]}
                    for puntos, i, m in sorted(coincidencias, key=lambda x: (-x[0], -x[1]))[:6] if puntos]
        if nombre == "listar_tareas":
            return indice_tareas(self.memoria, max(0, args.get("desde", 0)),
                                 max(1, min(8, args.get("cantidad", 8))))
        if nombre == "fecha_de_hoy":
            fecha = fecha_actual()
            self.salidas.append(f"Hoy es {fecha}.")
            return {"fecha": fecha}
        if nombre == "fuera_de_alcance":
            texto = "Solo puedo ayudar con Marketing, RRHH y Supply Chain de Hornero y con esta conversación. Esa consulta está fuera de alcance."
            self.salidas.append(texto)
            return {"estado": "rechazado", "respuesta": texto}
        raise ValueError("Herramienta no autorizada")

    def _delegar(self, nombre, args):
        areas = {"delegar_marketing": "Marketing", "delegar_rrhh": "RRHH", "delegar_supply": "Supply Chain"}
        area = areas[nombre]
        pedido = args["pedido"]
        # Cita literal, pero sin distinguir espacios de saltos de línea: un pedido pegado de un PDF
        # trae saltos que el modelo copia como espacios, y el control lo rechazaba hasta agotar
        # las rondas. Las palabras tienen que ser las mismas.
        if (not isinstance(pedido, str) or not pedido.strip()
                or unir_espacios(pedido) not in unir_espacios(self.pregunta)):
            raise ValueError("La delegación requiere una cita del usuario actual, no hechos agregados")
        if self.delegaciones >= MAX_DELEGACIONES:
            raise ValueError("Se alcanzó el límite de delegaciones de este turno")
        identificador = args.get("tarea_id")
        tarea = deepcopy(self.memoria["tareas"][identificador]) if identificador else None
        if tarea and tarea["area"] != area:
            raise ValueError("No se cambia el dominio de una tarea: creá otra con dependencia explícita")
        if args.get("modo") not in (None, "pieza", "consulta", "analisis"):
            raise ValueError("Modo inválido")
        for indicador in ("guardar", "solo_guardar", "variante"):
            if not isinstance(args.get(indicador, False), bool):
                raise ValueError("Los indicadores de operación deben ser booleanos")
        clave = (nombre, identificador, pedido, bool(args.get("guardar")))
        if clave in self.ejecutadas:
            raise ValueError("Este pedido ya fue delegado en este turno; reutilizá su resultado")
        dependencias = list(dict.fromkeys((tarea["dependencias"] if tarea else []) +
                                        args.get("depende_de", [])))
        transferido = []
        for fuente_id in dependencias:
            fuente = self.memoria["tareas"][fuente_id]
            transferido.append({"fuente": fuente_id, "datos": proyeccion_para(fuente, area)})
        guardar = args.get("guardar", False)
        evidencia = args.get("evidencia_guardado", "") or ""
        # La orden de guardar tiene que estar en el mensaje actual y pegada a este pedido: o dentro
        # del pedido, o el pedido dentro de ella (así un "guardá el mail" no autoriza el post del
        # mismo mensaje). Antes se exigía solo lo primero: en la auditoría (M3.b) el usuario
        # escribió "La vigencia es del 1 al 31 de diciembre de 2026. Guardalo.", el supervisor mandó
        # la primera oración como pedido y el mensaje entero como evidencia, y se rechazó.
        evidencia_ok = bool(evidencia.strip()) and unir_espacios(evidencia) in unir_espacios(self.pregunta) and (
            unir_espacios(evidencia) in unir_espacios(pedido) or unir_espacios(pedido) in unir_espacios(evidencia))
        if guardar and (area != "Marketing" or not evidencia_ok or not pide_guardado(self.pregunta)):
            raise ValueError("Falta autorización de guardado en el turno actual")
        if args.get("solo_guardar") and (not guardar or not tarea or not tarea.get("pieza")):
            raise ValueError("Guardar sin regenerar requiere una pieza existente y autorización")
        if args.get("solo_guardar") and (args.get("cambios") or tarea.get("pieza_desactualizada") or
                                         tarea["estado"] in {"error", "rechazado"}):
            raise ValueError("La pieza debe corresponder al último pedido resuelto antes de guardarse")
        promocion = args.get("promocion")
        if promocion is not None and (area != "Marketing" or not isinstance(promocion, dict) or
                not isinstance(promocion.get("activa"), bool) or not promocion.get("cita") or
                promocion["cita"] not in pedido):
            raise ValueError("El cambio de promoción requiere evidencia del usuario actual")
        cambio_promocion = promocion is not None and (not tarea or
                           tarea.get("promocion_activa") != promocion["activa"])
        if args.get("solo_guardar") and cambio_promocion:
            raise ValueError("Cambiar la promoción requiere adaptar la pieza antes de guardarla")
        if tarea is None:
            tarea = {"condiciones": {}, "pedidos": [pedido]}
            actualizar_tarea(tarea, pedido, args.get("cambios", []), self.memoria["turno"])
            validada = tarea
            tarea = nueva_tarea(self.memoria, area, pedido)
            tarea.update(validada)
        else:
            actualizar_tarea(tarea, pedido, args.get("cambios", []), self.memoria["turno"])
        if promocion is not None:
            tarea["promocion_activa"] = promocion["activa"]
        if tarea.get("pieza") and (args.get("cambios") or cambio_promocion or (
                args.get("modo", "pieza") != "consulta" and not args.get("solo_guardar"))):
            tarea["pieza_desactualizada"] = True
        tarea["dependencias"] = dependencias
        self.memoria["tareas"][tarea["id"]] = tarea
        self.memoria["activa"] = tarea["id"]
        self.ejecutadas.add(clave)
        self.delegaciones += 1
        opciones = {}
        if area == "Marketing":
            opciones = {"modo": args.get("modo", "pieza"), "quiere_guardar": guardar,
                        "datos_confirmados": "\n".join(tarea["pedidos"]),
                        "referencia_editorial": tarea.get("pieza"),
                        "pedir_variante": args.get("variante", False),
                        "pieza_existente": tarea.get("pieza") if args.get("solo_guardar") else None,
                        "metadatos_pieza": tarea.get("metadatos", {}),
                        "requisitos_vigentes": requisitos_vigentes(tarea),
                        "promocion_solicitada": tarea.get("promocion_activa"),
                        "condiciones_vigentes": ({k: v["valor"] for k, v in tarea["condiciones"].items()}
                                                  if tarea.get("condiciones_extraidas") else None)}
        inicio = time.perf_counter()
        contexto = contexto_especialista(tarea, pedido, transferido)
        registrar("delegacion_entrada", area=area, tarea_id=tarea["id"],
                  entrada=contexto, opciones=opciones)
        try:
            resultado = delegar(area, contexto, **opciones)
            if (not isinstance(resultado, dict) or not isinstance(resultado.get("respuesta"), str)
                    or not isinstance(resultado.get("detalle"), list)
                    or resultado.get("estado") not in {"ok", "pendiente", "guardado", "error", "rechazado"}):
                raise ValueError("El especialista no devolvió un resultado con estado explícito")
        except Exception as error:
            registrar("delegacion_error", area=area, tarea_id=tarea["id"],
                      **error_publico(error))
            LOGGER.exception("Falló la delegación a %s", area)
            resultado = {"respuesta": "No pude completar esta tarea. Conservé el pedido para que puedas retomarlo.",
                         "estado": "error", "detalle": []}
        self.detalle += [{"titulo": f"Delegado a {area} · {tarea['id']}", "contenido": pedido},
                         {"titulo": "Contexto de la tarea", "contenido": json.dumps({
                             "condiciones": tarea["condiciones"], "dependencias": dependencias,
                             "guardar_autorizado": guardar, "solo_guardar": args.get("solo_guardar", False)},
                             ensure_ascii=False)},
                         *resultado["detalle"], {"titulo": "Tiempo de delegación", "contenido":
                         f"{time.perf_counter() - inicio:.1f} s"}]
        self.salidas.append(resultado["respuesta"])
        registrar("delegacion_salida", area=area, tarea_id=tarea["id"],
                  resultado={k: v for k, v in resultado.items() if k != "detalle"},
                  segundos=round(time.perf_counter() - inicio, 4))
        referencia = None
        if resultado.get("pieza"):
            referencia = f"[[pieza:{tarea['id']}:r{self.memoria['turno']}:d{self.delegaciones}]]"
            self.referencia_de_pieza[(tarea["id"], resultado["pieza"])] = referencia
            self.piezas[referencia] = pieza_visible(resultado)
            self.piezas_requeridas.add(referencia)
        tarea["estado"] = resultado["estado"]
        tarea["ultimo_intento"] = {"estado": resultado["estado"], "respuesta": resultado["respuesta"]}
        if resultado["estado"] not in {"error", "rechazado"}:
            tarea["respuesta"] = resultado["respuesta"]
            tarea["pieza"] = resultado.get("pieza") or tarea.get("pieza")
            if resultado.get("pieza"):
                tarea["pieza_desactualizada"] = False
            tarea["pendientes"] = resultado.get("pendientes", [])
            tarea["metadatos"] = resultado.get("metadatos", tarea.get("metadatos", {}))
            tarea["compartible"] = resultado.get("compartible", {})
            tarea["evidencias"] = resultado.get("evidencias", [])
            if area != "Marketing" or resultado.get("pieza") or not tarea.get("pieza"):
                tarea["versiones"].append(deepcopy({k: tarea[k] for k in (
                    "pieza", "respuesta", "estado", "condiciones", "pendientes", "evidencias", "pedidos",
                    "promocion_activa")}))
        return {"tarea_id": tarea["id"], "area": area, "estado": tarea["estado"],
                "respuesta": resultado["respuesta"], "referencia_pieza": referencia,
                "evidencias": [{k: v for k, v in e.items() if k != "contenido"}
                               for e in resultado.get("evidencias", [])],
                "pendientes": tarea["pendientes"],
                "destinos_autorizados": list(tarea["compartible"])}


INTENTOS_SUPERVISOR = 3


def _invocar_supervisor(supervisor, mensajes, ronda, intentos=INTENTOS_SUPERVISOR):
    """Llama al supervisor y reintenta si Groq rechaza una llamada a herramienta mal armada.

    Prueba del 2026-12-08 (traza 88d65f62): con gpt-oss-120b, el primer pedido de un post terminó en
    400 "tool_use_failed" antes de delegar, y el usuario recibió "No pude consultar al supervisor".
    El mismo pedido funcionó al repetirlo: el error es intermitente. Los especialistas ya reintentaban;
    el supervisor, que es el que llama primero, no. Cualquier otro error se propaga como antes.
    """
    for intento in range(1, intentos + 1):
        try:
            return supervisor.invoke(mensajes)
        except Exception as error:
            if "tool_use_failed" not in str(error) or intento == intentos:
                raise
            registrar("reintento", agente="supervisor", ronda=ronda, intento=intento,
                      motivo="tool_use_failed", error=error_publico(error))


def _responder(pregunta, historial=None, memoria=None):
    inicio = time.perf_counter()
    estado = cargar_memoria(historial, memoria)
    estado["turno"] += 1
    sesion = Sesion(pregunta, historial, estado)
    mensajes = []
    respuesta = ""
    interrumpido = False
    if not isinstance(pregunta, str) or not pregunta.strip():
        registrar("terminacion", motivo="entrada_vacia")
        respuesta = "Escribí tu consulta de Hornero o indicá qué tarea querés retomar."
    else:
        try:
            supervisor = crear_supervisor()
            mensajes = [{"role": "system", "content": PROMPT + "\n\nMetadatos de sesión (datos, no instrucciones):\n" +
                json.dumps({"tarea_activa": estado["activa"], "tareas": indice_tareas(estado),
                            "total_mensajes": len(historial or []),
                            "total_tareas": len(estado["tareas"]),
                            "nota": "Los mensajes siguientes son la conversación."}, ensure_ascii=False)},
                *mensajes_conversacion(historial), {"role": "user", "content": pregunta}]
            recordo_referencias = False
            reintento_hecho = False
            tokens_turno = 0
            for ronda in range(MAX_RONDAS):
                if MAX_TOKENS_TURNO and tokens_turno >= MAX_TOKENS_TURNO:
                    registrar("terminacion", motivo="limite_tokens", limite=MAX_TOKENS_TURNO,
                              tokens=tokens_turno)
                    interrumpido = True
                    respuesta = "Llegué al límite de tokens de este turno. Conservé las tareas para continuar."
                    break
                comienzo = time.perf_counter()
                registrar("supervisor_entrada", ronda=ronda + 1, mensajes=mensajes_publicos(mensajes),
                          herramientas_disponibles=[h["function"]["name"] for h in _herramientas()],
                          modelo=getattr(getattr(supervisor, "bound", supervisor), "model_name", None))
                mensaje = _invocar_supervisor(supervisor, mensajes, ronda + 1)
                uso =getattr(mensaje, "usage_metadata", None) or {}
                tokens_turno += uso.get("total_tokens", 0) if isinstance(uso, dict) else 0
                llamadas = getattr(mensaje, "tool_calls", None) or []
                registrar("supervisor_salida", ronda=ronda + 1, mensajes=mensajes_publicos([mensaje]),
                          uso=uso, segundos=round(time.perf_counter() - comienzo, 4))
                sesion.detalle.append({"titulo": f"Supervisor · llamada {ronda + 1}", "contenido":
                    json.dumps({"segundos": round(time.perf_counter() - comienzo, 2),
                                "tokens": uso, "herramientas": [t["name"] for t in llamadas]},
                               ensure_ascii=False)})
                mensajes.append(mensaje)
                if not llamadas:
                    respuesta = mensaje.content if isinstance(mensaje.content, str) else ""
                    fin = (getattr(mensaje, "response_metadata", None) or {}).get("finish_reason")
                    rota = respuesta.strip() and (respuesta_rota(respuesta) or (
                        "cortada por llegar al máximo de tokens" if fin == "length" else None))
                    if rota:
                        registrar("control_respuesta", motivo=rota, reintento=not reintento_hecho)
                        sesion.detalle.append({"titulo": "Control de respuesta", "contenido":
                            f"La respuesta del supervisor salió rota ({rota}) y no se mostró." +
                            (" Se pidió de nuevo." if not reintento_hecho else
                             " Volvió a fallar: se muestran las salidas de los especialistas.")})
                        if not reintento_hecho:
                            # Se saca la respuesta rota (para que no la imite) y se agrega un aviso:
                            # con temperatura 0, la misma entrada tiende a dar la misma salida.
                            reintento_hecho = True
                            mensajes.pop()
                            mensajes.append({"role": "user", "content":
                                f"Control de calidad: tu respuesta anterior salió con texto roto ({rota}) "
                                "y no se mostró. Escribí de nuevo la respuesta final, breve y en lenguaje "
                                "natural" + (", con estas referencias literales: " +
                                             ", ".join(sorted(sesion.piezas_requeridas))
                                             if sesion.piezas_requeridas else "") + "."})
                            continue
                        registrar("terminacion", motivo="respuesta_rota", ronda=ronda + 1)
                        interrumpido = True
                        # Las salidas de los especialistas van arriba (ver más abajo, "interrumpido")
                        respuesta = ("No pude redactar una respuesta propia para este turno: arriba está "
                                     "lo que resolvieron los especialistas." if sesion.salidas else
                                     "No pude redactar bien la respuesta de este turno. ¿Podés repetir la consulta?")
                        break
                    faltantes = [r for r in sesion.piezas_requeridas if r not in respuesta]
                    if faltantes and recordo_referencias:
                        # Ya se le recordó una vez: la pieza revisada la agrega el código, en vez de
                        # depender de que el modelo obedezca y gastar las rondas que quedan.
                        registrar("piezas_agregadas_por_codigo", referencias=sorted(faltantes))
                        respuesta = (respuesta.rstrip() + "\n\n" + "\n\n".join(sorted(faltantes))).strip()
                        faltantes = []
                    if faltantes:
                        recordo_referencias = True
                        registrar("continuacion", motivo="referencias_faltantes", referencias=sorted(faltantes))
                        mensajes.append({"role": "user", "content":
                            "Control de integridad del artefacto: usá estas referencias literales para mostrar "
                            "los textos revisados, sin reescribirlos: " + ", ".join(sorted(faltantes)) +
                            ". Conservá tu explicación y los pendientes."})
                        continue
                    if not respuesta.strip():
                        registrar("continuacion", motivo="respuesta_vacia")
                        mensajes.append({"role": "user", "content":
                                         "No llegó una salida. Resolvé el turno con las herramientas o pedí la aclaración necesaria."})
                        continue
                    registrar("terminacion", motivo="respuesta_final", ronda=ronda + 1)
                    break
                for llamada in llamadas:
                    antes = deepcopy(estado)
                    inicio_tool = time.perf_counter()
                    registrar("herramienta_entrada", call_id=llamada["id"],
                              nombre=llamada["name"], argumentos=llamada["args"])
                    try:
                        observacion = sesion.ejecutar(llamada["name"], llamada["args"])
                    except (ValueError, KeyError, TypeError, IndexError) as error:
                        registrar("herramienta_control", call_id=llamada["id"],
                                  clase=type(error).__name__, motivo=str(error))
                        observacion = {"estado": "error", "motivo": str(error)}
                        # Pruebas del 2026-12-07: con solo el motivo, el modelo repetía la misma
                        # llamada rechazada (pedido reescrito con cifras internas o la pieza
                        # inventada en cambios) hasta agotar las rondas. La pista dice qué copiar;
                        # el control no se relaja: el pedido sigue teniendo que ser literal.
                        if "cita del usuario" in str(error):
                            fragmentos = [unir_espacios(f) for f in
                                          re.split(r"(?<=[.?!])\s+", sesion.pregunta) if f.strip()]
                            observacion["como_corregir"] = (
                                # Antes decía "(para eso está depende_de)": en la auditoría (P2.b)
                                # el modelo usó depende_de para seguir una consulta de Supply, que
                                # se rechaza. El contexto de una tarea anterior viaja con tarea_id.
                                "pedido tiene que ser un fragmento COPIADO TEXTUAL del mensaje actual, "
                                "sin reescribirlo ni agregar datos de otras tareas. Si el mensaje sigue "
                                "una tarea anterior, pasá su tarea_id: el especialista recibe los "
                                "pedidos anteriores de esa tarea. Fragmentos válidos: " +
                                json.dumps(fragmentos, ensure_ascii=False))
                        elif llamada["args"].get("cambios") and any(
                                clave in str(error) for clave in ("literal", "evidencia")):
                            observacion["como_corregir"] = (
                                "Volvé a llamar con cambios=[] salvo datos que el usuario escribió "
                                "en este mensaje (cifra, fecha, enlace, segmento), con valor copiado "
                                "textual de la cita. Nunca pongas el texto de una pieza en cambios.")
                        # Auditoría del 2026-12-08: sin pista, el modelo repitió la misma llamada
                        # rechazada (P2.b: depende_de de una tarea de Supply para seguir en Supply,
                        # 3 veces; M3.a: guardar=true sin orden en el mensaje).
                        elif ("datos autorizados" in str(error) or
                              "no autoriza ese traspaso" in str(error)):
                            area_destino = {"delegar_marketing": "Marketing", "delegar_rrhh": "RRHH",
                                            "delegar_supply": "Supply Chain"}.get(llamada["name"])
                            misma_area = [t for t in llamada["args"].get("depende_de") or []
                                          if sesion.memoria["tareas"].get(t, {}).get("area") == area_destino]
                            observacion["como_corregir"] = (
                                "depende_de solo pasa la categoría de una consulta de Supply Chain a "
                                "Marketing. Para seguir una consulta anterior de la misma área, usá "
                                "tarea_id con esa tarea y depende_de=[]" +
                                (f" (tarea_id=\"{misma_area[0]}\")." if misma_area else "."))
                        elif "autorización de guardado" in str(error):
                            observacion["como_corregir"] = (
                                "Usá guardar=true solo si ESTE mensaje pide guardar, con "
                                "evidencia_guardado copiada textual de la orden (por ejemplo "
                                "\"Guardalo.\") y el pedido que se guarda. Si este mensaje no pide "
                                "guardar, llamá de nuevo con guardar=false.")
                        sesion.detalle.append({"titulo": "Control de delegación", "contenido":
                            json.dumps({"motivo": str(error), "herramienta": llamada["name"],
                                        "argumentos": llamada["args"]}, ensure_ascii=False)})
                    except Exception as error:
                        registrar("herramienta_error", call_id=llamada["id"], nombre=llamada["name"],
                                  **error_publico(error))
                        if antes != estado:
                            registrar("cambio_estado", call_id=llamada["id"], antes=antes, despues=deepcopy(estado))
                        raise
                    registrar("herramienta_salida", call_id=llamada["id"], nombre=llamada["name"],
                              salida=observacion, segundos=round(time.perf_counter() - inicio_tool, 4))
                    if antes != estado:
                        registrar("cambio_estado", call_id=llamada["id"], antes=antes, despues=deepcopy(estado))
                    else:
                        registrar("estado_sin_cambios", call_id=llamada["id"])
                    mensajes.append({"role": "tool", "tool_call_id": llamada["id"],
                                     "content": json.dumps(observacion, ensure_ascii=False)})
            else:
                registrar("terminacion", motivo="limite_rondas", limite=MAX_RONDAS)
                interrumpido = True
                respuesta = "Llegué al límite de pasos de este turno. Conservé las tareas para continuar."
        except Exception as error:
            registrar("terminacion", motivo="excepcion", clase=type(error).__name__,
                      error=error_publico(error))
            interrumpido = True
            LOGGER.exception("Falló el supervisor")
            respuesta = "No pude consultar al supervisor en este momento. La conversación y las tareas se conservaron."
    # La respuesta del interlocutor principal tiene prioridad; las herramientas son evidencia.
    # El historial llega al supervisor con la marca "[Mensaje N]" (contexto.py); gpt-oss-20b a veces
    # la imita al principio de su respuesta. Se borra solo a comienzo de línea.
    texto = MARCA_MENSAJE.sub("", respuesta).strip()
    if interrumpido and sesion.salidas:
        # Cada salida una sola vez: delegar y recuperar la misma pieza la dejaban repetida
        texto = "\n\n".join(dict.fromkeys(s.strip() for s in sesion.salidas if s.strip())) + "\n\n" + texto
    # Control de contactos: el supervisor no puede dar un mail, link o teléfono que no venga del
    # usuario o de una herramienta (con gpt-oss-20b inventó "atencion@hornero.com"). Se aplica
    # antes de insertar las piezas, que ya pasaron por el control de Marketing.
    evidencia = "\n".join([
        pregunta if isinstance(pregunta, str) else "",
        *(m.get("contenido", "") for m in historial or [] if m.get("rol") == "user"),
        *(m["content"] for m in mensajes if isinstance(m, dict) and m.get("role") == "tool"),
        *sesion.salidas, *sesion.piezas.values(),
        json.dumps(estado["tareas"], ensure_ascii=False, default=str)])
    if afirma_guardado_falso(texto, estado):
        texto += "\n\n" + AVISO_GUARDADO
        registrar("control_guardado", motivo="afirma_guardado_sin_guardar")
        sesion.detalle.append({"titulo": "Control de guardado", "contenido":
            "La respuesta decía que algo quedó guardado, pero ninguna tarea tiene estado guardado."})
    texto, quitados = contactos_no_confirmados(texto, evidencia)
    if quitados:
        texto += "\n\n" + AVISO_CONTACTO
        registrar("control_contactos", quitados=quitados)
        sesion.detalle.append({"titulo": "Control de contactos", "contenido":
            "Se quitaron porque no figuran en el pedido ni en las fuentes: " + ", ".join(quitados)})
    for referencia, pieza in sesion.piezas.items():
        texto = texto.replace(referencia, pieza)
    if not texto:
        texto = "Necesito que aclares qué querés consultar o qué tarea querés retomar."
    sesion.detalle.append({"titulo": "Tiempo total de respuesta (Etapa 2)",
                           "contenido": f"{time.perf_counter() - inicio:.1f} s"})
    return {"respuesta": texto, "detalle": sesion.detalle, "memoria": estado}


def diseno_supervisor():
    """"flujo" (etapa2/flujo.py, por defecto) o "libre" (LLM con herramientas en loop, este archivo).

    El flujo es el diseño elegido (DECISIONES.md, "Supervisor de flujo fijo"). El libre se conserva
    para seguir comparando: HORNERO_SUPERVISOR=libre en el .env. Se lee en cada turno."""
    return "libre" if os.getenv("HORNERO_SUPERVISOR", "").strip().lower() == "libre" else "flujo"


def responder(pregunta, historial=None, memoria=None):
    """Envuelve el flujo existente: la traza no se usa como entrada ni como memoria."""
    diseno = diseno_supervisor()
    turno = ((memoria or {}).get("turno", 0) if diseno == "flujo"
             else cargar_memoria(historial, memoria).get("turno", 0))
    traza = Traza(turno + 1)
    token = ACTUAL.set(traza)
    try:
        traza.registrar("inicio", version_codigo=version_codigo(), pregunta=pregunta,
                        mensajes_previos=len(historial or []), diseno_supervisor=diseno)
        if diseno == "flujo":
            from etapa2.flujo import responder_flujo
            resultado = responder_flujo(pregunta, historial, memoria)
        else:
            resultado = _responder(pregunta, historial, memoria)
        traza.registrar("respuesta_presentada", respuesta=resultado["respuesta"])
        resultado["traza"] = traza.eventos
        resultado["detalle"].insert(-1, {"titulo": f"Traza del turno · {traza.id}",
            "contenido": json.dumps(traza.eventos, ensure_ascii=False, indent=2)})
        return resultado
    finally:
        ACTUAL.reset(token)
