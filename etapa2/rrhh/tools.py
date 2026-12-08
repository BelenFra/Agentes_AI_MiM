"""
tools.py (RRHH): las tools que usa el agente de Recursos Humanos.

Por ahora:
- buscar_en_manual: RAG sobre datos/etapa2/manual_politicas_rrhh.pdf (políticas de la empresa).
- consultar_empleados: un agente SQL (SQLDatabaseToolkit) sobre empleados.csv, pasado a SQLite
  en etapa2/rrhh/empleados.db y abierto en solo lectura.

- empleados_en_riesgo, factores_de_renuncia y simular_escenario: el modelo de attrition
  (predecir, interpretar y simular). Se entrena aparte con entrenar_attrition.py.

Mínimo privilegio: este archivo solo lee datos de RRHH (el manual y empleados.csv), y la base
se abre en solo lectura.

Prueba rápida, sin LLM (desde la raíz del repo):
    python -m etapa2.rrhh.tools
Prueba de las tools del modelo de attrition, sin LLM:
    python -m etapa2.rrhh.tools modelo
Prueba del agente SQL con la consulta 3 (gasta cupo de Groq):
    python -m etapa2.rrhh.tools sql
"""

from pathlib import Path
from typing import Literal

import numpy as np
import pandas as pd
from groq import BadRequestError
from langchain_core.tools import tool

from common.config import RUTA_DATOS, crear_llm
from common.trazabilidad import invocar_observado, registrar
from common.rag import buscar, cargar_o_crear_indice
from etapa2.rrhh.ml_utils import aplicar_escenario, cargar_modelo
from etapa2.rrhh.sql_utils import (abrir_solo_lectura, crear_agente_sql, crear_base_sqlite,
                                   respuesta_con_sql)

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

def invocar(agente, texto: str, intentos: int = 2):
    # Copia de invocar() de etapa1/agentes.py (anotada en "Pendiente de unificar -> Otros").
    # Llama a un agente con un único mensaje y devuelve (respuesta, resultado completo).
    # gpt-oss a veces arma mal el nombre de una tool (Groq responde 400 "tool_use_failed") o
    # devuelve una respuesta vacía. Reintentar suele alcanzar.
    for intento in range(1, intentos + 1):
        try:
            resultado = invocar_observado(agente, {"messages": [{"role": "user", "content": texto}]},
                                         "sql.empleados" if agente is agente_sql else "rrhh")
        except BadRequestError as error:
            if "tool_use_failed" not in str(error) or intento == intentos:
                raise
            registrar("reintento", agente="rrhh_o_sql_empleados", intento=intento, motivo="tool_use_failed")
            continue
        respuesta = resultado["messages"][-1].content
        if isinstance(respuesta, str) and respuesta.strip():
            return respuesta, resultado
        if intento < intentos:
            registrar("reintento", agente="rrhh_o_sql_empleados", intento=intento, motivo="respuesta_vacia")
    raise ValueError("El agente de RRHH no produjo una respuesta de texto")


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
    _, resultado = invocar(agente_sql, pregunta)
    return respuesta_con_sql(resultado)


# --------------------------------------------------------------------------
# 3. Modelo de attrition: predecir, interpretar y simular
# --------------------------------------------------------------------------
# El modelo se entrena aparte (python -m etapa2.rrhh.entrenar_attrition) y acá solo se carga.
# Es una regresión logística dentro de un Pipeline: recibe las columnas originales del CSV.

MODELO_ATTRITION = cargar_modelo(CARPETA / "modelo_attrition.joblib")
_PIPELINE = MODELO_ATTRITION["modelo"]
_VARIABLES = MODELO_ATTRITION["variables"]
UMBRAL_RIESGO = 0.6   # decisión de Belén (ver DECISIONES.md); las tools lo reciben como parámetro.
# Si se cambia, cambiarlo también en entrenar_attrition.py (se usa para las métricas del informe).

# Empleados que siguen en la empresa: son a los que tiene sentido calcularles el riesgo.
_EMPLEADOS = pd.read_csv(RUTA_DATOS / "etapa2" / "empleados.csv")
ACTIVOS = _EMPLEADOS[_EMPLEADOS["renuncio"] == "No"].reset_index(drop=True)

# Variables que se pueden simular, con su unidad y sus límites posibles. Los límites evitan
# escenarios imposibles (satisfacción 6 sobre 5, horas extra negativas).
VARIABLES_SIMULABLES = {
    "sueldo_vs_mercado_pct": ("puntos porcentuales contra el mercado", -100, None),
    "sueldo_bruto": ("pesos", 0, None),
    "meses_sin_aumento": ("meses", 0, None),
    "horas_extra_mes": ("horas por mes", 0, None),
    "satisfaccion_clima": ("puntos (escala 1 a 5)", 1, 5),
    "capacitaciones_ultimo_anio": ("capacitaciones por año", 0, None),
    "ultima_evaluacion": ("puntos (escala 1 a 5)", 1, 5),
    "distancia_km": ("km", 0, None),
    "antiguedad_anios": ("años", 0, None),
}
VariableSimulable = Literal[tuple(VARIABLES_SIMULABLES)]
VariableDelModelo = Literal[tuple(["todas"] + _VARIABLES)]

NOMBRES = {   # para que las respuestas hablen en castellano y no con nombres de columna
    "sueldo_vs_mercado_pct": "sueldo contra el mercado", "satisfaccion_clima": "satisfacción con el clima",
    "meses_sin_aumento": "meses sin aumento", "horas_extra_mes": "horas extra por mes",
    "antiguedad_anios": "antigüedad", "capacitaciones_ultimo_anio": "capacitaciones en el último año",
    "distancia_km": "distancia al trabajo", "ultima_evaluacion": "última evaluación",
    "sueldo_bruto": "sueldo bruto", "area": "área", "centro": "centro", "nivel": "nivel",
    "modalidad": "modalidad",
}


# Rango de cada variable en los datos con que se entrenó el modelo. Fuera de ese rango, el modelo
# extrapola: una regresión logística sigue la misma tendencia sin límite, aunque en la realidad el
# efecto se aplane. Las simulaciones avisan cuando un escenario saca empleados de este rango.
RANGOS_ENTRENAMIENTO = {var: (_EMPLEADOS[var].min(), _EMPLEADOS[var].max())
                        for var in MODELO_ATTRITION["numericas"]}


def probabilidades(datos: pd.DataFrame):
    """Probabilidad de renuncia (0 a 1) de cada fila, según el modelo."""
    return _PIPELINE.predict_proba(datos[_VARIABLES])[:, 1]


def validar_umbral(umbral: float) -> tuple[float | None, str]:
    """Devuelve (umbral entre 0 y 1, aclaración) o (None, mensaje de error).

    Los errores se DEVUELVEN como texto, no se lanzan: si una tool lanza una excepción, corta al
    agente entero; si devuelve un mensaje, el LLM lo lee y puede corregir la llamada.
    El LLM a veces pasa el umbral como porcentaje ('70' por 70%): se interpreta así y se avisa."""
    if 1 < umbral <= 100:
        return umbral / 100, (f"El umbral {umbral:g} se interpretó como {umbral:g}% "
                              f"(el umbral va de 0 a 1).")
    if not 0 < umbral <= 1:
        return None, (f"Umbral inválido: {umbral:g}. Tiene que ser una probabilidad mayor que 0 y "
                      f"hasta 1 (por ejemplo, 0.7 para 70%).")
    return umbral, ""


@tool
def probabilidad_empleado(id_empleado: int, umbral: float = UMBRAL_RIESGO) -> dict:
    """Predice la probabilidad de renuncia de UN empleado activo por id_empleado.
    Devuelve sus datos observados y los factores globales del modelo, pero NO
    atribuciones locales: la importancia global no explica cuánto aporta cada
    variable a la probabilidad de esta persona."""
    fila = ACTIVOS.loc[ACTIVOS["id_empleado"] == id_empleado]
    if fila.empty:
        return {"error": "No hay un empleado activo con ese identificador."}
    persona = fila.iloc[0]
    importancia = MODELO_ATTRITION["metricas"]["importancia_permutacion_test"]
    principales = sorted(importancia, key=importancia.get, reverse=True)[:5]
    return {
        "id_empleado": id_empleado,
        "probabilidad_pct": round(100 * float(probabilidades(fila)[0]), 1),
        "umbral_pct": round(100 * umbral, 1),
        "datos_observados": {
            "area": persona["area"], "centro": persona["centro"],
            "sueldo_vs_mercado_pct": float(persona["sueldo_vs_mercado_pct"]),
            "satisfaccion_clima": float(persona["satisfaccion_clima"]),
            "meses_sin_aumento": int(persona["meses_sin_aumento"]),
            "horas_extra_mes": float(persona["horas_extra_mes"]),
            "antiguedad_anios": float(persona["antiguedad_anios"]),
        },
        "factores_globales": [NOMBRES[var] for var in principales],
        "limite": "No hay atribuciones individuales calculadas; estos factores "
                  "son importantes para el modelo en general, no aportes medidos "
                  "a la predicción de esta persona.",
    }


# Tope de la lista individual de empleados en riesgo. Todo lo que devuelve una tool entra en el
# contexto del LLM, y Groq rechaza un pedido si prompt + tools + resultados + max_tokens (4.096)
# pasan de 8.000 tokens. Por eso cada fila es corta (~60 caracteres; los factores van como
# promedios del grupo, no por persona): 60 filas son ~3.600 caracteres (~1.000 tokens).
# Con el umbral 0,6 son 57 empleados y entran todos; con umbrales más bajos (0,5 da 123) se
# muestran los 60 más altos y se avisa cuántos quedaron afuera.
MAXIMO_LISTA = 60


@tool
def empleados_en_riesgo(umbral: float = UMBRAL_RIESGO) -> str:
    """PREDECIR: usa el modelo de attrition (regresión logística entrenada con el histórico)
    para estimar la probabilidad de renuncia de cada empleado que sigue en la empresa, y
    devuelve cuántos están en riesgo, en qué áreas y centros, y la lista de esos empleados
    (de mayor a menor probabilidad, con sus datos principales).
    umbral: probabilidad desde la que se considera 'en riesgo', entre 0 y 1 (por defecto 0.6)."""
    umbral, aclaracion = validar_umbral(umbral)
    if umbral is None:
        return aclaracion
    cantidad = MAXIMO_LISTA
    prob = probabilidades(ACTIVOS)
    riesgo = ACTIVOS.assign(probabilidad=prob)[prob >= umbral]
    if riesgo.empty:
        return (f"{aclaracion} Ningún empleado activo supera una probabilidad de renuncia de "
                f"{umbral:.0%}. La más alta es {prob.max():.0%}.").strip()

    lineas = [aclaracion] if aclaracion else []
    lineas += [f"Empleados activos: {len(ACTIVOS)}. En riesgo (probabilidad >= {umbral:.0%}): "
              f"{len(riesgo)} ({len(riesgo) / len(ACTIVOS):.1%}).",
              "Por área: " + ", ".join(f"{k} {v}" for k, v in riesgo["area"].value_counts().items()),
              "Por centro: " + ", ".join(f"{k} {v}" for k, v in riesgo["centro"].value_counts().items()),
              "Promedios del grupo en riesgo vs. resto de los activos:"]
    resto = ACTIVOS[prob < umbral]
    for var in ["sueldo_vs_mercado_pct", "satisfaccion_clima", "meses_sin_aumento", "horas_extra_mes"]:
        lineas.append(f"- {NOMBRES[var]}: {riesgo[var].mean():.1f} vs. {resto[var].mean():.1f}")
    if len(riesgo) <= cantidad:
        lineas.append(f"Lista completa ({len(riesgo)} empleados), de mayor a menor probabilidad "
                      f"(id | área | centro | nivel | probabilidad):")
    else:
        lineas.append(f"Los {cantidad} casos más altos (quedan {len(riesgo) - cantidad} más; "
                      f"para ver menos casos, subí el umbral) (id | área | centro | nivel | "
                      f"probabilidad):")
    for fila in riesgo.sort_values("probabilidad", ascending=False).head(cantidad).itertuples():
        lineas.append(f"- {fila.id_empleado} | {fila.area} | {fila.centro} | {fila.nivel} | "
                      f"{fila.probabilidad:.0%}")
    return "\n".join(lineas)


@tool
def factores_de_renuncia(variable: VariableDelModelo = "todas") -> str:
    """INTERPRETAR: explica qué variables pesan en la probabilidad de renuncia según el modelo
    de attrition, ordenadas de mayor a menor peso, y en qué sentido (si la suben o la bajan).
    Usala cuando pregunten qué factores explican las renuncias o por qué renuncia la gente.
    variable: 'todas' (por defecto) para el ranking completo, o el nombre de una variable para
    explicar solo esa (ej.: 'distancia_km')."""
    metricas = MODELO_ATTRITION["metricas"]
    importancia = metricas["importancia_permutacion_test"]   # caída del AUC al mezclar la variable
    posiciones = {var: n for n, var in enumerate(importancia, start=1)}
    elegidas = list(importancia) if variable == "todas" else [variable]
    preprocesar = _PIPELINE.named_steps["preprocesar"]
    coef = pd.Series(_PIPELINE.named_steps["modelo"].coef_[0],
                     index=preprocesar.get_feature_names_out())
    escalador = preprocesar.named_transformers_["numericas"]
    desvios = dict(zip(MODELO_ATTRITION["numericas"], escalador.scale_))

    lineas = [f"Modelo: regresión logística, AUC {metricas['comparacion']['regresion_logistica']['auc_test']} "
              f"en datos de prueba. Factores de mayor a menor peso, de {len(importancia)} variables "
              f"(importancia = cuánto empeora el AUC del modelo si esa variable se mezcla al azar; "
              f"menos de 0.005 es un peso bajo: casi no suma una vez que el modelo tiene las "
              f"demás variables, aunque por sí sola pueda mostrar diferencias):"]
    for var in elegidas:
        n, peso = posiciones[var], importancia[var]
        etiqueta = f"{n}. {NOMBRES[var]} (importancia {peso:.3f}{', peso bajo' if peso < 0.005 else ''})"
        if var in desvios:
            c = coef[f"numericas__{var}"]
            sentido = "más alto -> MÁS renuncias" if c > 0 else "más alto -> MENOS renuncias"
            # Efecto de subir un desvío estándar: las chances (odds) se multiplican por e^coef
            unidad = VARIABLES_SIMULABLES[var][0]
            efecto = (f"subirla {desvios[var]:.1f} {unidad} multiplica las chances de "
                      f"renunciar por {np.exp(c):.2f}")
            lineas.append(f"{etiqueta}: {sentido}; {efecto}.")
        else:   # categórica: se muestran las categorías que más suben y más bajan
            cats = coef[coef.index.str.startswith(f"categoricas__{var}_")]
            cats.index = cats.index.str.replace(f"categoricas__{var}_", "", regex=False)
            lineas.append(f"{etiqueta}: más riesgo en {cats.idxmax()}, menos en {cats.idxmin()}.")
    return "\n".join(lineas)


@tool
def simular_escenario(variable: VariableSimulable, cambio: float,
                      tipo: Literal["puntos", "porcentaje"] = "puntos",
                      umbral: float = UMBRAL_RIESGO) -> str:
    """SIMULAR: cambia UNA variable para todos los empleados activos y compara, con el modelo
    de attrition, la probabilidad de renuncia y la cantidad de empleados en riesgo antes y
    después. Sirve para cualquier '¿qué pasa si...?' sobre una variable.
    variable: la variable a cambiar.
    cambio: cuánto cambia (positivo sube, negativo baja). Ej.: 10, -5, 20.
    tipo: 'puntos' suma el cambio (ej.: +10 puntos de sueldo_vs_mercado_pct, -5 horas extra);
          'porcentaje' cambia en % (ej.: sueldo_bruto +10%).
    umbral: probabilidad desde la que se considera 'en riesgo', entre 0 y 1 (por defecto 0.6).
    Ejemplo: 'acercar los sueldos 10 puntos al mercado' = variable='sueldo_vs_mercado_pct',
    cambio=10, tipo='puntos'."""
    umbral, aclaracion = validar_umbral(umbral)
    if umbral is None:
        return aclaracion
    if cambio == 0:
        return "El cambio es 0: no hay nada que simular. Indicá cuánto cambia la variable."
    if tipo == "porcentaje" and cambio <= -100:
        return (f"Una baja de {abs(cambio):g}% deja la variable en 0 o negativa: no es un "
                f"escenario posible. Usá una baja menor a 100%.")
    unidad, minimo, maximo = VARIABLES_SIMULABLES[variable]
    aclaraciones = [aclaracion] if aclaracion else []

    if variable == "sueldo_vs_mercado_pct" and cambio > 0:
        # "Acercar al mercado" (decisión de Belén): nadie pasa de 0 y quien ya cobraba por
        # encima del mercado queda igual.
        maximo = 0
        aclaraciones.append("Se acerca el sueldo al mercado sin superarlo: nadie pasa de 0 y "
                            "quien ya cobraba por encima del mercado no cambia.")
    nuevos = aplicar_escenario(ACTIVOS, variable, cambio, tipo, minimo=minimo, maximo=maximo)
    sin_limites = aplicar_escenario(ACTIVOS, variable, cambio, tipo)
    if variable != "sueldo_vs_mercado_pct" or cambio < 0:   # el tope en 0 ya está explicado arriba
        topados = (nuevos[variable] != sin_limites[variable]).sum()
        if topados:
            limite = maximo if cambio > 0 else minimo
            aclaraciones.append(f"{topados} empleados llegaron al límite posible de la variable "
                                f"({limite:g}) y quedaron ahí.")

    if variable == "sueldo_bruto":
        # Si cambia el sueldo, también cambia la posición contra el mercado (el mercado no cambia):
        # mercado = sueldo / (1 + pct/100). Sin esto el modelo no vería el aumento, porque el
        # sueldo bruto casi no pesa una vez que está sueldo_vs_mercado_pct.
        mercado = ACTIVOS["sueldo_bruto"] / (1 + ACTIVOS["sueldo_vs_mercado_pct"] / 100)
        nuevos["sueldo_vs_mercado_pct"] = (nuevos["sueldo_bruto"] / mercado - 1) * 100
        aclaraciones.append(f"{'Subir' if cambio > 0 else 'Bajar'} el sueldo bruto también "
                            f"{'mejora' if cambio > 0 else 'empeora'} el sueldo contra el mercado "
                            f"(se recalculó con el mismo valor de mercado).")

    # ¿El escenario saca empleados del rango de los datos de entrenamiento? (extrapolación)
    for var in {variable, "sueldo_vs_mercado_pct"} if variable == "sueldo_bruto" else {variable}:
        bajo, alto = RANGOS_ENTRENAMIENTO[var]
        afuera = ((nuevos[var] < bajo) | (nuevos[var] > alto)).sum()
        if afuera:
            aclaraciones.append(
                f"ATENCIÓN: {afuera} empleados ({afuera / len(ACTIVOS):.0%}) quedan fuera del rango "
                f"de {NOMBRES[var]} con que se entrenó el modelo ({bajo:g} a {alto:g}). Para ellos "
                f"el modelo extrapola y el resultado es poco confiable.")

    antes, despues = probabilidades(ACTIVOS), probabilidades(nuevos)
    riesgo_antes, riesgo_despues = antes >= umbral, despues >= umbral
    cambiados = (nuevos[variable] != ACTIVOS[variable]).sum()
    signo = "+" if cambio >= 0 else ""
    detalle_cambio = f"{signo}{cambio:g}%" if tipo == "porcentaje" else f"{signo}{cambio:g} {unidad}"

    return "\n".join([
        f"Escenario: {NOMBRES[variable]} {detalle_cambio}, aplicado a {len(ACTIVOS)} empleados "
        f"activos ({cambiados} cambian de valor).",
        *aclaraciones,
        f"Empleados en riesgo (probabilidad >= {umbral:.0%}): {riesgo_antes.sum()} antes -> "
        f"{riesgo_despues.sum()} después.",
        f"- Dejan de estar en riesgo: {(riesgo_antes & ~riesgo_despues).sum()}",
        f"- Pasan a estar en riesgo: {(~riesgo_antes & riesgo_despues).sum()}",
        f"Probabilidad media de renuncia de los activos: {antes.mean():.1%} -> {despues.mean():.1%}.",
        f"Renuncias esperadas entre los activos (suma de probabilidades): {antes.sum():.0f} -> "
        f"{despues.sum():.0f}.",
        "Es una estimación del modelo: muestra asociación en los datos históricos, no garantiza "
        "que el cambio cause ese efecto.",
    ])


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

    if "modelo" in sys.argv:
        # Tools del modelo de attrition, sin LLM (consulta 4 y otros escenarios)
        print(empleados_en_riesgo.invoke({"umbral": 0.7}), "\n")
        print(factores_de_renuncia.invoke({"variable": "todas"}), "\n")
        print(simular_escenario.invoke({"variable": "sueldo_vs_mercado_pct", "cambio": 10}), "\n")
        print(simular_escenario.invoke({"variable": "sueldo_bruto", "cambio": 10,
                                        "tipo": "porcentaje"}), "\n")
        print(simular_escenario.invoke({"variable": "satisfaccion_clima", "cambio": 1}))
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
