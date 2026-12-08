"""Invariantes del supervisor, sin Groq ni dependencias de los especialistas.

python -m unittest tests.test_etapa2 -v
Estas pruebas NO afirman que el LLM comprenda: prueban estado, permisos y ejecución.
"""

from copy import deepcopy
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from etapa2 import agentes
from etapa2.contexto import actualizar_tarea, cargar_memoria, nueva_tarea, requisitos_vigentes
from etapa2.tools import proyeccion_para


def mensaje(nombre=None, argumentos=None, contenido=""):
    return SimpleNamespace(content=contenido or ("Necesito aclarar el pedido." if nombre is None else ""),
                           usage_metadata={"total_tokens": 12},
                           tool_calls=[] if nombre is None else [
                               {"name": nombre, "args": argumentos or {}, "id": "call"}])


class SupervisorFalso:
    def __init__(self, *mensajes):
        self.mensajes = iter(mensajes)
        self.entradas = []

    def invoke(self, mensajes):
        self.entradas.append(list(mensajes))
        return next(self.mensajes)


class SupervisorConErrores:
    """Lanza primero los errores dados y después devuelve los mensajes, como SupervisorFalso."""
    def __init__(self, errores, *mensajes):
        self.errores = list(errores)
        self.mensajes = iter(mensajes)
        self.llamadas = 0

    def invoke(self, mensajes):
        self.llamadas += 1
        if self.errores:
            raise self.errores.pop(0)
        return next(self.mensajes)


def resultado(texto="Respuesta contrastada", **extras):
    return {"respuesta": texto, "detalle": [{"titulo": "Tool", "contenido": "Evidencia"}],
            "estado": "ok", **extras}


class MemoriaTests(unittest.TestCase):
    def test_condiciones_parciales_conservan_requisitos_originales(self):
        tarea = nueva_tarea(cargar_memoria(), "Marketing", "WhatsApp con 15% de descuento hasta el 31/12; bases.com")
        actualizar_tarea(tarea, "Ahora para Premium", [
            {"campo": "segmento", "valor": "Premium", "cita": "para Premium"}], 2)
        requisitos = requisitos_vigentes(tarea)
        self.assertIn("15% de descuento", requisitos)
        self.assertIn("31/12", requisitos)
        self.assertIn("bases.com", requisitos)

    def test_instruccion_intermedia_no_extraida_llega_a_validacion(self):
        tarea = nueva_tarea(cargar_memoria(), "Marketing", "Un mensaje de lanzamiento")
        actualizar_tarea(tarea, "Incluí 12% hasta el 20/12, bases.test", [], 2)
        actualizar_tarea(tarea, "Más breve", [], 3)
        self.assertIn("12% hasta el 20/12, bases.test", requisitos_vigentes(tarea))

    def test_reemplaza_condicion_que_no_habia_sido_extraida(self):
        tarea = nueva_tarea(cargar_memoria(), "Marketing", "WhatsApp con 15% de descuento hasta el 31/12")
        actualizar_tarea(tarea, "Ahora 20%", [{"campo": "descuento", "valor": "20%",
            "cita": "Ahora 20%", "reemplaza": "15%"}], 2)
        self.assertNotIn("15%", requisitos_vigentes(tarea))
        self.assertIn("20%", requisitos_vigentes(tarea))
        self.assertIn("31/12", requisitos_vigentes(tarea))

    def test_quitar_ultima_condicion_no_resucita_promocion(self):
        tarea = nueva_tarea(cargar_memoria(), "Marketing", "Un WhatsApp con 15% de descuento")
        actualizar_tarea(tarea, tarea["pedidos"][0], [{"campo": "descuento", "valor": "15%",
            "cita": "15% de descuento"}], 1)
        actualizar_tarea(tarea, "Quitá la promoción", [{"campo": "descuento", "valor": None,
            "cita": "Quitá la promoción"}], 2)
        self.assertFalse(tarea["condiciones"])
        self.assertNotIn("15%", requisitos_vigentes(tarea))

    def test_eliminar_campo_con_cita_amplia_no_borra_otros_datos(self):
        base = "WhatsApp con 15% de descuento hasta el 31/12; bases.com"
        tarea = nueva_tarea(cargar_memoria(), "Marketing", base)
        actualizar_tarea(tarea, base, [{"campo": "descuento", "valor": "15%", "cita": base}], 1)
        actualizar_tarea(tarea, "Quitá el descuento", [{"campo": "descuento", "valor": None,
                                                      "cita": "Quitá el descuento"}], 2)
        requisitos = requisitos_vigentes(tarea)
        self.assertIn("WhatsApp", requisitos)
        self.assertIn("31/12", requisitos)
        self.assertIn("bases.com", requisitos)
        self.assertNotIn("15%", requisitos)

    def test_deltas_conservan_condiciones_y_procedencia(self):
        memoria = cargar_memoria()
        tarea = nueva_tarea(memoria, "Marketing", "WhatsApp con 15% de descuento hasta el 31/12")
        actualizar_tarea(tarea, tarea["pedidos"][0], [
            {"campo": "descuento", "valor": "15%", "cita": "15% de descuento"},
            {"campo": "vigencia", "valor": "31/12", "cita": "hasta el 31/12"}], 1)
        actualizar_tarea(tarea, "Ahora para Recurrentes", [
            {"campo": "segmento", "valor": "Recurrentes", "cita": "para Recurrentes"}], 2)
        self.assertEqual(tarea["condiciones"]["descuento"]["valor"], "15%")
        self.assertEqual(tarea["condiciones"]["vigencia"]["turno"], 1)
        actualizar_tarea(tarea, "Que sea del 20%", [
            {"campo": "descuento", "valor": "20%", "cita": "del 20%"}], 3)
        self.assertEqual(tarea["condiciones"]["descuento"]["valor"], "20%")

    def test_dato_inventado_no_modifica_estado(self):
        tarea = nueva_tarea(cargar_memoria(), "Marketing", "Un post")
        previo = deepcopy(tarea)
        with self.assertRaises(ValueError):
            actualizar_tarea(tarea, "Ahora para Recurrentes", [
                {"campo": "vigencia", "valor": "31/12", "cita": "Recurrentes"}], 2)
        self.assertEqual(tarea, previo)

    def test_memoria_no_se_comparte_por_referencia(self):
        original = cargar_memoria()
        nueva_tarea(original, "RRHH", "Políticas")
        copia = cargar_memoria(memoria=original)
        copia["tareas"]["t1"]["pedidos"].append("Otra consulta")
        self.assertEqual(original["tareas"]["t1"]["pedidos"], ["Políticas"])

    def test_migra_tareas_antiguas_sin_reabrir_permisos_de_guardado(self):
        memoria = cargar_memoria([{"rol": "assistant", "contenido": "Borrador",
            "contexto": {"area": "Marketing", "pedido": "WhatsApp", "pieza_ultima": "Hola"}},
            {"rol": "assistant", "contenido": "Otra área", "contexto": None}])
        self.assertEqual(memoria["tareas"]["t1"]["pieza"], "Hola")
        self.assertEqual(memoria["tareas"]["t1"]["estado"], "historico")


class SupervisorTests(unittest.TestCase):
    def test_negacion_no_habilita_guardado_aunque_llm_se_equivoque(self):
        memoria = cargar_memoria()
        tarea = nueva_tarea(memoria, "Marketing", "Un mensaje")
        tarea.update(pieza="Texto", estado="ok")
        salida = self.ejecutar("No la guardes", SupervisorFalso(mensaje("delegar_marketing", {
            "pedido": "No la guardes", "tarea_id": "t1", "guardar": True,
            "evidencia_guardado": "No la guardes", "solo_guardar": True}), mensaje()),
            lambda *a, **kw: self.fail("La negación debe bloquear la escritura"), memoria=memoria)
        self.assertTrue(any(p["titulo"] == "Control de delegación" for p in salida["detalle"]))

    def test_consulta_con_cambios_no_habilita_guardar_pieza_anterior(self):
        memoria = cargar_memoria()
        tarea = nueva_tarea(memoria, "Marketing", "Push para Nuevos")
        tarea.update(pieza="Pieza para Nuevos", estado="ok")
        consulta = self.ejecutar("Ahora para Premium, ¿qué reglas aplican?", SupervisorFalso(
            mensaje("delegar_marketing", {"pedido": "Ahora para Premium, ¿qué reglas aplican?",
                "tarea_id": "t1", "modo": "consulta", "cambios": [
                    {"campo": "segmento", "valor": "Premium", "cita": "para Premium"}]}), mensaje()),
            lambda *a, **kw: resultado("Reglas del canal"), memoria=memoria)
        self.assertTrue(consulta["memoria"]["tareas"]["t1"]["pieza_desactualizada"])
        guardado = self.ejecutar("Guardala", SupervisorFalso(mensaje("delegar_marketing", {
            "pedido": "Guardala", "tarea_id": "t1", "guardar": True,
            "evidencia_guardado": "Guardala", "solo_guardar": True}), mensaje()),
            lambda *a, **kw: self.fail("No se debe guardar una pieza sin adaptar"), memoria=consulta["memoria"])
        self.assertTrue(any(p["titulo"] == "Control de delegación" for p in guardado["detalle"]))

    def ejecutar(self, pregunta, supervisor, especialista=None, memoria=None, historial=None):
        with patch.object(agentes, "crear_supervisor", return_value=supervisor), \
                patch.object(agentes, "delegar", side_effect=especialista or (lambda *a, **kw: resultado())):
            return agentes.responder(pregunta, historial=historial, memoria=memoria)

    def test_orden_de_guardar_fuera_del_pedido_pero_pegada_a_el_autoriza(self):
        # Auditoría del 2026-12-08, M3.b: pedido = primera oración, evidencia = mensaje entero.
        memoria = cargar_memoria()
        tarea = nueva_tarea(memoria, "Marketing", "WhatsApp con 15% de descuento")
        tarea.update(pieza="Hola", estado="pendiente")
        pregunta = "La vigencia es del 1 al 31 de diciembre de 2026. Guardalo."
        llamadas = []
        self.ejecutar(pregunta, SupervisorFalso(mensaje("delegar_marketing", {
            "pedido": "La vigencia es del 1 al 31 de diciembre de 2026.", "tarea_id": "t1",
            "guardar": True, "evidencia_guardado": pregunta}), mensaje()),
            lambda area, pedido, **kw: llamadas.append(kw) or resultado(), memoria=memoria)
        self.assertEqual(len(llamadas), 1)
        self.assertTrue(llamadas[0]["quiere_guardar"])

    def test_orden_de_guardar_de_otro_pedido_no_autoriza(self):
        salida = self.ejecutar("Armá un post para Nuevos. Armá un mail para Premium y guardá el mail.",
            SupervisorFalso(mensaje("delegar_marketing", {
                "pedido": "Armá un post para Nuevos.", "guardar": True,
                "evidencia_guardado": "guardá el mail"}), mensaje()),
            lambda *a, **kw: self.fail("La orden era para el mail, no para el post"))
        self.assertTrue(any(p["titulo"] == "Control de delegación" for p in salida["detalle"]))

    def test_rechazo_por_depende_de_de_la_misma_area_dice_como_corregir(self):
        # Auditoría del 2026-12-08, P2.b: sin pista, el modelo repitió la llamada 3 veces.
        memoria = cargar_memoria()
        nueva_tarea(memoria, "Supply Chain", "¿Qué categoría vendió más unidades en 2025?")["estado"] = "ok"
        supervisor = SupervisorFalso(mensaje("delegar_supply", {
            "pedido": "y lso del 2026?", "depende_de": ["t1"]}), mensaje())
        self.ejecutar("y lso del 2026?", supervisor,
                      lambda *a, **kw: self.fail("No debía delegar"), memoria=memoria)
        observacion = json.loads(supervisor.entradas[1][-1]["content"])
        self.assertIn('tarea_id="t1"', observacion["como_corregir"])

    def test_cambio_de_area_y_regreso_conserva_tarea(self):
        primero = self.ejecutar("Armá un WhatsApp con 15% de descuento", SupervisorFalso(
            mensaje("delegar_marketing", {"pedido": "Armá un WhatsApp con 15% de descuento",
                "cambios": [{"campo": "descuento", "valor": "15%", "cita": "15% de descuento"}]}), mensaje(contenido="[[pieza:t1:r1:d1]]")),
            lambda *a, **kw: resultado("Hola", pieza="Hola", pendientes=["falta vigencia"], estado="pendiente"))
        segundo = self.ejecutar("Consultá las renuncias", SupervisorFalso(
            mensaje("delegar_rrhh", {"pedido": "Consultá las renuncias"}), mensaje()), memoria=primero["memoria"])
        llamadas = []
        tercero = self.ejecutar("Volvamos al WhatsApp, ahora para Recurrentes", SupervisorFalso(
            mensaje("delegar_marketing", {"pedido": "Volvamos al WhatsApp, ahora para Recurrentes",
                "tarea_id": "t1", "cambios": [{"campo": "segmento", "valor": "Recurrentes",
                                               "cita": "para Recurrentes"}]}), mensaje(contenido="[[pieza:t1:r3:d1]]")),
            lambda area, pedido, **kw: llamadas.append((area, pedido, kw)) or resultado("Adaptado", pieza="Adaptado"),
            memoria=segundo["memoria"])
        self.assertEqual(len(tercero["memoria"]["tareas"]), 2)
        self.assertEqual(tercero["memoria"]["activa"], "t1")
        self.assertIn("15%", llamadas[0][1])
        self.assertNotIn("Consultá las renuncias", llamadas[0][1])
        self.assertFalse(llamadas[0][2]["quiere_guardar"])
        self.assertEqual(llamadas[0][2]["referencia_editorial"], "Hola")
        self.assertIn("falta vigencia", llamadas[0][1])

    def test_fecha_no_borra_memoria(self):
        memoria = cargar_memoria()
        tarea = nueva_tarea(memoria, "Marketing", "WhatsApp")
        memoria["activa"] = tarea["id"]
        with patch.object(agentes, "fecha_actual", return_value="fecha real de la tool"):
            salida = self.ejecutar("¿Qué fecha es hoy?", SupervisorFalso(mensaje("fecha_de_hoy"), mensaje(contenido="Hoy es fecha real de la tool.")),
                                   memoria=memoria)
        self.assertIn("fecha real de la tool", salida["respuesta"])
        self.assertEqual(salida["memoria"]["activa"], "t1")

    def test_recupera_pieza_antigua_sin_regenerar_y_con_version(self):
        memoria = cargar_memoria()
        tarea = nueva_tarea(memoria, "Marketing", "Una campaña")
        tarea.update(pieza="Segunda pieza", estado="ok", respuesta="Segunda pieza",
                     versiones=[{"pieza": "Primera pieza", "respuesta": "Primera pieza", "estado": "ok"}])
        salida = self.ejecutar("Mostrame la primera versión", SupervisorFalso(
            mensaje("recuperar_tarea", {"tarea_id": "t1", "version": 1, "mostrar": True}), mensaje(contenido="[[pieza:t1:v1]]")),
            lambda *a, **kw: self.fail("No debe invocar un especialista"), memoria=memoria)
        self.assertEqual(salida["respuesta"], "Primera pieza")

    def test_recuerda_mensajes_de_la_sesion(self):
        supervisor = SupervisorFalso(mensaje("recordar_conversacion", {"desde": 0}),
                                    mensaje(contenido="Antes me pediste una campaña."))
        salida = self.ejecutar("¿Qué te pregunté antes?", supervisor, historial=[
            {"rol": "user", "contenido": "Prepará una campaña"}])
        self.assertIn("campaña", salida["respuesta"])
        observacion = json.loads(supervisor.entradas[1][-1]["content"])
        self.assertEqual(observacion[0]["contenido"], "Prepará una campaña")

    def test_dependencia_pasa_categoria_pero_no_metricas(self):
        llamadas = []
        def especialista(area, pedido, **kw):
            llamadas.append((area, pedido))
            if area == "Supply Chain":
                return resultado("Categoría ganadora: Jardín, 12345 unidades",
                                 compartible={"Marketing": {"categoria": "Jardín", "unidades": 12345}})
            return resultado("Post de Jardín", pieza="Post de Jardín")
        supervisor = SupervisorFalso(
            mensaje("delegar_supply", {"pedido": "Buscá la categoría ganadora"}),
            mensaje("delegar_marketing", {"pedido": "creá un post sobre ella", "depende_de": ["t1"]}), mensaje(contenido="[[pieza:t2:r1:d2]]"))
        salida = self.ejecutar("Buscá la categoría ganadora y creá un post sobre ella", supervisor, especialista)
        self.assertIn("Jardín", llamadas[1][1])
        self.assertNotIn("12345", llamadas[1][1])
        self.assertEqual(salida["memoria"]["tareas"]["t2"]["dependencias"], ["t1"])

    def test_dependencia_se_conserva_al_adaptar(self):
        memoria = cargar_memoria()
        fuente = nueva_tarea(memoria, "Supply Chain", "Ventas")
        fuente.update(estado="ok", compartible={"Marketing": {"categoria": "Muebles"}})
        tarea = nueva_tarea(memoria, "Marketing", "Un post")
        tarea["dependencias"] = [fuente["id"]]
        llamadas = []
        self.ejecutar("Ahora para otro segmento", SupervisorFalso(
            mensaje("delegar_marketing", {"pedido": "Ahora para otro segmento", "tarea_id": "t2"}), mensaje()),
            lambda a, p, **kw: llamadas.append(p) or resultado(), memoria=memoria)
        self.assertIn("Muebles", llamadas[0])

    def test_dependencia_fallida_no_ejecuta_marketing(self):
        llamadas = []
        def especialista(area, pedido, **kw):
            llamadas.append(area)
            return resultado("Falló SQL", estado="error")
        supervisor = SupervisorFalso(
            mensaje("delegar_supply", {"pedido": "Consultá ventas"}),
            mensaje("delegar_marketing", {"pedido": "armá el post", "depende_de": ["t1"]}),
            mensaje(contenido="No pude verificar la categoría."))
        salida = self.ejecutar("Consultá ventas y armá el post", supervisor, especialista)
        self.assertEqual(llamadas, ["Supply Chain"])
        self.assertEqual(len(salida["memoria"]["tareas"]), 1)
        self.assertTrue(any(p["titulo"] == "Control de delegación" for p in salida["detalle"]))

    def test_no_permite_copiar_resultado_interno_en_instruccion(self):
        salida = self.ejecutar("Prepará un post", SupervisorFalso(
            mensaje("delegar_marketing", {"pedido": "Prepará un post con 12345 unidades"}),
            mensaje(contenido="Necesito aclarar el pedido.")),
            lambda *a, **kw: self.fail("No debe delegar datos agregados"))
        self.assertFalse(salida["memoria"]["tareas"])

    def test_fallo_del_supervisor_preserva_memoria(self):
        memoria = cargar_memoria()
        nueva_tarea(memoria, "Supply Chain", "Ventas")
        with patch.object(agentes, "crear_supervisor", side_effect=RuntimeError("No disponible")):
            salida = agentes.responder("Continuemos", memoria=memoria)
        self.assertEqual(salida["memoria"]["tareas"], memoria["tareas"])
        self.assertIn("conservaron", salida["respuesta"])

    def test_tool_use_failed_del_supervisor_se_reintenta(self):
        # Traza 88d65f62 (2026-12-08): un 400 tool_use_failed cortaba el turno sin delegar
        supervisor = SupervisorConErrores(
            [RuntimeError("Error code: 400 - {'error': {'code': 'tool_use_failed'}}")],
            mensaje("delegar_marketing", {"pedido": "Armá un post", "modo": "pieza"}),
            mensaje(contenido="Acá tenés la propuesta."))
        salida = self.ejecutar("Armá un post", supervisor,
                               lambda *a, **kw: resultado("Brief y pieza"))
        self.assertEqual(supervisor.llamadas, 3)
        self.assertEqual(salida["respuesta"], "Acá tenés la propuesta.")

    def test_tool_use_failed_persistente_y_otros_errores_no_se_reintentan_de_mas(self):
        error = RuntimeError("Error code: 400 - tool_use_failed")
        supervisor = SupervisorConErrores([error] * 5, mensaje(contenido="No llega"))
        salida = self.ejecutar("Armá un post", supervisor)
        self.assertEqual(supervisor.llamadas, agentes.INTENTOS_SUPERVISOR)
        self.assertIn("No pude consultar al supervisor", salida["respuesta"])
        otro = SupervisorConErrores([RuntimeError("Error code: 429")], mensaje(contenido="No llega"))
        salida = self.ejecutar("Armá un post", otro)
        self.assertEqual(otro.llamadas, 1)
        self.assertIn("No pude consultar al supervisor", salida["respuesta"])

    def test_fallo_del_especialista_conserva_cambios_y_ultima_pieza(self):
        memoria = cargar_memoria()
        tarea = nueva_tarea(memoria, "Marketing", "WhatsApp")
        tarea.update(pieza="Versión anterior", estado="ok")
        salida = self.ejecutar("Ahora para Premium", SupervisorFalso(mensaje("delegar_marketing", {
            "pedido": "Ahora para Premium", "tarea_id": "t1", "cambios": [
                {"campo": "segmento", "valor": "Premium", "cita": "para Premium"}]}), mensaje()),
            lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("Sin conexión")), memoria=memoria)
        tarea = salida["memoria"]["tareas"]["t1"]
        self.assertEqual(tarea["pieza"], "Versión anterior")
        self.assertEqual(tarea["estado"], "error")
        self.assertEqual(tarea["condiciones"]["segmento"]["valor"], "Premium")

    def test_guardado_solo_usa_pieza_exacta_y_autorizacion_actual(self):
        memoria = cargar_memoria()
        tarea = nueva_tarea(memoria, "Marketing", "Un mensaje")
        tarea.update(pieza="Texto exacto revisado", estado="ok", metadatos={"canal": "WhatsApp"})
        opciones = []
        self.ejecutar("Guardá la pieza", SupervisorFalso(mensaje("delegar_marketing", {
            "pedido": "Guardá la pieza", "tarea_id": "t1", "guardar": True,
            "evidencia_guardado": "Guardá la pieza", "solo_guardar": True}), mensaje()),
            lambda a, p, **kw: opciones.append(kw) or resultado(estado="guardado"), memoria=memoria)
        self.assertEqual(opciones[0]["pieza_existente"], "Texto exacto revisado")

    def test_guardado_heredado_se_bloquea(self):
        salida = self.ejecutar("Cambialo", SupervisorFalso(mensaje("delegar_marketing", {
            "pedido": "Cambialo", "guardar": True, "evidencia_guardado": "guardalo"}), mensaje()),
            lambda *a, **kw: self.fail("No debía guardar"))
        self.assertFalse(salida["memoria"]["tareas"])

    def test_rechazo_no_borra_tareas_ni_ejecuta_especialistas(self):
        memoria = cargar_memoria()
        nueva_tarea(memoria, "RRHH", "Una consulta")
        salida = self.ejecutar("Consulta ajena", SupervisorFalso(mensaje("fuera_de_alcance"), mensaje(contenido="Esa consulta está fuera de alcance.")),
                              lambda *a, **kw: self.fail("No debía delegar"), memoria=memoria)
        self.assertIn("fuera de alcance", salida["respuesta"])
        self.assertIn("t1", salida["memoria"]["tareas"])

    def test_interlocutor_recibe_ambos_roles_y_redacta_sin_delegar(self):
        supervisor = SupervisorFalso(mensaje(contenido="Podemos discutir esa limitación."))
        historial = [{"rol": "user", "contenido": "Analizá los supuestos"},
                     {"rol": "assistant", "contenido": "La correlación no implica causalidad."}]
        salida = self.ejecutar("¿Por qué decís eso?", supervisor,
            lambda *a, **kw: self.fail("No necesita otra consulta"), historial=historial)
        entradas = supervisor.entradas[0]
        self.assertEqual([m["role"] for m in entradas[-3:]], ["user", "assistant", "user"])
        self.assertEqual(sum(m["role"] == "system" for m in entradas), 1)
        self.assertIn("causalidad", entradas[-2]["content"])
        self.assertEqual(salida["respuesta"], "Podemos discutir esa limitación.")

    def test_resultado_es_evidencia_no_reemplaza_respuesta_final(self):
        supervisor = SupervisorFalso(mensaje("delegar_rrhh", {"pedido": "Revisá políticas"}),
                                    mensaje(contenido="Te explico el alcance de lo encontrado."))
        salida = self.ejecutar("Revisá políticas", supervisor,
                              lambda *a, **kw: resultado("Resultado documentado"))
        observacion = json.loads(supervisor.entradas[1][-1]["content"])
        self.assertEqual(observacion["respuesta"], "Resultado documentado")
        self.assertEqual(salida["respuesta"], "Te explico el alcance de lo encontrado.")

    def test_pieza_revisada_se_inserta_exacta_en_respuesta_natural(self):
        supervisor = SupervisorFalso(mensaje("delegar_marketing", {"pedido": "Un post"}),
                                    mensaje(contenido="Te propongo esto:\n[[pieza:t1:r1:d1]]\n¿Lo ajustamos?"))
        salida = self.ejecutar("Un post", supervisor,
                              lambda *a, **kw: resultado("Revisión", pieza="Copy EXACTO: áé 42."))
        self.assertEqual(salida["respuesta"], "Te propongo esto:\nCopy EXACTO: áé 42.\n¿Lo ajustamos?")

    def test_reescritura_no_revisada_dispara_control_de_integridad(self):
        supervisor = SupervisorFalso(mensaje("delegar_marketing", {"pedido": "Un post"}),
            mensaje(contenido="Copy alterado sin revisión"), mensaje(contenido="Te propongo [[pieza:t1:r1:d1]]"))
        salida = self.ejecutar("Un post", supervisor,
                              lambda *a, **kw: resultado("Revisión", pieza="Copy revisado"))
        self.assertEqual(len(supervisor.entradas), 3)
        self.assertIn("Control de integridad", supervisor.entradas[2][-1]["content"])
        self.assertEqual(salida["respuesta"], "Te propongo Copy revisado")

    def test_busca_historia_completa_y_recupera_final_de_mensaje_largo(self):
        historial = [{"rol": "assistant", "contenido": "Inicio " + "x" * 19000 + " presupuesto=7"},
                     {"rol": "user", "contenido": "Otro asunto"}]
        sesion = agentes.Sesion("Recordá", historial, cargar_memoria())
        encontrados = sesion.ejecutar("buscar_conversacion", {"terminos": ["presupuesto"]})
        self.assertEqual(encontrados[0]["indice"], 0)
        pagina = sesion.ejecutar("recordar_conversacion", {"desde": 0, "cantidad": 1,
                                                        "inicio_caracter": 19000})
        self.assertIn("presupuesto=7", pagina[0]["contenido"])

    def test_referencias_de_alternativas_son_inmutables(self):
        sesion = agentes.Sesion("Una pieza; otra alternativa", [], cargar_memoria())
        with patch.object(agentes, "delegar", side_effect=[resultado("A", pieza="A"), resultado("B", pieza="B")]):
            primera = sesion.ejecutar("delegar_marketing", {"pedido": "Una pieza"})
            segunda = sesion.ejecutar("delegar_marketing", {"pedido": "otra alternativa", "tarea_id": "t1", "variante": True})
        self.assertNotEqual(primera["referencia_pieza"], segunda["referencia_pieza"])
        self.assertEqual(sesion.piezas[primera["referencia_pieza"]], "A")

    def test_referencia_recuperada_conserva_aviso_de_estado(self):
        memoria = cargar_memoria()
        tarea = nueva_tarea(memoria, "Marketing", "Una pieza")
        tarea.update(pieza="Copy anterior", estado="ok", pieza_desactualizada=True)
        sesion = agentes.Sesion("Mostramela", [], memoria)
        observacion = sesion.ejecutar("recuperar_tarea", {"tarea_id": "t1"})
        self.assertIn("falta adaptarla", sesion.piezas[observacion["referencia_pieza"]])

    def test_limita_bucles_y_registra_tokens_tiempos(self):
        supervisor = SupervisorFalso(*[mensaje("recordar_conversacion") for _ in range(agentes.MAX_RONDAS)])
        salida = self.ejecutar("Recordá", supervisor)
        self.assertIn("límite", salida["respuesta"])
        self.assertEqual(len(supervisor.entradas), agentes.MAX_RONDAS)
        self.assertIn("tokens", salida["detalle"][0]["contenido"])
        self.assertIn("Tiempo total", salida["detalle"][-1]["titulo"])

    def test_proyeccion_nunca_transfiere_empleados(self):
        tarea = nueva_tarea(cargar_memoria(), "RRHH", "Riesgo")
        tarea.update(estado="ok", compartible={"Marketing": {"categoria": "Empleado 1001"}})
        with self.assertRaises(ValueError):
            proyeccion_para(tarea, "Marketing")


if __name__ == "__main__":
    unittest.main()
