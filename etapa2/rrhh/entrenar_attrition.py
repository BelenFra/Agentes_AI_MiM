"""
entrenar_attrition.py: entrena el modelo que estima la probabilidad de que un empleado renuncie.

Se corre UNA vez, a mano (no lo usa la app). Desde la raíz del repo:
    python -m etapa2.rrhh.entrenar_attrition

Qué hace:
1. Lee datos/etapa2/empleados.csv. Target: renuncio ("Si" -> 1, "No" -> 0).
2. Separa 80% para entrenar y 20% para evaluar (estratificado: misma proporción de renuncias).
3. Compara dos modelos con el mismo preprocesamiento:
   - Regresión logística: interpretable (cada coeficiente dice cuánto y en qué sentido pesa).
   - LightGBM: árboles en serie (boosting), suele ganar en precisión pero se interpreta peor.
   Métricas: AUC con validación cruzada (5 partes) sobre el 80%, y AUC, matriz de confusión,
   precisión y recall sobre el 20% que el modelo nunca vio.
4. Vuelve a entrenar el modelo elegido con el 100% de los datos y lo guarda en
   etapa2/rrhh/modelo_attrition.joblib, junto con las métricas (metricas_attrition.json).

No gasta cupo de Groq: no usa el LLM.
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from sklearn.compose import ColumnTransformer
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (brier_score_loss, confusion_matrix, precision_score, recall_score,
                             roc_auc_score)
from sklearn.model_selection import StratifiedKFold, cross_val_score, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from common.config import RUTA_DATOS
from etapa2.rrhh.ml_utils import guardar_modelo

CARPETA = Path(__file__).parent
RUTA_MODELO = CARPETA / "modelo_attrition.joblib"
RUTA_METRICAS = CARPETA / "metricas_attrition.json"
SEMILLA = 42

# Variables que usa el modelo. id_empleado no (es un número de legajo, no explica nada).
CATEGORICAS = ["area", "centro", "nivel", "modalidad"]
NUMERICAS = ["antiguedad_anios", "sueldo_bruto", "sueldo_vs_mercado_pct", "meses_sin_aumento",
             "horas_extra_mes", "distancia_km", "ultima_evaluacion",
             "capacitaciones_ultimo_anio", "satisfaccion_clima"]
VARIABLES = CATEGORICAS + NUMERICAS

# Umbral para decir "en riesgo" (decisión de Belén: 0,7 el 2026-12-04, 0,6 desde el 2026-12-06,
# después de la validación extra). Tiene que ser igual al de tools.py. Acá solo se usa para reportar
# la matriz de confusión con ese corte; las tools lo reciben como parámetro.
UMBRAL_RIESGO = 0.6


def cargar_datos():
    datos = pd.read_csv(RUTA_DATOS / "etapa2" / "empleados.csv")
    y = (datos["renuncio"] == "Si").astype(int)   # ojo: "Si" sin tilde
    return datos[VARIABLES], y


def armar_pipeline(clasificador) -> Pipeline:
    # Pipeline = preprocesamiento + modelo en un solo objeto. Al guardarlo, se guarda todo junto:
    # después se le pasan las columnas originales y él solo las transforma igual que al entrenar.
    # - OneHotEncoder: cada categoría pasa a una columna 0/1 (area_Logística, area_Tecnología...).
    # - StandardScaler: resta la media y divide por el desvío. Así los coeficientes de la
    #   regresión logística se pueden comparar entre sí (si no, sueldo_bruto, en millones,
    #   tendría un coeficiente minúsculo aunque pese mucho).
    preprocesar = ColumnTransformer([
        ("categoricas", OneHotEncoder(handle_unknown="ignore"), CATEGORICAS),
        ("numericas", StandardScaler(), NUMERICAS),
    ])
    return Pipeline([("preprocesar", preprocesar), ("modelo", clasificador)])


MODELOS = {
    # Sin class_weight="balanced": así las probabilidades quedan calibradas (un 0,7 significa
    # ~70% de chances), que es lo que necesita el umbral de "en riesgo".
    "regresion_logistica": LogisticRegression(max_iter=2000),
    "lightgbm": LGBMClassifier(n_estimators=300, learning_rate=0.03, num_leaves=15,
                               min_child_samples=30, random_state=SEMILLA, verbose=-1),
}


def evaluar(pipeline, X_test, y_test) -> dict:
    prob = pipeline.predict_proba(X_test)[:, 1]
    resultado = {"auc_test": round(roc_auc_score(y_test, prob), 3),
                 "brier_test": round(brier_score_loss(y_test, prob), 3)}
    for umbral in (0.5, UMBRAL_RIESGO):
        pred = (prob >= umbral).astype(int)
        tn, fp, fn, tp = confusion_matrix(y_test, pred).ravel()
        resultado[f"umbral_{umbral}"] = {
            "matriz": {"verdaderos_negativos": int(tn), "falsos_positivos": int(fp),
                       "falsos_negativos": int(fn), "verdaderos_positivos": int(tp)},
            "precision": round(precision_score(y_test, pred, zero_division=0), 3),
            "recall": round(recall_score(y_test, pred), 3),
        }
    return resultado


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    X, y = cargar_datos()
    print(f"Datos: {len(X)} empleados, {y.sum()} renuncias ({y.mean():.1%})\n")

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, stratify=y, random_state=SEMILLA)
    folds = StratifiedKFold(n_splits=5, shuffle=True, random_state=SEMILLA)

    comparacion = {}
    for nombre, clasificador in MODELOS.items():
        pipeline = armar_pipeline(clasificador)
        auc_cv = cross_val_score(pipeline, X_train, y_train, cv=folds, scoring="roc_auc")
        pipeline.fit(X_train, y_train)
        comparacion[nombre] = {"auc_cv_media": round(auc_cv.mean(), 3),
                               "auc_cv_desvio": round(auc_cv.std(), 3),
                               **evaluar(pipeline, X_test, y_test)}
        print(f"=== {nombre} ===")
        print(json.dumps(comparacion[nombre], indent=2, ensure_ascii=False), "\n")

    # Elegimos la regresión logística salvo que LightGBM sea claramente mejor (+0,02 de AUC):
    # el agente tiene que EXPLICAR los factores, y en la logística cada coeficiente tiene signo.
    gana_lgbm = (comparacion["lightgbm"]["auc_cv_media"]
                 - comparacion["regresion_logistica"]["auc_cv_media"]) > 0.02
    elegido = "lightgbm" if gana_lgbm else "regresion_logistica"
    print(f"Modelo elegido: {elegido}\n")

    # Importancia por permutación sobre el test (sirve para los dos modelos): cuánto baja el AUC
    # si se mezclan al azar los valores de una variable. Si baja mucho, la variable importa.
    pipeline_test = armar_pipeline(MODELOS[elegido]).fit(X_train, y_train)
    perm = permutation_importance(pipeline_test, X_test, y_test, scoring="roc_auc",
                                  n_repeats=10, random_state=SEMILLA)
    importancia = (pd.Series(perm.importances_mean, index=VARIABLES)
                   .sort_values(ascending=False).round(4))
    print("Importancia por permutación (caída del AUC en test):")
    print(importancia.to_string(), "\n")

    # Modelo final: mismo pipeline, entrenado con TODOS los datos (ya sabemos cuánto rinde).
    final = armar_pipeline(MODELOS[elegido]).fit(X, y)

    metricas = {"modelo_elegido": elegido, "n_empleados": int(len(X)),
                "tasa_renuncia": round(float(y.mean()), 3), "comparacion": comparacion,
                "importancia_permutacion_test": importancia.to_dict()}
    guardar_modelo(final, RUTA_MODELO, tipo=elegido, categoricas=CATEGORICAS,
                   numericas=NUMERICAS, variables=VARIABLES, metricas=metricas)
    with open(RUTA_METRICAS, "w", encoding="utf-8") as f:
        json.dump(metricas, f, indent=2, ensure_ascii=False)
    print(f"Guardado: {RUTA_MODELO.name} y {RUTA_METRICAS.name}")

    if elegido == "regresion_logistica":
        nombres = final.named_steps["preprocesar"].get_feature_names_out()
        coef = pd.Series(final.named_steps["modelo"].coef_[0], index=nombres)
        print("\nCoeficientes (variables estandarizadas; + sube la prob. de renuncia):")
        print(coef.reindex(coef.abs().sort_values(ascending=False).index).round(3).to_string())


if __name__ == "__main__":
    np.random.seed(SEMILLA)
    main()
