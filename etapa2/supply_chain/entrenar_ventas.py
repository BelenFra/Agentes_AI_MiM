"""Compara Ridge y LightGBM para ventas semanales; no usa Groq.

Desde la raíz: python -m etapa2.supply_chain.entrenar_ventas
Selecciona con 2025, evalúa una vez con 2026 y entrena el modelo entregable
con todo el histórico. El test nunca interviene en la elección.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd
from lightgbm import LGBMRegressor
from sklearn.compose import ColumnTransformer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, StandardScaler

from common.config import RUTA_DATOS
from etapa2.rrhh.ml_utils import guardar_modelo
from etapa2.supply_chain.modelo_ventas import (
    CATEGORICAS, NUMERICAS, VARIABLES, predecir, preparar_features,
)


CARPETA = Path(__file__).parent
RUTA_MODELO = CARPETA / "modelo_ventas.joblib"
RUTA_METRICAS = CARPETA / "metricas_ventas.json"
SEMILLA = 42


def armar_pipeline(nombre: str) -> Pipeline:
    preprocesar = ColumnTransformer([
        ("categoricas", OneHotEncoder(handle_unknown="ignore"), CATEGORICAS),
        ("numericas", StandardScaler(), NUMERICAS),
    ])
    if nombre == "ridge":
        regresor = Ridge(alpha=20.0)
    elif nombre == "lightgbm":
        regresor = LGBMRegressor(
            n_estimators=250, learning_rate=0.05, num_leaves=15,
            min_child_samples=40, random_state=SEMILLA, n_jobs=4, verbosity=-1,
        )
    else:
        raise ValueError(f"Modelo desconocido: {nombre}")
    return Pipeline([
        ("features", FunctionTransformer(preparar_features, validate=False)),
        ("preprocesar", preprocesar),
        ("modelo", regresor),
    ])


def metricas(y: pd.Series, pred: np.ndarray) -> dict:
    verdadero = y.to_numpy()
    return {
        "mae": round(float(mean_absolute_error(verdadero, pred)), 2),
        "rmse": round(float(np.sqrt(mean_squared_error(verdadero, pred))), 2),
        "wape_pct": round(float(100 * np.abs(verdadero - pred).sum() / verdadero.sum()), 2),
    }


def evaluar(modelo: Pipeline, datos: pd.DataFrame) -> dict:
    pred = predecir(modelo, datos)
    por_categoria = {
        categoria: metricas(datos.loc[mask, "unidades_vendidas"], pred[mask.to_numpy()])
        for categoria in sorted(datos["categoria"].unique())
        for mask in [datos["categoria"] == categoria]
    }
    mask_aires_cuyo = ((datos["categoria"] == "Aires acondicionados")
                       & (datos["region"] == "Cuyo")).to_numpy()
    return {
        **metricas(datos["unidades_vendidas"], pred),
        "por_categoria": por_categoria,
        "aires_cuyo": metricas(datos.loc[mask_aires_cuyo, "unidades_vendidas"], pred[mask_aires_cuyo]),
    }


def sensibilidad_cobre(modelo: Pipeline, datos: pd.DataFrame, maximo_entrenamiento: float) -> dict:
    originales = predecir(modelo, datos)
    escenario = datos[VARIABLES].copy()
    escenario["precio_cobre_usd_ton"] *= 1.20
    modificadas = predecir(modelo, escenario)
    resumen = {}
    for categoria in ("Electro", "Aires acondicionados"):
        mask = (datos["categoria"] == categoria).to_numpy()
        antes, despues = originales[mask].sum(), modificadas[mask].sum()
        resumen[categoria] = {
            "unidades_base": round(float(antes), 1),
            "unidades_cobre_mas_20pct": round(float(despues), 1),
            "cambio_pct": round(float(100 * (despues / antes - 1)), 2),
        }
    return {
        "maximo_cobre_entrenamiento": round(float(maximo_entrenamiento), 1),
        "fraccion_fuera_de_rango": round(float((escenario["precio_cobre_usd_ton"]
                                                > maximo_entrenamiento).mean()), 3),
        "categorias": resumen,
        "aviso": "Extrapolación predictiva fuera del soporte histórico, no efecto causal.",
    }


def main() -> None:
    datos = pd.read_csv(RUTA_DATOS / "etapa2" / "ventas.csv")
    datos = datos.sort_values(["semana", "region", "categoria"]).reset_index(drop=True)
    assert len(datos) == 7200 and not datos[VARIABLES + ["unidades_vendidas"]].isna().any().any()

    entrenamiento = datos[datos["semana"] < "2025-01-01"].reset_index(drop=True)
    validacion = datos[(datos["semana"] >= "2025-01-01")
                       & (datos["semana"] < "2026-01-01")].reset_index(drop=True)
    prueba = datos[datos["semana"] >= "2026-01-01"].reset_index(drop=True)
    assert all(not parte.empty for parte in (entrenamiento, validacion, prueba))

    comparacion = {}
    maximo_train = entrenamiento["precio_cobre_usd_ton"].max()
    for nombre in ("ridge", "lightgbm"):
        modelo = armar_pipeline(nombre).fit(
            entrenamiento[VARIABLES], entrenamiento["unidades_vendidas"]
        )
        comparacion[nombre] = {
            "validacion_2025": evaluar(modelo, validacion),
            "cobre_mas_20pct_validacion": sensibilidad_cobre(modelo, validacion, maximo_train),
        }

    elegido = min(comparacion, key=lambda n: comparacion[n]["validacion_2025"]["mae"])
    hasta_2025 = pd.concat([entrenamiento, validacion], ignore_index=True)
    modelo_test = armar_pipeline(elegido).fit(hasta_2025[VARIABLES], hasta_2025["unidades_vendidas"])
    resultado_test = evaluar(modelo_test, prueba)
    sensibilidad_test = sensibilidad_cobre(
        modelo_test, prueba, hasta_2025["precio_cobre_usd_ton"].max()
    )
    permutacion = permutation_importance(
        modelo_test, prueba[VARIABLES], prueba["unidades_vendidas"],
        scoring="neg_mean_absolute_error", n_repeats=5, random_state=SEMILLA,
    )
    importancia = dict(sorted(
        ((variable, round(float(valor), 2)) for variable, valor in
         zip(VARIABLES, permutacion.importances_mean)),
        key=lambda item: item[1], reverse=True,
    ))

    informe = {
        "modelo_elegido": elegido,
        "criterio": "Menor MAE en validación temporal 2025; 2026 no interviene en la selección.",
        "filas": {"entrenamiento_2023_2024": len(entrenamiento),
                   "validacion_2025": len(validacion), "prueba_2026": len(prueba)},
        "comparacion": comparacion,
        "test_2026": resultado_test,
        "cobre_mas_20pct_test": sensibilidad_test,
        "importancia_permutacion_test_aumento_mae": importancia,
        "variables": VARIABLES,
        "limitacion": "La validación temporal mide pronóstico histórico, no valida causalidad ni "
                      "precisión para cobre por encima del rango observado.",
    }
    # Después de evaluar, el entregable usa todas las semanas disponibles.
    final = armar_pipeline(elegido).fit(datos[VARIABLES], datos["unidades_vendidas"])
    guardar_modelo(final, RUTA_MODELO, tipo=elegido, variables=VARIABLES,
                   categoricas=CATEGORICAS, numericas=NUMERICAS, metricas=informe)
    with open(RUTA_METRICAS, "w", encoding="utf-8") as archivo:
        json.dump(informe, archivo, ensure_ascii=False, indent=2)

    print(json.dumps({
        "ganador": elegido,
        "validacion_2025": {n: r["validacion_2025"]["mae"] for n, r in comparacion.items()},
        "test_2026": resultado_test,
        "cobre_mas_20pct_validacion": {
            n: r["cobre_mas_20pct_validacion"] for n, r in comparacion.items()
        },
        "archivos": [RUTA_MODELO.name, RUTA_METRICAS.name],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
