"""
tools.py (RRHH): las tools que usa el agente de Recursos Humanos.

Por ahora:
- buscar_en_manual: RAG sobre datos/etapa2/manual_politicas_rrhh.pdf (políticas de la empresa).
- consultar_empleados: un agente SQL (SQLDatabaseToolkit) sobre empleados.csv, pasado a SQLite
  en etapa2/rrhh/empleados.db y abierto en solo lectura.

Después se suman las tools del modelo de attrition (predecir, interpretar y simular).

Mínimo privilegio: este archivo solo lee datos de RRHH (el manual y empleados.csv), y la base
se abre en solo lectura.

Prueba rápida, sin LLM (desde la raíz del repo):
    python -m etapa2.rrhh.tools
Prueba del agente SQL con la consulta 3 (gasta cupo de Groq):
    python -m etapa2.rrhh.tools sql
"""

from pathlib import Path

from groq import BadRequestError
from langchain_core.tools import tool

from common.config import RUTA_DATOS, crear_llm
from common.rag import buscar, cargar_o_crear_indice
from etapa2.rrhh.sql_utils import abrir_solo_lectura, crear_agente_sql, crear_base_sqlite

CARPETA = Path(__file__).parent

# --------------------------------------------------------------------------
# 1. Políticas de RRHH (RAG sobre el manual)
# --------------------------------------------------------------------------

# Se carga una sola vez, al importar el archivo. La primera vez arma el índice y lo guarda en
# esta carpeta (indice_rrhh.faiss y chunks_rrhh.json); las siguientes lo levanta del disco.
# Levantarlo del disco no carga el modelo de embeddings: eso pasa recién en la primera búsqueda
# (o antes, si main.py llama a precargar_modelo()).
INDICE_MANUAL, CHUNKS_MANUAL = cargar_o_crear_indice(
    RUTA_DATOS / "etapa2" / "manual_politicas_rrhh.pdf",
    CARPETA / "indice_rrhh.faiss",
    CARPETA / "chunks_rrhh.json",
)


@tool
def buscar_en_manual(consulta: str) -> str:
    """Busca en el manual de políticas de RRHH de Hornero y devuelve los fragmentos más
    parecidos a la consulta. Temas del manual: trabajo híbrido y remoto, reintegro de gastos
    (internet, equipamiento, viáticos), capacitación y posgrados, licencias especiales,
    beneficios y código de conducta.
    Usala SIEMPRE que pregunten por una política, un beneficio, un monto o un procedimiento
    de la empresa. Si la pregunta tiene varios temas (por ejemplo, días de remoto Y reintegro
    de internet), llamala una vez por tema.
    consulta: el tema a buscar, en pocas palabras (por ejemplo, 'reintegro de internet')."""
    fragmentos = buscar(INDICE_MANUAL, CHUNKS_MANUAL, consulta, k=3)
    return "\n\n---\n\n".join(f"[Fragmento {n}]\n{texto}"
                              for n, texto in enumerate(fragmentos, start=1))


# --------------------------------------------------------------------------
# Helper: invocar un agente con reintentos
# --------------------------------------------------------------------------

def invocar(agente, texto: str, intentos: int = 3):
    # Copia de invocar() de etapa1/agentes.py (anotada en "Pendiente de unificar -> Otros").
    # Llama a un agente con un único mensaje y devuelve (respuesta, resultado completo).
    # gpt-oss a veces arma mal el nombre de una tool (Groq responde 400 "tool_use_failed") o
    # devuelve una respuesta vacía. Reintentar suele alcanzar.
    for intento in range(1, intentos + 1):
        try:
            resultado = agente.invoke({"messages": [{"role": "user", "content": texto}]})
        except BadRequestError as error:
            if "tool_use_failed" not in str(error) or intento == intentos:
                raise
            continue
        respuesta = resultado["messages"][-1].content
        if respuesta.strip() or intento == intentos:
            return respuesta, resultado


# --------------------------------------------------------------------------
# 2. Preguntas exploratorias sobre empleados (agente SQL)
# --------------------------------------------------------------------------

def _preparar_empleados(datos):
    # renuncio viene como "Si"/"No" (sin tilde). En la base va como 1/0: así la tasa de renuncia
    # es AVG(renuncio) y el LLM no puede equivocarse escribiendo 'Sí' (daría 0 filas sin error).
    datos = datos.copy()
    datos["renuncio"] = (datos["renuncio"] == "Si").astype(int)
    return datos


# La base se arma una sola vez (si no existe) en esta carpeta, y se abre en solo lectura.
RUTA_DB = crear_base_sqlite(RUTA_DATOS / "etapa2" / "empleados.csv", CARPETA / "empleados.db",
                            tabla="empleados", preparar=_preparar_empleados)
DB_EMPLEADOS = abrir_solo_lectura(RUTA_DB)

DESCRIPCION_EMPLEADOS = """Tabla empleados: una fila por empleado (2.000), incluye los que renunciaron.
- id_empleado: identificador.
- area: Atención al cliente, Operaciones, Logística, Tecnología, Comercial y Marketing,
  Administración y Finanzas.
- centro: Oficina Central CABA, CD AMBA, CD Córdoba, CD Rosario, CD Mendoza, CD Tucumán
  (CD = centro de distribución).
- nivel: Junior, Semi Senior, Senior, Líder.
- modalidad: presencial, híbrido, remoto (en minúscula y con tilde).
- antiguedad_anios: años en la empresa.
- sueldo_bruto: sueldo bruto mensual en pesos.
- sueldo_vs_mercado_pct: diferencia porcentual del sueldo contra el mercado (-35 = 35% por debajo).
- meses_sin_aumento, horas_extra_mes, distancia_km (de la casa al trabajo).
- ultima_evaluacion y satisfaccion_clima: de 1 (peor) a 5 (mejor).
- capacitaciones_ultimo_anio: cantidad.
- renuncio: 1 = renunció, 0 = sigue en la empresa.
TASA DE RENUNCIA de un grupo = ROUND(AVG(renuncio) * 100, 1), en porcentaje. "Mayor tasa" se
ordena por esa tasa, no por la cantidad de renuncias. Mostrá también cuántos empleados tiene
el grupo."""

# Agente SQL: usa crear_llm("medium") porque llama tools (ver "Límites de Groq" en CLAUDE.md).
agente_sql = crear_agente_sql(crear_llm(esfuerzo="medium"), DB_EMPLEADOS, DESCRIPCION_EMPLEADOS)


@tool
def consultar_empleados(pregunta: str) -> str:
    """Responde preguntas exploratorias sobre los datos de los empleados de Hornero (área,
    centro, nivel, modalidad, antigüedad, sueldo, sueldo contra el mercado, meses sin aumento,
    horas extra, distancia, evaluación, capacitaciones, clima laboral y si renunció) con
    consultas SQL sobre la base de empleados.
    Usala para conteos, promedios, tasas de renuncia y comparaciones entre grupos (por
    ejemplo, '¿qué área tiene la mayor tasa de renuncia?').
    NO sirve para políticas de la empresa (para eso, buscar_en_manual).
    pregunta: la pregunta completa, en lenguaje natural."""
    respuesta, _ = invocar(agente_sql, pregunta)
    return respuesta


# --------------------------------------------------------------------------
# Prueba rápida, sin LLM
# --------------------------------------------------------------------------

if __name__ == "__main__":
    import sys
    import time

    sys.stdout.reconfigure(encoding="utf-8")   # para que la consola de Windows muestre los acentos

    if "sql" in sys.argv:
        # Prueba del agente SQL con la consulta 3 de la consigna. GASTA CUPO DE GROQ.
        # Esperado (calculado con pandas): Atención al cliente 40,0% y CD Córdoba 43,1%.
        inicio = time.perf_counter()
        respuesta, resultado = invocar(agente_sql,
                                       "¿Qué área tiene la mayor tasa de renuncia? ¿Y qué centro?")
        for msg in resultado["messages"]:
            for tc in getattr(msg, "tool_calls", None) or []:
                print(f"→ {tc['name']}: {tc['args']}")
        print(f"\n{respuesta}\n\n({time.perf_counter() - inicio:.1f} s)")
        sys.exit()

    # ---- Base SQLite, sin LLM ----
    print("Tablas:", DB_EMPLEADOS.get_usable_table_names())
    print("Área con mayor tasa:", DB_EMPLEADOS.run(
        "SELECT area, ROUND(AVG(renuncio)*100, 1) AS tasa, COUNT(*) AS n FROM empleados "
        "GROUP BY area ORDER BY tasa DESC LIMIT 1"))
    print("Centro con mayor tasa:", DB_EMPLEADOS.run(
        "SELECT centro, ROUND(AVG(renuncio)*100, 1) AS tasa, COUNT(*) AS n FROM empleados "
        "GROUP BY centro ORDER BY tasa DESC LIMIT 1"))
    # La base tiene que rechazar cualquier escritura
    try:
        DB_EMPLEADOS.run("DELETE FROM empleados")
        print("ERROR: la base aceptó un DELETE")
    except Exception as error:
        print("Solo lectura OK:", str(error).splitlines()[0])
    print("Filas después del DELETE:", DB_EMPLEADOS.run("SELECT COUNT(*) FROM empleados"))
    print()

    # ---- RAG del manual, sin LLM ----
    print(f"Índice del manual: {INDICE_MANUAL.ntotal} chunks\n")

    # Las dos partes de la consulta de prueba 2, más dos casos de otros temas
    consultas = [
        "cuántos días por semana se puede trabajar remoto",
        "cómo pedir el reintegro de internet",
        "licencia por mudanza",
        "regalos de proveedores",
    ]
    for consulta in consultas:
        inicio = time.perf_counter()
        resultado = buscar_en_manual.invoke({"consulta": consulta})
        print("=" * 70)
        print(f"CONSULTA: {consulta}  ({time.perf_counter() - inicio:.2f} s)")
        print(resultado[:900])
        print()
