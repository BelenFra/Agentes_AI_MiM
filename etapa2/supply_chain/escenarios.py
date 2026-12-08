"""Predicción, interpretación y escenarios locales del modelo de ventas."""

from functools import lru_cache
from pathlib import Path

import pandas as pd
from langchain_core.tools import tool

from common.config import RUTA_DATOS
from etapa2.rrhh.ml_utils import aplicar_escenario, cargar_modelo
from etapa2.supply_chain.modelo_ventas import VARIABLES, predecir


CARPETA = Path(__file__).parent
RUTA_MODELO = CARPETA / "modelo_ventas.joblib"
RUTA_VENTAS = RUTA_DATOS / "etapa2" / "ventas.csv"
VARIABLES_ESCENARIO = ("temperatura_media_c", "lluvia_mm", "precio_cobre_usd_ton")


@lru_cache(maxsize=1)
def _modelo():
    return cargar_modelo(RUTA_MODELO)


@lru_cache(maxsize=1)
def _historico():
    return pd.read_csv(RUTA_VENTAS, parse_dates=["semana"])


def _clave(texto) -> str:
    """Minúsculas y sin tildes, para comparar nombres escritos por el LLM."""
    import unicodedata
    texto = unicodedata.normalize("NFKD", str(texto).strip().casefold())
    return "".join(c for c in texto if not unicodedata.combining(c))


def normalizar(valor: str, columna: str) -> str:
    """Devuelve el nombre exacto de la categoría o región como figura en ventas.csv.

    Prueba del 2026-12-07 (consulta 7 de la consigna): el LLM pasó la categoría con otra
    escritura, predecir_ventas_semana la rechazó y la excepción cortó al agente entero.
    Acepta mayúsculas, tildes y singular/plural ("aire acondicionado"); si no la reconoce,
    el error lista las opciones válidas para que el LLM corrija."""
    opciones = sorted(_historico()[columna].unique())
    buscado = _clave(valor)
    for opcion in opciones:
        clave = _clave(opcion)
        if buscado in (clave, clave.rstrip("s")) or buscado.replace("aire ", "aires ") + "s" == clave:
            return opcion
    raise ValueError(f"{columna} desconocida: {valor}. Opciones válidas: {opciones}")


def _filtrar_2026(categoria=None, region=None):
    datos = _historico()
    datos = datos.loc[datos["semana"].dt.year == 2026]
    if categoria is not None:
        datos = datos.loc[datos["categoria"] == normalizar(categoria, "categoria")]
    if region is not None:
        datos = datos.loc[datos["region"] == normalizar(region, "region")]
    if datos.empty:
        raise ValueError("No hay semanas de 2026 para ese filtro")
    return datos.copy()


def _resumen(datos, predicciones):
    tabla = datos[["categoria", "region"]].copy()
    tabla["prediccion"] = predicciones
    return tabla.groupby("categoria")["prediccion"].sum().round(1).to_dict()


def simular(variable: str, cambio: float, tipo: str = "porcentaje",
            categoria: str | None = None, region: str | None = None) -> dict:
    """Compara predicciones sobre las mismas semanas de 2026 antes y después del cambio."""
    if variable not in VARIABLES_ESCENARIO:
        raise ValueError(f"Variable no simulable: {variable}. Opciones: {VARIABLES_ESCENARIO}")
    if tipo not in ("porcentaje", "puntos"):
        raise ValueError("tipo debe ser 'porcentaje' o 'puntos'")
    datos = _filtrar_2026(categoria, region)
    modificados = aplicar_escenario(datos[VARIABLES], variable, cambio, tipo)
    if modificados[variable].lt(0).any() and variable in ("lluvia_mm", "precio_cobre_usd_ton"):
        raise ValueError(f"El escenario genera valores negativos para {variable}")
    modelo = _modelo()["modelo"]
    base = _resumen(datos, predecir(modelo, datos))
    nuevo = _resumen(datos, predecir(modelo, modificados))
    historico = _historico()
    minimo, maximo = float(historico[variable].min()), float(historico[variable].max())
    fuera = (modificados[variable] < minimo) | (modificados[variable] > maximo)
    categorias = {
        nombre: {
            "unidades_base": base[nombre], "unidades_escenario": nuevo[nombre],
            "diferencia_unidades": round(nuevo[nombre] - base[nombre], 1),
            "cambio_pct": round(100 * (nuevo[nombre] / base[nombre] - 1), 2) if base[nombre] else None,
        }
        for nombre in base
    }
    return {
        "periodo": f"{datos['semana'].min():%Y-%m-%d} a {datos['semana'].max():%Y-%m-%d}",
        "semanas": int(datos["semana"].nunique()), "filas": len(datos),
        "variable": variable, "cambio": cambio, "tipo": tipo,
        "rango_historico": [minimo, maximo],
        "filas_fuera_de_rango": int(fuera.sum()),
        "porcentaje_fuera_de_rango": round(100 * float(fuera.mean()), 1),
        "categorias": categorias,
        "advertencia": "Comparación de predicciones, no efecto causal. "
                       "Si hay valores fuera del rango histórico, la extrapolación es incierta.",
    }


@tool
def simular_escenario_ventas(variable: str, cambio: float, tipo: str = "porcentaje",
                             categoria: str | None = None, region: str | None = None) -> dict:
    """Simula cambios de temperatura_media_c, lluvia_mm o precio_cobre_usd_ton
    sobre semanas observadas de 2026. cambio=20, tipo='porcentaje' significa +20%.
    Devuelve unidades predichas base y escenario por categoría, diferencia y aviso
    de extrapolación. categoria y region son filtros opcionales."""
    try:
        return simular(variable, cambio, tipo, categoria, region)
    except ValueError as error:
        # Vuelve al LLM para que corrija, en vez de cortar al agente (ver normalizar()).
        return {"error": str(error)}


@tool
def predecir_ventas_semana(semana: str, region: str, categoria: str,
                           temperatura_media_c: float, lluvia_mm: float,
                           precio_cobre_usd_ton: float) -> dict:
    """Predice unidades para UNA semana (fecha del lunes ISO), región y categoría.
    Requiere clima y cobre estimados o conocidos de esa semana. No obtiene clima."""
    fecha = pd.Timestamp(semana)
    if fecha.weekday() != 0:
        raise ValueError("semana debe ser lunes")
    historico = _historico()
    region, categoria = normalizar(region, "region"), normalizar(categoria, "categoria")
    if lluvia_mm < 0 or precio_cobre_usd_ton < 0:
        raise ValueError("Lluvia y precio del cobre no pueden ser negativos")
    fila = pd.DataFrame([dict(semana=fecha, region=region, categoria=categoria,
                             temperatura_media_c=temperatura_media_c, lluvia_mm=lluvia_mm,
                             precio_cobre_usd_ton=precio_cobre_usd_ton)])
    fuera = {
        variable: [float(historico[variable].min()), float(historico[variable].max())]
        for variable in VARIABLES_ESCENARIO
        if not historico[variable].min() <= fila.at[0, variable] <= historico[variable].max()
    }
    return {"semana": semana, "region": region, "categoria": categoria,
            "unidades_predichas": round(float(predecir(_modelo()["modelo"], fila)[0]), 1),
            "variables_fuera_de_rango": fuera,
            "advertencia": "Pronóstico predictivo, no garantía de ventas; "
                           "los valores fuera del rango histórico son especialmente inciertos."}


@tool
def interpretar_modelo_ventas() -> dict:
    """Explica qué variables tuvieron mayor importancia predictiva en el test 2026,
    las métricas del modelo y los límites de inferencia; no estima causalidad."""
    metricas = _modelo()["metricas"]
    return {"modelo": metricas["modelo_elegido"],
            "test_2026": {k: metricas["test_2026"][k] for k in ("mae", "wape_pct")},
            "importancia_permutacion_aumento_mae": metricas["importancia_permutacion_test_aumento_mae"],
            "lectura": "Mayor aumento del MAE al permutar = mayor aporte predictivo en test, "
                       "sumando todas las categorías. No indica dirección ni efecto causal. "
                       "La semana incluye estacionalidad.",
            "sensibilidad_por_categoria": sensibilidad_por_categoria(),
            "lectura_sensibilidad": "Cambio % de las unidades predichas de 2026 si la variable sube "
                                    "un desvío estándar histórico, con lo demás igual. El signo da "
                                    "el sentido; compara predicciones, no prueba causalidad.",
            "limite": metricas["limitacion"]}


@lru_cache(maxsize=1)
def sensibilidad_por_categoria() -> dict:
    """Sentido y tamaño del efecto de cada variable de clima/cobre, por categoría.

    La importancia global suma todas las categorías y esconde que el cobre pesa mucho en
    Electro y casi nada en el resto (2026-12-07: cobre 0,79 de importancia global, pero +20%
    de cobre baja Electro 17,5%). La consigna pide qué variables pesan "y en qué sentido":
    se calcula con la misma simulación que usa simular_escenario_ventas (+1 desvío)."""
    historico = _historico()
    resultado = {}
    for variable in VARIABLES_ESCENARIO:
        desvio = round(float(historico[variable].std()), 2)
        simulacion = simular(variable, desvio, "puntos")
        for categoria, datos in simulacion["categorias"].items():
            resultado.setdefault(categoria, {})[f"{variable} +{desvio}"] = datos["cambio_pct"]
    return resultado
