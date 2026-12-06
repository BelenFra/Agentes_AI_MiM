# Validación del modelo de attrition (generado por validar_attrition.py)

Predicciones fuera de muestra (validación cruzada de 5 partes, 2.000 empleados): AUC 0.787, Brier 0.157.

## 1. Calibración

| Probabilidad del modelo | Empleados | Probabilidad media | Tasa real de renuncia |
|---|---|---|---|
| (-0.001, 0.1] | 524 | 0.055 | 0.057 |
| (0.1, 0.2] | 388 | 0.147 | 0.186 |
| (0.2, 0.3] | 315 | 0.246 | 0.238 |
| (0.3, 0.4] | 235 | 0.347 | 0.328 |
| (0.4, 0.5] | 178 | 0.454 | 0.416 |
| (0.5, 0.6] | 127 | 0.553 | 0.535 |
| (0.6, 0.7] | 106 | 0.648 | 0.642 |
| (0.7, 0.8] | 66 | 0.748 | 0.697 |
| (0.8, 1.0] | 61 | 0.862 | 0.918 |

## 2. Umbral

| Umbral | Precisión | Recall | F1 | Activos en riesgo |
|---|---|---|---|---|
| 0.2 | 0.426 | 0.82 | 0.561 | 624 |
| 0.25 | 0.466 | 0.749 | 0.575 | 486 |
| 0.3 | 0.503 | 0.687 | 0.581 | 384 |
| 0.35 | 0.547 | 0.624 | 0.583 | 292 |
| 0.4 | 0.58 | 0.551 | 0.565 | 226 |
| 0.45 | 0.617 | 0.498 | 0.551 | 175 |
| 0.5 | 0.661 | 0.42 | 0.514 | 122 |
| 0.55 | 0.7 | 0.371 | 0.485 | 90 |
| 0.6 | 0.73 | 0.3 | 0.426 | 63 |
| 0.65 | 0.771 | 0.239 | 0.364 | 40 |
| 0.7 | 0.803 | 0.18 | 0.294 | 25 |
| 0.75 | 0.857 | 0.138 | 0.237 | 13 |
| 0.8 | 0.918 | 0.099 | 0.179 | 5 |
| 0.85 | 0.971 | 0.06 | 0.113 | 1 |

F1 máximo con umbral 0.35 (F1 0.583, precisión 0.547, recall 0.624).

## 3. Estabilidad en 20 particiones train/test

- AUC regresión logística: 0.796 ± 0.02 (de 0.754 a 0.844).
- AUC LightGBM: 0.761 ± 0.02.
- La logística gana en 20 de 20 particiones.
- Los 4 factores principales (sueldo vs. mercado, clima, meses sin aumento, horas extra) son los mismos en 19 de 20 particiones.
- Puesto medio de cada variable en el ranking de importancia: satisfaccion_clima 1.4, sueldo_vs_mercado_pct 2.0, meses_sin_aumento 2.8, horas_extra_mes 3.8, capacitaciones_ultimo_anio 5.6, antiguedad_anios 7.1, area 7.4, distancia_km 8.0, centro 9.0, ultima_evaluacion 9.4, sueldo_bruto 11.1, nivel 11.5, modalidad 12.0.

## 4. AUC con una sola variable

- sueldo_vs_mercado_pct: 0.656
- satisfaccion_clima: 0.699
- meses_sin_aumento: 0.608
- horas_extra_mes: 0.653
- area: 0.613
- Todas juntas: 0.787

## 5. Sesgo de calcular el riesgo con el modelo final

- Empleados activos en riesgo (umbral 0.6): 57 con el modelo final vs. 63 fuera de muestra.
- Probabilidad media de los activos: 0.213 vs. 0.216.
