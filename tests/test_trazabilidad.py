"""Observación sin cambiar decisiones, persistencia o permisos del asistente."""
import json
import os
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common.trazabilidad import ACTUAL, Traza, mensajes_publicos, seguro, invocar_observado
from common.trazabilidad import error_publico
from common.agent_utils import pasos_con_resultados
from etapa2 import agentes
from tests.test_etapa2 import SupervisorFalso, mensaje, resultado


class TrazabilidadTests(unittest.TestCase):
    def ejecutar(self, supervisor, delegado=None):
        with patch.object(agentes, "crear_supervisor", return_value=supervisor), \
             patch.object(agentes, "delegar", side_effect=delegado or (lambda *a, **kw: resultado())):
            return agentes.responder("Consultá políticas")

    def test_respuesta_no_cambia_y_contexto_no_se_filtra_a_otro_turno(self):
        s = SupervisorFalso(mensaje(contenido="Respuesta conversacional"))
        r = self.ejecutar(s)
        self.assertEqual(r["respuesta"], "Respuesta conversacional")
        self.assertEqual(len(s.entradas), 1)
        self.assertIsNone(ACTUAL.get())
        self.assertEqual([e["motivo"] for e in r["traza"] if e["tipo"] == "terminacion"], ["respuesta_final"])
        otro = self.ejecutar(SupervisorFalso(mensaje(contenido="Otra")))
        self.assertNotEqual(r["traza"][0]["turno_id"], otro["traza"][0]["turno_id"])

    def test_entradas_resultados_estado_y_call_id(self):
        r = self.ejecutar(SupervisorFalso(mensaje("delegar_rrhh", {"pedido": "Consultá políticas"}),
                                         mensaje(contenido="Explicación")))
        eventos = r["traza"]
        entrada = next(e for e in eventos if e["tipo"] == "herramienta_entrada")
        salida = next(e for e in eventos if e["tipo"] == "herramienta_salida")
        self.assertEqual(entrada["call_id"], salida["call_id"])
        self.assertEqual(entrada["argumentos"]["pedido"], "Consultá políticas")
        self.assertTrue(any(e["tipo"] == "cambio_estado" for e in eventos))
        self.assertTrue(any(e["tipo"] == "delegacion_entrada" and "entrada" in e for e in eventos))
        self.assertEqual([e["secuencia"] for e in eventos], list(range(1, len(eventos) + 1)))

    def test_limite_y_controles_tienen_motivo_explicito(self):
        r = self.ejecutar(SupervisorFalso(*[mensaje("herramienta_inexistente") for _ in range(agentes.MAX_RONDAS)]))
        self.assertTrue(any(e["tipo"] == "herramienta_control" for e in r["traza"]))
        self.assertEqual([e["motivo"] for e in r["traza"] if e["tipo"] == "terminacion"], ["limite_rondas"])

    def test_excepcion_no_registra_cuerpo_privado(self):
        with patch.object(agentes, "crear_supervisor", side_effect=RuntimeError("reasoning_content=privado")):
            r = agentes.responder("Hola")
        e = next(e for e in r["traza"] if e["tipo"] == "terminacion")
        self.assertEqual(e["clase"], "RuntimeError")
        self.assertNotIn("privado", json.dumps(r["traza"]))
        self.assertIsNone(ACTUAL.get())

    def test_credenciales_y_razonamiento_se_excluyen(self):
        with patch.dict(os.environ, {"GROQ_API_KEY": "credencial-prueba-123"}):
            limpio = seguro({"groq_api_key": "otra", "respuesta": "credencial-prueba-123 gsk_secret123",
                             "reasoning_content": "privado", "tokens": 123})
        self.assertEqual(limpio["tokens"], 123)
        self.assertNotIn("privado", json.dumps(limpio))
        self.assertNotIn("credencial-prueba-123", json.dumps(limpio))
        self.assertNotIn("gsk_secret123", json.dumps(limpio))
        m = SimpleNamespace(type="ai", content=[{"type": "reasoning", "text": "secreto"},
                                              {"type": "text", "text": "Visible"}],
                            additional_kwargs={"reasoning_content": "no mostrar"})
        self.assertNotIn("secreto", json.dumps(mensajes_publicos([m])))
        self.assertIn("Visible", json.dumps(mensajes_publicos([m])))

    def test_sin_traza_conserva_firma_original(self):
        class Agente:
            def invoke(self, entrada):
                return entrada
        self.assertEqual(invocar_observado(Agente(), "dato", "prueba"), "dato")

    def test_callback_asocia_respuestas_fuera_de_orden_por_id(self):
        try:
            import langchain_core  # solo requiere SDK, no red ni modelos
        except ImportError:
            self.skipTest("SDK no instalado en este intérprete")
        traza = Traza(1)
        cb = traza.callback()
        cb.on_tool_start({"name": "primera"}, "uno", run_id="a", parent_run_id="raiz")
        cb.on_tool_start({"name": "segunda"}, "dos", run_id="b", parent_run_id="raiz")
        cb.on_tool_end("resultado dos", run_id="b", parent_run_id="raiz")
        cb.on_tool_end("resultado uno", run_id="a", parent_run_id="raiz")
        salidas = {e["run_id"]: e["salida"] for e in traza.eventos if e["tipo"] == "tool_salida"}
        self.assertEqual(salidas, {"b": "resultado dos", "a": "resultado uno"})

    def test_detalle_legacy_tambien_asocia_por_id(self):
        llamadas = SimpleNamespace(tool_calls=[{"id": "a", "name": "primera", "args": {}},
                                              {"id": "b", "name": "segunda", "args": {}}])
        salidas = [SimpleNamespace(type="tool", tool_call_id=i, content=c)
                   for i, c in (("b", "DOS"), ("a", "UNO"))]
        pasos = pasos_con_resultados({"messages": [llamadas, *salidas]})
        self.assertEqual(json.loads(pasos[0]["contenido"])["resultado"], "UNO")
        self.assertEqual(json.loads(pasos[1]["contenido"])["resultado"], "DOS")

    def test_repeticiones_se_observan_sin_interrumpir(self):
        r = self.ejecutar(SupervisorFalso(*[mensaje("herramienta_inexistente") for _ in range(agentes.MAX_RONDAS)]))
        entradas = [e for e in r["traza"] if e["tipo"] == "herramienta_entrada"]
        self.assertEqual([e["repeticion_en_turno"] for e in entradas], list(range(1, agentes.MAX_RONDAS + 1)))
        self.assertEqual(len([e for e in r["traza"] if e["tipo"] == "estado_sin_cambios"]), agentes.MAX_RONDAS)

    def test_codigo_error_proveedor_sin_cuerpo_ni_razonamiento(self):
        error = RuntimeError("No mostrar")
        error.status_code = 400
        error.body = {"error": {"code": "tool_use_failed", "failed_generation": "razonamiento privado"}}
        datos = error_publico(error)
        self.assertEqual(datos["codigo_proveedor"], "tool_use_failed")
        self.assertNotIn("privado", json.dumps(datos))

    def test_invocaciones_anidadas_no_duplican_eventos(self):
        try:
            from langchain_core.runnables import RunnableLambda
            from langchain_core.tools import tool
        except ImportError:
            self.skipTest("SDK no instalado en este intérprete")

        @tool
        def leer(valor: str) -> str:
            """Devuelve un valor de prueba, sin I/O."""
            return valor

        interno = RunnableLambda(lambda valor: leer.invoke({"valor": valor}))
        externo = RunnableLambda(lambda valor: invocar_observado(interno, valor, "interno"))
        traza = Traza(1)
        token = ACTUAL.set(traza)
        try:
            self.assertEqual(invocar_observado(externo, "dato", "externo"), "dato")
        finally:
            ACTUAL.reset(token)
        self.assertEqual(len([e for e in traza.eventos if e["tipo"] == "tool_entrada"]), 1)
        self.assertEqual(len([e for e in traza.eventos if e["tipo"] == "tool_salida"]), 1)

    def test_interfaz_muestra_descarga_por_turno_y_limpia_nuevo_chat(self):
        try:
            from streamlit.testing.v1 import AppTest
            from common import rag
        except ImportError:
            self.skipTest("Dependencias de UI no instaladas en este intérprete")
        from pathlib import Path
        with patch.object(rag, "precargar_modelo", return_value=None), \
             patch.object(agentes, "crear_supervisor", side_effect=lambda: SupervisorFalso(mensaje(contenido="Hola"))):
            app = AppTest.from_file(Path(__file__).resolve().parents[1] / "etapa2" / "main.py",
                                    default_timeout=20).run()
            app.chat_input[0].set_value("Hola").run()
            self.assertFalse(app.exception)
            self.assertEqual(app.expander[0].label, "Ver pasos y tiempo de respuesta")
            # Cerrado: la traza no se dibuja hasta abrir el desplegable
            self.assertEqual(len(app.get("download_button")), 0)
            app.session_state["pasos-1"] = True
            app.run()
            self.assertFalse(app.exception)
            self.assertEqual(len(app.get("download_button")), 1)
            self.assertEqual(len(app.get("iframe")), 1)   # botón "Copiar traza"
            # "Ocultar pasos" lo vuelve a cerrar
            next(b for b in app.button if b.label == "Ocultar pasos").click().run()
            self.assertFalse(app.session_state["pasos-1"])
            self.assertEqual(len(app.get("download_button")), 0)
            app.chat_input[0].set_value("Otra consulta").run()
            app.session_state["pasos-1"] = True
            app.session_state["pasos-3"] = True
            app.run()
            self.assertFalse(app.exception)
            self.assertEqual(len(app.get("download_button")), 2)
            next(b for b in app.button if b.label == "Nuevo chat").click().run()
            self.assertFalse(app.exception)
            self.assertEqual(len(app.get("download_button")), 0)


if __name__ == "__main__":
    unittest.main()
