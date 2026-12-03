"""
sql_utils.py (RRHH): CSV -> SQLite, conexión de solo lectura y agente SQL.

Las funciones son genéricas (no saben nada de empleados) a propósito: Supply Chain hace lo mismo
con ventas.csv, y al unificar este archivo pasa a common/sql_utils.py casi sin cambios.
Ver "Pendiente de unificar -> SQL" en CLAUDE.md.

Uso:
    from etapa2.rrhh.sql_utils import crear_base_sqlite, abrir_solo_lectura, crear_agente_sql
"""

import sqlite3
from pathlib import Path

import pandas as pd
from langchain.agents import create_agent
from langchain_community.agent_toolkits import SQLDatabaseToolkit
from langchain_community.utilities import SQLDatabase


def crear_base_sqlite(ruta_csv, ruta_db, tabla: str, preparar=None) -> Path:
    """Pasa un CSV a una tabla de SQLite. Si la base ya existe, no hace nada.

    preparar: función opcional que recibe el DataFrame y devuelve otro (por ejemplo, para pasar
    una columna Si/No a 1/0). El CSV original no se toca: datos/ es de solo lectura.
    Devuelve la ruta de la base."""
    ruta_db = Path(ruta_db)
    if not ruta_db.exists():
        datos = pd.read_csv(ruta_csv)
        if preparar is not None:
            datos = preparar(datos)
        with sqlite3.connect(ruta_db) as conexion:
            datos.to_sql(tabla, conexion, index=False)
    return ruta_db


def abrir_solo_lectura(ruta_db, sample_rows: int = 3) -> SQLDatabase:
    """Abre la base en modo SOLO LECTURA: cualquier INSERT, UPDATE, DELETE o DROP falla con
    'attempt to write a readonly database', aunque el LLM lo intente.

    mode=ro le pide a SQLite que no permita escrituras; uri=true hace que SQLite lea esos
    parámetros. sample_rows: cuántas filas de ejemplo ve el LLM junto con el esquema."""
    ruta = Path(ruta_db).resolve().as_posix()   # C:/Users/... (SQLite quiere barras normales)
    return SQLDatabase.from_uri(f"sqlite:///file:{ruta}?mode=ro&uri=true",
                                sample_rows_in_table_info=sample_rows)


def crear_agente_sql(llm, db: SQLDatabase, descripcion_datos: str):
    """Arma un agente SQL con las tools de SQLDatabaseToolkit.

    Para ahorrar llamadas al LLM (y cupo de Groq):
    - el esquema de las tablas va directo en el prompt, así el agente no gasta una llamada en
      listar tablas y otra en pedir el esquema;
    - se deja afuera sql_db_query_checker, que hace su propia llamada al LLM para revisar cada
      consulta. Si la consulta tiene un error, sql_db_query devuelve el error y el agente corrige.

    descripcion_datos: qué significa cada columna y cómo están codificados los valores."""
    toolkit = SQLDatabaseToolkit(db=db, llm=llm)
    tools = [t for t in toolkit.get_tools() if t.name != "sql_db_query_checker"]

    prompt = f"""Sos un analista de datos que responde preguntas con consultas SQL (SQLite).

ESQUEMA (con filas de ejemplo):
{db.get_table_info()}

QUÉ SIGNIFICA CADA COLUMNA:
{descripcion_datos}

CÓMO TRABAJAR:
- Escribí la consulta y ejecutala con sql_db_query. No hace falta pedir el esquema: está arriba.
- Solo consultas SELECT. La base es de solo lectura.
- Calculá en SQL (COUNT, AVG, GROUP BY, ORDER BY) y traé solo las filas necesarias (usá LIMIT).
- Si la consulta da error, corregila y volvé a ejecutarla.
- Si la pregunta tiene varias partes, resolvé cada una (podés hacer varias consultas).
- Respondé en español, breve, con los números que devolvió la base. Nunca inventes datos.
- Al final de la respuesta, copiá las consultas SQL que usaste, después de la línea "SQL:"."""

    return create_agent(model=llm, tools=tools, system_prompt=prompt)
