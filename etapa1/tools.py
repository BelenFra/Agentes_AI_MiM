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
import re
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

import pandas as pd
from langchain_core.tools import tool

from common.config import RUTA_DATOS
from common.rag import buscar, cargar_o_crear_indice
from common.trazabilidad import registrar

CARPETA = Path(__file__).parent
# Se carga una sola vez, al importar el archivo, y no en cada consulta
INDICE, CHUNKS = cargar_o_crear_indice(
    RUTA_DATOS / "etapa1" / "guia_de_marca.pdf",
    CARPETA / "indice_guia.faiss",
    CARPETA / "chunks_guia.json",
)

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
    hoy = datetime.now(ZoneInfo("America/Argentina/Buenos_Aires")).date()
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
    mensaje. Un antecedente puede contener marcadores o condiciones vencidas:
    NO lo uses como prueba de una oferta vigente ni como pieza lista para publicar.
    cantidad: cuántas piezas devolver (por defecto 5)."""
    historial = pd.read_csv(RUTA_HISTORIAL)
    filtro = historial[historial["segmento"].isin([segmento, "Todos"])]
    ultimas = filtro.sort_values("fecha", ascending=False).head(cantidad)

    if ultimas.empty:
        return f"No hay piezas anteriores para el segmento {segmento}."

    piezas = []
    for fila in ultimas.itertuples():
        pendiente = " [contiene marcador pendiente]" if re.search(
            r"\[[^\]]+\]|DD/MM", fila.texto) else ""
        piezas.append(f"- {fila.fecha} | {fila.canal} | {fila.segmento} | "
                      f"{fila.titulo}{pendiente}\n  {fila.texto}")
    return (f"Últimos {len(piezas)} antecedentes para {segmento} "
            "(no confirman vigencia ni aprobación editorial):\n" + "\n".join(piezas))


@tool
def buscar_en_historial(consulta: str, cantidad: int = 3) -> str:
    """Busca antecedentes de comunicaciones de Marketing por tema, sin asumir que una
    oferta, canal de contacto o condición de una campaña pasada sigue vigente."""
    def terminos(texto):
        normal = unicodedata.normalize("NFKD", texto.casefold())
        normal = "".join(c for c in normal if not unicodedata.combining(c))
        return {t for t in re.findall(r"[a-z]{4,}", normal)
                if t not in {"para", "como", "donde", "puede", "persona", "cliente",
                             "clientes", "hornero", "hacer", "tiene", "sobre", "cual"}}

    buscados = terminos(consulta)
    if not buscados:
        return "La consulta no contiene términos suficientes para buscar antecedentes."
    historial = pd.read_csv(RUTA_HISTORIAL)
    encontrados = []
    for fila in historial.itertuples():
        coinciden = buscados & terminos(f"{fila.titulo} {fila.texto}")
        if coinciden:
            pendiente = " [contiene marcador pendiente]" if re.search(
                r"\[[^\]]+\]|DD/MM", fila.texto) else ""
            encontrados.append((len(coinciden), fila.fecha,
                               f"{fila.fecha} | {fila.canal} | {fila.segmento} | "
                               f"{fila.titulo}{pendiente}\n{fila.texto}"))
    encontrados.sort(key=lambda item: (item[0], item[1]), reverse=True)
    if not encontrados:
        return "No hay antecedentes relevantes en el historial."
    return ("Antecedentes históricos, no confirmación de vigencia:\n" +
            "\n\n".join(item[2] for item in encontrados[:max(1, min(cantidad, 5))]))


@tool
def guardar_pieza(canal: Canal, segmento: Segmento, titulo: str, texto: str) -> str:
    """Guarda una pieza APROBADA como una fila nueva del historial de contenidos.
    Usala solo cuando la pieza ya fue revisada y el pedido del usuario pide guardarla.
    canal: Instagram, Email, WhatsApp, Push o LinkedIn.
    segmento: Nuevos, Recurrentes, Premium o Todos.
    titulo: un título corto e interno que resuma la pieza.
    texto: el texto completo de la pieza, tal como se publicaría."""
    # Si la misma pieza ya está guardada, no se agrega otra vez. Así, aunque el agente llame a la
    # tool dos veces o se reintente, el historial no queda con filas duplicadas.
    if not titulo.strip() or not texto.strip() or "\x00" in texto:
        raise ValueError("La pieza y su título deben tener contenido válido")
    historial = pd.read_csv(RUTA_HISTORIAL)
    columnas = ["fecha", "canal", "segmento", "titulo", "texto"]
    registrar("persistencia_entrada", herramienta="guardar_pieza", ruta=str(RUTA_HISTORIAL),
              filas_antes=len(historial), datos={"canal": canal, "segmento": segmento,
                                               "titulo": titulo, "texto": texto})
    if list(historial.columns) != columnas:
        raise ValueError("El historial no tiene las cinco columnas esperadas")
    if (historial["texto"].str.strip() == texto.strip()).any():
        registrar("persistencia_salida", herramienta="guardar_pieza", ruta=str(RUTA_HISTORIAL),
                  estado="ya_existente", filas_despues=len(historial))
        return "Esta pieza ya estaba guardada en el historial: no se agregó de nuevo."

    fecha = datetime.now().strftime("%Y-%m-%d %H:%M")   # la fecha la pone el código, no el LLM
    with open(RUTA_HISTORIAL, "a", newline="", encoding="utf-8") as f:
        csv.writer(f).writerow([fecha, canal, segmento, titulo, texto])
    verificacion = pd.read_csv(RUTA_HISTORIAL)
    if len(verificacion) != len(historial) + 1 or list(verificacion.iloc[-1][columnas]) != [
        fecha, canal, segmento, titulo, texto]:
        raise OSError("No se pudo verificar el guardado de la pieza en el historial")
    registrar("persistencia_salida", herramienta="guardar_pieza", ruta=str(RUTA_HISTORIAL),
              estado="verificado", filas_despues=len(verificacion))
    return f"Pieza guardada en el historial: {fecha} | {canal} | {segmento} | {titulo}"



# --------------------------------------------------------------------------
# Guía de marca (RAG sobre datos/etapa1/guia_de_marca.pdf)
# --------------------------------------------------------------------------

@tool
def buscar_en_guia(consulta: str) -> str:
    """Busca en la guía de marca de Hornero y devuelve los fragmentos más relevantes.
    La guía tiene: voz y tono, palabras prohibidas, reglas por canal (Instagram, Email,
    WhatsApp, Push, LinkedIn), legales obligatorios y cómo hablarle a cada segmento.
    Usala antes de escribir o revisar una pieza.
    consulta: qué regla necesitás, por ejemplo 'reglas para un post de Instagram'."""
    fragmentos = buscar(INDICE, CHUNKS, consulta, k=3)
    return "\n\n---\n\n".join(fragmentos)
