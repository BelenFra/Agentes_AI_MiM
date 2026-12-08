"""Ejecuta funciones reales aisladas de imports pesados (no es integración con Groq).

Se compilan sus definiciones originales para verificar contratos aun sin el venv.
No se reemplazan las validaciones ni los renderizadores; solo I/O y agentes externos.
python -m unittest tests.test_contratos_locales -v
"""

import ast
from contextvars import ContextVar
import json
import logging
from pathlib import Path
import re
from types import SimpleNamespace
import time
import unittest

from common.agent_utils import evidencias_de_tools, pasos_para_la_app, pide_guardado, resultados_de_tools
from common.trazabilidad import registrar, error_publico
from etapa1.reglas_marca import (DIRECCION, controlar_pieza, linea_de_imagen, sin_imagen_sugerida,
                                 telefonos_no_confirmados)
from etapa2.contexto import actualizar_tarea, cargar_memoria, nueva_tarea, requisitos_vigentes

RAIZ = Path(__file__).resolve().parents[1]


def funciones(ruta, nombres, constantes=False, **entorno):
    arbol = ast.parse((RAIZ / ruta).read_text(encoding="utf-8"))
    funciones_reales = [n for n in arbol.body if isinstance(n, ast.FunctionDef) and n.name in nombres]
    if len(funciones_reales) != len(nombres):
        raise AssertionError("No se encontraron todas las funciones originales")
    # Constantes del módulo (patrones de texto): se copian si no llaman a nada salvo re.compile,
    # así no se crean agentes ni LLM. Las funciones las necesitan (PROMOCION, TIPO_PROMO...).
    def es_constante(nodo):
        return (isinstance(nodo, ast.Assign) and all(isinstance(t, ast.Name) for t in nodo.targets)
                and all(ast.unparse(c.func) == "re.compile" for c in ast.walk(nodo.value)
                        if isinstance(c, ast.Call)))
    if constantes:
        funciones_reales = [n for n in arbol.body if es_constante(n)] + funciones_reales
    espacio = {"re": re, "json": json, "ast": ast, "time": time, "EstadoMarketing": dict,
               "LOGGER": logging.getLogger(__name__), "resultados_de_tools": resultados_de_tools,
               "pasos_para_la_app": pasos_para_la_app, "evidencias_de_tools": evidencias_de_tools,
               "pide_guardado": pide_guardado, "registrar": registrar, "error_publico": error_publico,
               "RateLimitError": type("RateLimitError", (Exception,), {}),
               "APIStatusError": type("APIStatusError", (Exception,), {}), **entorno}
    exec(compile(ast.Module(body=funciones_reales, type_ignores=[]), str(RAIZ / ruta), "exec"), espacio)
    return SimpleNamespace(**{n: espacio[n] for n in nombres}), espacio


def marketing(**extras):
    return funciones("etapa1/agentes.py", constantes=True, nombres={"pendientes_publicacion", "guardar_si_corresponde",
        "control_automatico", "responder", "solo_la_pieza", "normalizar_direcciones_confirmadas",
        "nodo_revisor", "afirmaciones_sin_confirmar", "linea_legal_whatsapp",
        "con_legales_whatsapp", "_legales_en_respuesta", "dato_literal", "_comparable",
        "_nucleo_vigencia", "_vigencia_legible", "fechas_mencionadas", "motivos"},
        DIRECCION=DIRECCION, controlar_pieza=controlar_pieza, sin_imagen_sugerida=sin_imagen_sugerida,
        telefonos_no_confirmados=telefonos_no_confirmados, linea_de_imagen=linea_de_imagen,
        MESES={m: i for i, m in enumerate(("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
                                            "agosto", "septiembre", "octubre", "noviembre", "diciembre"), 1)},
        # El control de repetición lee el historial real: en estas pruebas se apaga.
        frases_del_historial=lambda *a, **k: [],
        verificar_afirmaciones=lambda *a, **k: ([], "Verificador apagado en la prueba"),
        SEGMENTOS=["Nuevos", "Recurrentes", "Premium", "Todos"], **extras)


class MarketingContratosTests(unittest.TestCase):
    def test_quitar_promo_tras_cambiarla_no_exige_una_promo_obsoleta(self):
        base = "WhatsApp con 15% de descuento hasta el 31/12; bases.com"
        tarea = nueva_tarea(cargar_memoria(), "Marketing", base)
        actualizar_tarea(tarea, base, [{"campo": "descuento", "valor": "15%", "cita": base}], 1)
        actualizar_tarea(tarea, "Ahora 20%", [{"campo": "descuento", "valor": "20%", "cita": "Ahora 20%"}], 2)
        actualizar_tarea(tarea, "Quitá la promoción", [{"campo": "descuento", "valor": None,
                                                      "cita": "Quitá la promoción"}], 3)
        m, _ = marketing()
        pendientes = m.pendientes_publicacion("Conocé Hornero.", requisitos_vigentes(tarea),
                                              "WhatsApp", "\n".join(tarea["pedidos"]), False)
        self.assertNotIn("la pieza omite la promoción solicitada", pendientes)
        self.assertNotIn("falta confirmar la vigencia de la promoción", pendientes)
        vieja = m.pendientes_publicacion("15% de descuento. Bases y condiciones: bases.com.",
            requisitos_vigentes(tarea), "WhatsApp", "\n".join(tarea["pedidos"]), False)
        self.assertIn("incluye una promoción no solicitada", vieja)

    def test_no_se_eluden_legales_eliminando_promo_del_copy(self):
        m, _ = marketing()
        pendientes = m.pendientes_publicacion("Conocé Hornero. link1.com", "Descuento: 15%",
                                              "WhatsApp", "Descuento del 15%; link1.com")
        self.assertIn("la pieza omite la promoción solicitada", pendientes)
        self.assertIn("falta confirmar la vigencia de la promoción", pendientes)

    def test_completar_enlaces_no_confirma_fechas(self):
        m, _ = marketing()
        pendientes = m.pendientes_publicacion("15% de descuento. Bases y condiciones: bases.com. No acumulable.",
            "Descuento: 15%\nBases: bases.com", "WhatsApp", "15% de descuento. Enlaces link1.com y bases.com")
        self.assertIn("falta confirmar la vigencia de la promoción", pendientes)

    def test_porcentaje_antiguo_no_se_acepta_como_vigente(self):
        m, _ = marketing()
        pendientes = m.pendientes_publicacion("15% de descuento hasta el 31/12. Bases y condiciones: bases.com. No acumulable.",
            "Descuento: 20%\nVigencia: 31/12\nBases: bases.com", "WhatsApp",
            "Antes 15% de descuento. Ahora 20% hasta el 31/12. bases.com")
        self.assertIn("incluye un porcentaje no confirmado en el pedido", pendientes)

    def test_guardado_sin_regenerar_no_invoca_llm_y_conserva_texto(self):
        guardadas = []
        texto = "15% de descuento en Cocina hasta el 31/12. link1.com. Bases y condiciones: bases.com. No acumulable."
        m, _ = marketing(guardar_pieza=SimpleNamespace(invoke=lambda datos: (
            guardadas.append(datos) or "Pieza guardada en historial")))
        salida = m.responder("Guardá la pieza", modo="pieza", quiere_guardar=True,
            pieza_existente=texto, metadatos_pieza={"canal": "WhatsApp", "segmento": "Nuevos"},
            condiciones_vigentes={"descuento": "15%", "vigencia": "31/12", "link": "link1.com", "bases": "bases.com"},
            datos_confirmados="15% de descuento en Cocina hasta el 31/12, link1.com y bases.com")
        self.assertEqual(salida["estado"], "guardado")
        self.assertEqual(guardadas[0]["texto"], texto)

    def test_guardado_sin_fechas_no_escribe(self):
        m, _ = marketing(guardar_pieza=SimpleNamespace(invoke=lambda datos: self.fail("No debía escribir")))
        salida = m.responder("Guardá la pieza", modo="pieza", quiere_guardar=True,
            pieza_existente="15% de descuento. link1.com. Bases y condiciones: bases.com. No acumulable.",
            metadatos_pieza={"canal": "WhatsApp", "segmento": "Nuevos"},
            condiciones_vigentes={"descuento": "15%", "link": "link1.com", "bases": "bases.com"},
            datos_confirmados="15% de descuento. link1.com y bases.com")
        self.assertEqual(salida["estado"], "pendiente")
        self.assertIn("vigencia", " ".join(salida["pendientes"]))


class SupplyContratosTests(unittest.TestCase):
    def supply(self, salidas):
        resultado = {"messages": [SimpleNamespace(type="tool", name=nombre, content=contenido)
                                  for nombre, contenido in salidas]}
        nombres = {"responder", "_datos_tool", "_resumen_escenario", "_resumen_pronostico",
                   "_resumen_prediccion", "_resumen_interpretacion", "_respuesta_sql", "_handoff_categoria"}
        return funciones("etapa2/supply_chain/agentes.py", nombres,
                         _invocar=lambda _: ("Texto del LLM que no reemplaza datos", resultado),
                         _detalle=lambda _: [], CATEGORIAS_VENTAS=("Electro", "Jardín"),
                         PREGUNTA_ORIGINAL=ContextVar("pregunta_original_prueba", default=""),
                         pregunta_del_usuario=lambda texto: texto)[0]

    def escenario(self, categoria):
        return {"variable": "precio_cobre_usd_ton", "cambio": 5, "tipo": "porcentaje",
                "periodo": "semana de prueba", "semanas": 1, "filas": 1,
                "filas_fuera_de_rango": 0, "porcentaje_fuera_de_rango": 0, "rango_historico": [100, 200],
                "categorias": {categoria: {"unidades_base": 10, "unidades_escenario": 9,
                                           "diferencia_unidades": -1, "cambio_pct": -10}}}

    def test_conserva_varias_simulaciones(self):
        m = self.supply([("simular_escenario_ventas", json.dumps(self.escenario(c)))
                         for c in ("Electro", "Jardín")])
        salida = m.responder("Simulá para ambas categorías")
        self.assertIn("Electro", salida["respuesta"])
        self.assertIn("Jardín", salida["respuesta"])
        self.assertEqual(salida["estado"], "ok")

    def test_no_descarta_sql_al_hacer_una_simulacion(self):
        m = self.supply([("consultar_ventas", "Electro: 10 unidades.\nSQL: SELECT..."),
                         ("simular_escenario_ventas", json.dumps(self.escenario("Electro")))])
        salida = m.responder("Compará histórico y escenario")
        self.assertIn("Electro: 10 unidades", salida["respuesta"])
        self.assertIn("Base predicha", salida["respuesta"])

    def test_no_exporta_metricas_al_handoff(self):
        salida = self.supply([("consultar_ventas", "Electro: 12345 unidades.\nSQL: SELECT...")]).responder("Categoría líder")
        self.assertEqual(salida["compartible"], {"Marketing": {"categoria": "Electro"}})
        self.assertNotIn("12345", json.dumps(salida["compartible"]))

    def test_varias_predicciones_no_pierden_la_primera(self):
        resultados = [("predecir_ventas_semana", json.dumps({"semana": "2026-12-07",
            "region": "Cuyo", "categoria": categoria, "unidades_predichas": unidades}))
            for categoria, unidades in (("Electro", 10), ("Jardín", 20))]
        salida = self.supply(resultados).responder("Predecí ambas categorías")
        self.assertIn("Electro", salida["respuesta"])
        self.assertIn("Jardín", salida["respuesta"])


class RRHHContratosTests(unittest.TestCase):
    def test_varias_simulaciones_se_conservan(self):
        m, _ = funciones("etapa2/rrhh/agentes.py", {"_respuesta_escenario"})
        salida = m._respuesta_escenario({"messages": [
            SimpleNamespace(type="tool", name="simular_escenario", content="Escenario: sueldo +5%"),
            SimpleNamespace(type="tool", name="simular_escenario", content="Escenario: horas extra -20%") ]})
        self.assertIn("sueldo +5%", salida)
        self.assertIn("horas extra -20%", salida)


if __name__ == "__main__":
    unittest.main()
