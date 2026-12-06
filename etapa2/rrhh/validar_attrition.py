"""
validar_attrition.py: validación extra del modelo de attrition, para el informe.

Se corre a mano, después de entrenar (no lo usa la app ni gasta cupo de Groq):
    python -m etapa2.rrhh.validar_attrition

Responde cinco preguntas sobre el modelo:
1. CALIBRACIÓN: cuando el modelo dice "70%", ¿renuncia ~70% de esa gente?
2. UMBRAL: qué precisión, recall y F1 da cada umbral, y cuál maximiza F1.
3. ESTABILIDAD: con 20 particiones train/test distintas, ¿el AUC y los factores principales se
   mantienen, o el resultado dependía de la partición que tocó?
4. CUÁNTO APORTA CADA FACTOR SOLO: AUC de un modelo con una sola variable vs. con todas.
5. SESGO DE EVALUAR CON DATOS VISTOS: cuántos empleados en riesgo da el modelo final (que vio a
   todos los empleados al entrenar) vs. predicciones "fuera de muestra" (cada empleado predicho
   por un modelo que no lo vio).

Para que todo sea honesto, las métricas salen de predicciones FUERA DE MUESTRA: validación cruzada
de 5 partes sobre los 2.000 empleados (cross_val_predict). Cada empleado recibe la probabilidad
de un modelo entrenado sin él.

Salidas (en esta carpeta):
- validacion_attrition.json: todos los números.
- validacion_attrition.md: tablas listas para copiar al informe.
- validacion_attrition.png: gráficos (solo si está instalado matplotlib).
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, f1_score, precision_score, recall_score, roc_auc_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict, train_test_split

from etapa2.rrhh.entrenar_attrition import (CATEGORICAS, NUMERICAS, MODELOS, UMBRAL_RIESGO,
                                            VARIABLES, armar_pipeline, cargar_datos)
from etapa2.rrhh.ml_utils import cargar_modelo

CARPETA = Path(__file__).parent
SEMILLA = 42
N_PARTICIONES = 20
TOP_ESPERADO = {"sueldo_vs_mercado_pct", "satisfaccion_clima", "meses_sin_aumento", "horas_extra_mes"}


def calibracion(y, prob) -> list[dict]:
    tramos = pd.cut(prob, [0, .1, .2, .3, .4, .5, .6, .7, .8, 1.0], include_lowest=True)
    tabla = pd.DataFrame({"y": y.values, "prob": prob, "tramo": tramos}).groupby(
        "tramo", observed=True).agg(empleados=("y", "size"), prob_media=("prob", "mean"),
                                    tasa_real=("y", "mean"))
    return [{"tramo": str(t), "empleados": int(f.empleados), "prob_media": round(f.prob_media, 3),
             "tasa_real": round(f.tasa_real, 3)} for t, f in tabla.iterrows()]


def umbrales(y, prob, prob_activos_oof) -> list[dict]:
    filas = []
    for u in np.arange(0.20, 0.851, 0.05):
        pred = prob >= u
        filas.append({"umbral": round(u, 2),
                      "precision": round(precision_score(y, pred, zero_division=0), 3),
                      "recall": round(recall_score(y, pred), 3),
                      "f1": round(f1_score(y, pred), 3),
                      "activos_en_riesgo": int((prob_activos_oof >= u).sum())})
    return filas


def estabilidad(X, y) -> dict:
    aucs = {"regresion_logistica": [], "lightgbm": []}
    top4_iguales, rankings = 0, []
    for semilla in range(N_PARTICIONES):
        X_tr, X_te, y_tr, y_te = train_test_split(X, y, test_size=0.2, stratify=y,
                                                  random_state=semilla)
        for nombre in aucs:
            modelo = armar_pipeline(MODELOS[nombre]).fit(X_tr, y_tr)
            aucs[nombre].append(roc_auc_score(y_te, modelo.predict_proba(X_te)[:, 1]))
            if nombre == "regresion_logistica":
                perm = permutation_importance(modelo, X_te, y_te, scoring="roc_auc", n_repeats=5,
                                              random_state=semilla)
                orden = pd.Series(perm.importances_mean, index=VARIABLES).sort_values(ascending=False)
                rankings.append(list(orden.index))
                top4_iguales += set(orden.index[:4]) == TOP_ESPERADO
    puesto_medio = pd.DataFrame([{v: r.index(v) + 1 for v in VARIABLES} for r in rankings]).mean()
    return {
        "particiones": N_PARTICIONES,
        "auc": {n: {"media": round(np.mean(a), 3), "desvio": round(np.std(a), 3),
                    "min": round(min(a), 3), "max": round(max(a), 3)} for n, a in aucs.items()},
        "logistica_gana_en": int(sum(l > g for l, g in zip(aucs["regresion_logistica"],
                                                            aucs["lightgbm"]))),
        "top4_igual_en": int(top4_iguales),
        "puesto_medio_por_variable": puesto_medio.sort_values().round(1).to_dict(),
    }


def una_variable(X, y, folds) -> dict:
    resultado = {}
    for var in ["sueldo_vs_mercado_pct", "satisfaccion_clima", "meses_sin_aumento",
                "horas_extra_mes", "area"]:
        if var in CATEGORICAS:
            datos = pd.get_dummies(X[[var]])
        else:
            datos = X[[var]]
        prob = cross_val_predict(LogisticRegression(max_iter=2000), datos, y, cv=folds,
                                 method="predict_proba")[:, 1]
        resultado[var] = round(roc_auc_score(y, prob), 3)
    return resultado


def tabla_md(filas: list[dict], columnas: dict) -> str:
    cabecera = "| " + " | ".join(columnas.values()) + " |"
    separador = "|" + "---|" * len(columnas)
    cuerpo = ["| " + " | ".join(str(f[c]) for c in columnas) + " |" for f in filas]
    return "\n".join([cabecera, separador, *cuerpo])


def graficos(resultado: dict, ruta: Path) -> bool:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return False
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 4.2))
    cal = resultado["calibracion"]
    ax1.plot([0, 1], [0, 1], "--", color="#999", label="Calibración perfecta")
    ax1.plot([c["prob_media"] for c in cal], [c["tasa_real"] for c in cal], "o-", color="#2a6f97",
             label="Modelo")
    ax1.set(xlabel="Probabilidad que da el modelo", ylabel="Tasa real de renuncia",
            title="Calibración (predicciones fuera de muestra)", xlim=(0, 1), ylim=(0, 1))
    ax1.legend()
    umb = resultado["umbrales"]
    xs = [u["umbral"] for u in umb]
    for clave, color, nombre in [("precision", "#2a6f97", "Precisión"),
                                 ("recall", "#e07a5f", "Recall"), ("f1", "#3d405b", "F1")]:
        ax2.plot(xs, [u[clave] for u in umb], "o-", color=color, label=nombre, markersize=3)
    ax2.axvline(UMBRAL_RIESGO, color="#999", linestyle="--", label=f"Umbral elegido ({UMBRAL_RIESGO})")
    ax2.set(xlabel="Umbral", ylabel="Valor", title="Precisión, recall y F1 según el umbral",
            ylim=(0, 1))
    ax2.legend()
    fig.tight_layout()
    fig.savefig(ruta, dpi=150)
    return True


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    X, y = cargar_datos()
    folds = StratifiedKFold(n_splits=5, shuffle=True, random_state=SEMILLA)
    logistica = armar_pipeline(MODELOS["regresion_logistica"])

    print("Calculando predicciones fuera de muestra (validación cruzada de 5 partes)...")
    prob = cross_val_predict(logistica, X, y, cv=folds, method="predict_proba")[:, 1]
    activos = (y == 0).values
    prob_final = cargar_modelo(CARPETA / "modelo_attrition.joblib")["modelo"].predict_proba(X)[:, 1]

    resultado = {
        "auc_fuera_de_muestra": round(roc_auc_score(y, prob), 3),
        "brier_fuera_de_muestra": round(brier_score_loss(y, prob), 3),
        "calibracion": calibracion(y, prob),
        "umbrales": umbrales(y, prob, prob[activos]),
        "sesgo_datos_vistos": {
            "en_riesgo_modelo_final": int((prob_final[activos] >= UMBRAL_RIESGO).sum()),
            "en_riesgo_fuera_de_muestra": int((prob[activos] >= UMBRAL_RIESGO).sum()),
            "prob_media_activos_modelo_final": round(prob_final[activos].mean(), 3),
            "prob_media_activos_fuera_de_muestra": round(prob[activos].mean(), 3),
        },
    }
    mejor = max(resultado["umbrales"], key=lambda u: u["f1"])
    resultado["umbral_max_f1"] = mejor
    resultado["umbral_elegido"] = next(u for u in resultado["umbrales"]
                                       if abs(u["umbral"] - UMBRAL_RIESGO) < 1e-9)
    print(f"Estabilidad: {N_PARTICIONES} particiones distintas (tarda ~1 minuto)...")
    resultado["estabilidad"] = estabilidad(X, y)
    resultado["auc_una_sola_variable"] = una_variable(X, y, folds)

    with open(CARPETA / "validacion_attrition.json", "w", encoding="utf-8") as f:
        json.dump(resultado, f, indent=2, ensure_ascii=False)

    est, sesgo = resultado["estabilidad"], resultado["sesgo_datos_vistos"]
    md = [
        "# Validación del modelo de attrition (generado por validar_attrition.py)", "",
        f"Predicciones fuera de muestra (validación cruzada de 5 partes, 2.000 empleados): "
        f"AUC {resultado['auc_fuera_de_muestra']}, Brier {resultado['brier_fuera_de_muestra']}.", "",
        "## 1. Calibración", "",
        tabla_md(resultado["calibracion"], {"tramo": "Probabilidad del modelo",
                                            "empleados": "Empleados",
                                            "prob_media": "Probabilidad media",
                                            "tasa_real": "Tasa real de renuncia"}), "",
        "## 2. Umbral", "",
        tabla_md(resultado["umbrales"], {"umbral": "Umbral", "precision": "Precisión",
                                         "recall": "Recall", "f1": "F1",
                                         "activos_en_riesgo": "Activos en riesgo"}), "",
        f"F1 máximo con umbral {mejor['umbral']} (F1 {mejor['f1']}, precisión {mejor['precision']}, "
        f"recall {mejor['recall']}).", "",
        "## 3. Estabilidad en 20 particiones train/test", "",
        f"- AUC regresión logística: {est['auc']['regresion_logistica']['media']} ± "
        f"{est['auc']['regresion_logistica']['desvio']} (de {est['auc']['regresion_logistica']['min']} "
        f"a {est['auc']['regresion_logistica']['max']}).",
        f"- AUC LightGBM: {est['auc']['lightgbm']['media']} ± {est['auc']['lightgbm']['desvio']}.",
        f"- La logística gana en {est['logistica_gana_en']} de {est['particiones']} particiones.",
        f"- Los 4 factores principales (sueldo vs. mercado, clima, meses sin aumento, horas extra) "
        f"son los mismos en {est['top4_igual_en']} de {est['particiones']} particiones.",
        "- Puesto medio de cada variable en el ranking de importancia: " +
        ", ".join(f"{v} {p}" for v, p in est["puesto_medio_por_variable"].items()) + ".", "",
        "## 4. AUC con una sola variable", "",
        *[f"- {v}: {a}" for v, a in resultado["auc_una_sola_variable"].items()],
        f"- Todas juntas: {resultado['auc_fuera_de_muestra']}", "",
        "## 5. Sesgo de calcular el riesgo con el modelo final", "",
        f"- Empleados activos en riesgo (umbral {UMBRAL_RIESGO}): {sesgo['en_riesgo_modelo_final']} "
        f"con el modelo final vs. {sesgo['en_riesgo_fuera_de_muestra']} fuera de muestra.",
        f"- Probabilidad media de los activos: {sesgo['prob_media_activos_modelo_final']} vs. "
        f"{sesgo['prob_media_activos_fuera_de_muestra']}.",
    ]
    (CARPETA / "validacion_attrition.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    hay_grafico = graficos(resultado, CARPETA / "validacion_attrition.png")
    print("\n".join(md))
    print("\nGráfico:", "validacion_attrition.png" if hay_grafico else
          "no se generó (falta matplotlib: venv\\Scripts\\pip install matplotlib)")


if __name__ == "__main__":
    main()
