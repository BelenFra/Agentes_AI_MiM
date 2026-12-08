"""Tools de Supply Chain: consultas exploratorias del histórico de ventas.

El agente SQL usa solo la base de ventas y la abre en modo de solo lectura.
Las tools de predicción, simulación e interpretación están en escenarios.py;
la integración del clima corresponde al paso siguiente.
"""

import ast
from pathlib import Path

from langchain_core.tools import tool

from common.config import RUTA_DATOS, crear_llm
from common.trazabilidad import invocar_observado
from etapa2.rrhh.sql_utils import (abrir_solo_lectura, crear_agente_sql, crear_base_sqlite,
                                   respuesta_con_sql)


CARPETA = Path(__file__).parent
RUTA_DB = crear_base_sqlite(
    RUTA_DATOS / "etapa2" / "ventas.csv", CARPETA / "ventas.db", tabla="ventas"
)
DB_VENTAS = abrir_solo_lectura(RUTA_DB)
CATEGORIAS_VENTAS = tuple(fila[0] for fila in ast.literal_eval(
    DB_VENTAS.run("SELECT DISTINCT categoria FROM ventas ORDER BY categoria")))

DESCRIPCION_VENTAS = """La tabla ventas tiene 7.200 filas: una por semana, región y categoría.
Son 200 semanas, desde 2023-01-02 hasta 2026-10-26. No contiene pronósticos futuros.
- semana: lunes de la semana, texto ISO AAAA-MM-DD. Para 2025, filtrar
  semana >= '2025-01-01' AND semana < '2026-01-01'.
- region: AMBA, Centro, Cuyo, Litoral, NOA o Patagonia. Respetar mayúsculas.
- categoria: Aires acondicionados, Calefacción, Cocina, Electro, Jardín o Muebles.
  Respetar tildes, espacios y mayúsculas; "aires" = 'Aires acondicionados'.
- temperatura_media_c: temperatura media semanal de esa región, en grados Celsius.
- lluvia_mm: lluvia de esa semana en la región, en milímetros.
- precio_cobre_usd_ton: precio del cobre en USD por tonelada.
- unidades_vendidas: unidades vendidas durante esa semana, no importe en dinero.
Para comparar ventas acumuladas entre categorías o regiones, usar
SUM(unidades_vendidas), no COUNT(*) ni AVG(unidades_vendidas).
Si preguntan qué categoría vendió más en un año y en qué región, primero sumar
por categoría en todo el país; después sumar por región SOLO la categoría ganadora.
No atribuir causalidad a temperatura, lluvia o cobre por una correlación SQL:
el modelo de ventas se encarga de interpretación y escenarios.
"""

agente_sql_ventas = crear_agente_sql(
    crear_llm(esfuerzo="medium"), DB_VENTAS, DESCRIPCION_VENTAS
)


@tool
def consultar_ventas(pregunta: str) -> str:
    """Responde preguntas exploratorias sobre el HISTÓRICO de ventas de Hornero
    con SQL de solo lectura: unidades por semana, año, categoría y región;
    comparaciones y promedios de ventas, temperatura, lluvia o precio del cobre.
    No predice ventas futuras ni simula cambios: esas tareas usan el modelo.
    pregunta: consulta completa en lenguaje natural sobre ventas históricas."""
    # La sección "SQL:" la arma el código con las consultas ejecutadas (ver respuesta_con_sql)
    resultado = invocar_observado(agente_sql_ventas,
                                  {"messages": [{"role": "user", "content": pregunta}]}, "agente_sql")
    return respuesta_con_sql(resultado)
