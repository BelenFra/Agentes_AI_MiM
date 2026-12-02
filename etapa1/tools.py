"""
tools.py: acá van TODAS las tools que usan los agentes.

Por ahora hay una sola tool de ejemplo (fecha_de_hoy). Para el TP tienen que sumar
tools para buscar en documentos (RAG), escribir datos, usar los modelos de machine
learning (predecir, interpretar, simular), etc. Las consultas exploratorias sobre los
datos las resuelve un agente SQL (SQLDatabaseToolkit), no una tool por pregunta.

Recordatorios (Clase 4):
- El docstring de cada tool es lo que el LLM lee para decidir cuándo usarla.
- Que cada tool reciba al menos un parámetro: los modelos chicos (gpt-oss-20b) a veces
  generan mal la llamada a una tool sin parámetros.
- Lo que devuelve una tool entra entero en el contexto del LLM: devuelvan resúmenes, no tablas enteras.
"""

import csv
from datetime import date, datetime
from pathlib import Path
from typing import Literal

import pandas as pd
from langchain_core.tools import tool

# Carpeta con los datos del TP (datos/etapa1 y datos/etapa2)
RUTA_DATOS = Path(__file__).parent.parent / "datos"
RUTA_HISTORIAL = RUTA_DATOS / "etapa1" / "contenidos_aprobados.csv"

Canal = Literal["Instagram", "Email", "WhatsApp", "Push", "LinkedIn"]
Segmento = Literal["Nuevos", "Recurrentes", "Premium", "Todos"]

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]


@tool
def fecha_de_hoy(formato: Literal["numerico", "texto"]) -> str:
    """Devuelve la fecha de hoy. formato='numerico' devuelve AAAA-MM-DD;
    formato='texto' devuelve, por ejemplo, 'sábado 7 de noviembre de 2026'."""
    hoy = date.today()
    if formato == "texto":
        return f"{DIAS[hoy.weekday()]} {hoy.day} de {MESES[hoy.month - 1]} de {hoy.year}"
    return hoy.isoformat()


# --------------------------------------------------------------------------
# Historial de piezas aprobadas (datos/etapa1/contenidos_aprobados.csv)
# --------------------------------------------------------------------------

@tool
def leer_historial(segmento: Segmento, cantidad: int = 5) -> str:
    """Devuelve las últimas piezas que Marketing ya le comunicó a un segmento de clientes
    (Nuevos, Recurrentes, Premium o Todos), de la más nueva a la más vieja, con fecha,
    canal, título y texto. Incluye también las piezas enviadas a 'Todos', porque esas
    las recibió cualquier segmento.
    Usala para saber qué se le dijo hace poco a ese segmento y NO repetir el mismo
    mensaje, y como ejemplo de piezas que cumplen la guía de marca.
    cantidad: cuántas piezas devolver (por defecto 5)."""
    historial = pd.read_csv(RUTA_HISTORIAL)
    filtro = historial[historial["segmento"].isin([segmento, "Todos"])]
    ultimas = filtro.sort_values("fecha", ascending=False).head(cantidad)

    if ultimas.empty:
        return f"No hay piezas anteriores para el segmento {segmento}."

    piezas = [f"- {fila.fecha} | {fila.canal} | {fila.segmento} | {fila.titulo}\n  {fila.texto}"
              for fila in ultimas.itertuples()]
    return f"Últimas {len(piezas)} piezas para {segmento}:\n" + "\n".join(piezas)


@tool
def guardar_pieza(canal: Canal, segmento: Segmento, titulo: str, texto: str) -> str:
    """Guarda una pieza APROBADA como una fila nueva del historial de contenidos.
    Usala solo cuando la pieza ya fue revisada y el pedido del usuario pide guardarla.
    canal: Instagram, Email, WhatsApp, Push o LinkedIn.
    segmento: Nuevos, Recurrentes, Premium o Todos.
    titulo: un título corto e interno que resuma la pieza.
    texto: el texto completo de la pieza, tal como se publicaría."""
    fecha = datetime.now().strftime("%Y-%m-%d %H:%M")   # la fecha la pone el código, no el LLM
    with open(RUTA_HISTORIAL, "a", newline="", encoding="utf-8") as f:
        csv.writer(f).writerow([fecha, canal, segmento, titulo, texto])
    return f"Pieza guardada en el historial: {fecha} | {canal} | {segmento} | {titulo}"
