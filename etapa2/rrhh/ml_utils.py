"""
ml_utils.py (RRHH): utilidades de machine learning que no dependen del problema.

- guardar_modelo / cargar_modelo: el modelo entrenado y sus datos (variables, métricas) en un
  único archivo .joblib.
- aplicar_escenario: arma una copia de los datos con UNA variable cambiada, para simular
  "¿qué pasa si...?". Es la base de la tool general simular_escenario(variable, cambio).

Son genéricas a propósito: Supply Chain necesita lo mismo para el modelo de ventas, y al unificar
este archivo pasa a common/ml_utils.py. El ENTRENAMIENTO no va acá: clasificación (RRHH) y
regresión (ventas) son problemas distintos. Ver "Pendiente de unificar -> ML" en CLAUDE.md.
"""

from datetime import datetime
from pathlib import Path

import joblib
import pandas as pd


def guardar_modelo(modelo, ruta, **metadatos) -> Path:
    """Guarda el modelo (un Pipeline de scikit-learn) junto con metadatos: las variables que
    usa, las métricas de validación, etc. Todo va en un diccionario dentro del .joblib, así
    quien lo carga sabe con qué columnas llamarlo."""
    ruta = Path(ruta)
    joblib.dump({"modelo": modelo, "fecha": datetime.now().isoformat(timespec="seconds"),
                 **metadatos}, ruta)
    return ruta


def cargar_modelo(ruta) -> dict:
    """Devuelve el diccionario que guardó guardar_modelo: {'modelo': ..., 'fecha': ..., ...}."""
    ruta = Path(ruta)
    if not ruta.exists():
        raise FileNotFoundError(f"No existe {ruta}. Hay que entrenar el modelo primero.")
    return joblib.load(ruta)


def aplicar_escenario(datos: pd.DataFrame, variable: str, cambio: float,
                      tipo: str = "puntos", minimo=None, maximo=None) -> pd.DataFrame:
    """Devuelve una COPIA de los datos con una variable numérica cambiada.

    tipo='puntos':     suma `cambio` (ej.: +10 puntos de sueldo_vs_mercado_pct, -5 horas extra).
    tipo='porcentaje': multiplica por (1 + cambio/100) (ej.: cobre +20%).
    minimo / maximo:   topes opcionales. Solo se aplican a las filas que el cambio movió:
                       si una fila ya estaba fuera del tope, queda como estaba (nunca empeora).
    """
    if variable not in datos.columns:
        raise ValueError(f"La variable '{variable}' no existe. Opciones: {list(datos.columns)}")
    if tipo not in ("puntos", "porcentaje"):
        raise ValueError("tipo tiene que ser 'puntos' o 'porcentaje'")

    nuevos = datos.copy()
    original = nuevos[variable]
    cambiado = original + cambio if tipo == "puntos" else original * (1 + cambio / 100)
    if maximo is not None:
        # Si subimos: no pasar del máximo, pero si alguien ya estaba arriba, no bajarlo
        cambiado = cambiado.where(cambiado <= maximo, original.clip(lower=maximo))
    if minimo is not None:
        cambiado = cambiado.where(cambiado >= minimo, original.clip(upper=minimo))
    nuevos[variable] = cambiado
    return nuevos
