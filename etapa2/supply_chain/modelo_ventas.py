"""Variables y preprocesamiento del modelo de ventas de Supply Chain.

Esta función vive fuera del script de entrenamiento para que el Pipeline guardado
con joblib pueda cargarla desde la app y desde las tools de simulación.
"""

import numpy as np
import pandas as pd


CATEGORIAS = (
    "Aires acondicionados", "Calefacción", "Cocina", "Electro", "Jardín", "Muebles"
)
VARIABLES = [
    "semana", "region", "categoria", "temperatura_media_c", "lluvia_mm",
    "precio_cobre_usd_ton",
]
CATEGORICAS = ["categoria", "region", "categoria_region"]
FACTORES = ["temperatura_media_c", "lluvia_mm", "precio_cobre_usd_ton", "sin_semana", "cos_semana"]
NUMERICAS = FACTORES + [f"{factor}__{categoria}" for categoria in CATEGORIAS for factor in FACTORES]


def preparar_features(datos: pd.DataFrame) -> pd.DataFrame:
    """Convierte columnas originales en estacionalidad e interacciones por categoría.

    Mantiene las mismas entradas para predicción futura y simulaciones. Las hojas
    futuras deben llevar el lunes de la semana y clima/cobre de esa semana.
    """
    fechas = pd.to_datetime(datos["semana"], errors="raise")
    semana = fechas.dt.isocalendar().week.astype(float)
    angulo = 2 * np.pi * (semana - 1) / 52.18

    features = datos[["categoria", "region"]].copy()
    features["categoria_region"] = features["categoria"] + " | " + features["region"]
    for variable in ("temperatura_media_c", "lluvia_mm", "precio_cobre_usd_ton"):
        features[variable] = pd.to_numeric(datos[variable], errors="raise")
    features["sin_semana"] = np.sin(angulo)
    features["cos_semana"] = np.cos(angulo)

    for categoria in CATEGORIAS:
        indicador = (datos["categoria"] == categoria).astype(float)
        for factor in FACTORES:
            features[f"{factor}__{categoria}"] = features[factor] * indicador
    return features[CATEGORICAS + NUMERICAS]


def predecir(modelo, datos: pd.DataFrame) -> np.ndarray:
    """Predice unidades no negativas con las columnas originales del histórico."""
    return np.maximum(0, modelo.predict(datos[VARIABLES]))
