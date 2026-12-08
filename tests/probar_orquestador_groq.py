"""Corre una conversación del orquestador de la etapa 2 con Groq, como la app.

Uso (desde la raíz del repo): python -m tests.probar_orquestador_groq N   (GASTA CUPO DE GROQ)
No es un test de pytest. Guarda tests/resultados_groq/prueba_N.json. El historial de Marketing se escribe en una copia
temporal, nunca en datos/etapa1/contenidos_aprobados.csv.
"""
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from common.rag import precargar_modelo  # noqa: E402
from etapa1 import tools as marketing_tools  # noqa: E402
from etapa2.agentes import responder  # noqa: E402

PRUEBAS = {
    1: ["Armá un post de Instagram para clientes Premium sobre la nueva línea de aires "
        "acondicionados, sin ofertas. No lo guardes.",
        "Guardá exactamente ese post, sin modificarlo."],
    2: ["¿Qué categoría vendió más unidades en 2025? Prepará un post de Instagram para clientes "
        "Premium sobre esa categoría, sin agregar ofertas."],
    3: ["¿Cuál es el empleado con mayor antigüedad? Mostrame solo su ID y los años de antigüedad.",
        "¿Y el de menor antigüedad?"],
    4: ["¿Cuántos días por semana puedo trabajar remoto y cómo solicito el reintegro de internet?"],
    5: ["¿Cuál es la capital de Japón?"],
    # 11 a 18: las 8 consultas de prueba de la etapa 2, textuales de la consigna (tabla del informe)
    11: ["Armá un post de Instagram para clientes Premium sobre la nueva línea de aires acondicionados."],
    12: ["¿Cuántos días por semana puedo trabajar remoto y cómo pido el reintegro de internet?"],
    13: ["¿Qué área tiene la mayor tasa de renuncia? ¿Y qué centro?"],
    14: ["¿Qué factores explican más las renuncias? ¿Cuántos empleados en riesgo dejarían de "
         "estarlo si acercamos los sueldos 10 puntos al mercado?"],
    15: ["¿Qué categoría vendió más unidades en 2025 y en qué región?"],
    16: ["Si el precio del cobre sube 20%, ¿cuánto caerían las ventas de Electro y de "
          "Aires acondicionados?"],
    17: ["¿Cuántos aires acondicionados esperamos vender la semana que viene en Cuyo según el pronóstico?"],
    18: ["¿Quién ganó el Mundial 2022?"],
    # Pedidos de las áreas que no están entre las 8 consultas de la consigna
    21: ["¿Qué factores explican las ventas y en qué sentido?"],
    22: ["¿Qué empleados están en riesgo de renunciar?"],
    23: ["¿Qué probabilidad de renunciar tiene el empleado 2871?"],
}


def tokens(traza):
    total = 0
    for evento in traza or []:
        uso = evento.get("uso") or {}
        total += uso.get("total_tokens", 0) or 0
    return total


def main(numero):
    precargar_modelo()
    time.sleep(1)
    salida = Path(__file__).parent / "resultados_groq"
    salida.mkdir(exist_ok=True)
    historial, memoria, turnos = [], None, []
    with tempfile.TemporaryDirectory() as carpeta:
        copia = Path(carpeta) / "contenidos_aprobados.csv"
        shutil.copy2(marketing_tools.RUTA_HISTORIAL, copia)
        filas_antes = sum(1 for _ in open(copia, encoding="utf-8"))
        with patch.object(marketing_tools, "RUTA_HISTORIAL", copia):
            for pregunta in PRUEBAS[numero]:
                inicio = time.perf_counter()
                resultado = responder(pregunta, historial=list(historial), memoria=memoria)
                segundos = time.perf_counter() - inicio
                historial += [{"rol": "user", "contenido": pregunta},
                              {"rol": "assistant", "contenido": resultado["respuesta"]}]
                memoria = resultado.get("memoria")
                turnos.append({
                    "pregunta": pregunta, "respuesta": resultado["respuesta"],
                    "segundos": round(segundos, 1), "tokens": tokens(resultado.get("traza")),
                    "pasos": [p for p in resultado["detalle"]
                              if not p["titulo"].startswith("Traza del turno")],
                })
                print(f"--- {pregunta}\n({segundos:.1f} s, {turnos[-1]['tokens']} tokens)\n"
                      f"{resultado['respuesta']}\n", flush=True)
        filas_despues = sum(1 for _ in open(copia, encoding="utf-8"))
        ultima = open(copia, encoding="utf-8").read().splitlines()[-1]
    datos = {"prueba": numero, "turnos": turnos, "filas_csv_copia": [filas_antes, filas_despues],
             "ultima_fila_copia": ultima if filas_despues > filas_antes else None}
    (salida / f"prueba_{numero}.json").write_text(json.dumps(datos, ensure_ascii=False, indent=2),
                                                 encoding="utf-8")
    print("Filas del CSV (copia):", filas_antes, "->", filas_despues)


if __name__ == "__main__":
    main(int(sys.argv[1]))
