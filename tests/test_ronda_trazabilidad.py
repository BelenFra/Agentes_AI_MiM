"""El evaluador no debe aprobar una traza solo porque exista un cierre genérico."""
import unittest
from unittest.mock import patch

from etapa2.agentes import responder
from tests.test_etapa2 import SupervisorFalso, mensaje
from tests.ronda_trazabilidad import evaluar_traza


class AuditoriaTests(unittest.TestCase):
    def test_respuesta_normal_tiene_pareja_y_cierre(self):
        with patch("etapa2.agentes.crear_supervisor", return_value=SupervisorFalso(mensaje(contenido="Hola"))):
            resultado = responder("Hola")
        self.assertTrue(evaluar_traza(resultado)["integridad"])

    def test_error_principal_no_se_aprueba_por_cierre_generico(self):
        class Fallido:
            def invoke(self, mensajes):
                raise RuntimeError("Fallo simulado")
        with patch("etapa2.agentes.crear_supervisor", return_value=Fallido()):
            resultado = responder("Hola")
        evaluacion = evaluar_traza(resultado)
        self.assertFalse(evaluacion["integridad"])
        self.assertEqual(evaluacion["cierre"], "excepcion")
        self.assertTrue(evaluacion["errores"])

    def test_turnos_mezclados_no_se_aprueban(self):
        resultado = {"traza": [
            {"tipo": "inicio", "turno_id": "uno", "secuencia": 1},
            {"tipo": "terminacion", "turno_id": "otro", "secuencia": 2, "motivo": "respuesta_final"},
            {"tipo": "respuesta_presentada", "turno_id": "uno", "secuencia": 3}]}
        self.assertFalse(evaluar_traza(resultado)["integridad"])
