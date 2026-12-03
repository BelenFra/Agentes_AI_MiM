"""
rag.py: búsqueda semántica (RAG) sobre un PDF, con el índice FAISS guardado en disco.
Es el ÚNICO motor RAG del TP: marketing (guía de marca) y RRHH (manual de políticas) lo usan
con sus propias rutas. Cada área guarda su índice y sus chunks en su propia carpeta.

Uso:
    from common.rag import cargar_o_crear_indice, buscar
    indice, chunks = cargar_o_crear_indice(ruta_pdf, ruta_indice, ruta_chunks)
    resultados = buscar(indice, chunks, "reglas de Instagram", k=3)

Prueba rápida (desde la raíz del repo):
    python -m common.rag
"""

import json
import threading
from pathlib import Path

import faiss
import numpy as np
import pdfplumber

# Carpeta de este archivo: así las rutas funcionan aunque se corra desde otro lado
CARPETA = Path(__file__).parent

# Modelo multilingüe: vectores de 384 dimensiones.
MODELO_EMBEDDINGS = "paraphrase-multilingual-MiniLM-L12-v2"
_modelo = None   # se carga recién la primera vez que hace falta (ver obtener_modelo)
_candado = threading.Lock()   # para que dos hilos no carguen el modelo a la vez


def obtener_modelo():
    # Carga diferida ("lazy loading"): importar sentence_transformers (y con él torch) y cargar el
    # modelo tarda ~10 s. Si se hiciera al importar este archivo, la app de Streamlit tardaría eso
    # en abrir. Así, la página abre enseguida y la espera pasa a la primera búsqueda en la guía.
    # Después queda guardado en _modelo y las búsquedas siguientes no lo vuelven a cargar.
    # Las apps pueden llamarla en segundo plano al abrir (precargar_modelo), así el modelo ya está
    # listo cuando llega la primera consulta. El candado hace que, si una búsqueda llega mientras
    # se está cargando, espere a esa carga en vez de empezar otra.
    global _modelo
    with _candado:
        if _modelo is None:
            from sentence_transformers import SentenceTransformer
            _modelo = SentenceTransformer(MODELO_EMBEDDINGS)
    return _modelo


def precargar_modelo():
    # Empieza a cargar el modelo en un hilo aparte y vuelve enseguida (no frena la app).
    threading.Thread(target=obtener_modelo, daemon=True).start()


# --------------------------------------------------------------------------
# 1. Texto y chunks (iguales a la notebook de la Clase 1)
# --------------------------------------------------------------------------

def extraer_texto_pdf(path):
    texto_completo = []
    with pdfplumber.open(path) as pdf:
        for pagina in pdf.pages:
            texto = pagina.extract_text()
            if texto:
                texto_completo.append(texto.strip())
    return "\n\n".join(texto_completo)


def dividir_en_chunks(texto, tam_chunk=500, solapamiento=80):
    chunks = []
    inicio = 0
    while inicio < len(texto):
        chunk = texto[inicio:inicio + tam_chunk].strip()
        if chunk:
            chunks.append(chunk)
        inicio += tam_chunk - solapamiento
    return chunks


# --------------------------------------------------------------------------
# 2. Embeddings normalizados (lo usan tanto el índice como la búsqueda)
# --------------------------------------------------------------------------

def embeddings_normalizados(textos):
    # Convierte una lista de textos en vectores de largo 1 (float32, como pide FAISS).
    # Con vectores normalizados, el producto interno (IndexFlatIP) es la similitud coseno.
    vectores = obtener_modelo().encode(textos)
    normas = np.linalg.norm(vectores, axis=1, keepdims=True)
    return (vectores / normas).astype(np.float32)


# --------------------------------------------------------------------------
# 3. Crear el índice una vez y después levantarlo del disco
# --------------------------------------------------------------------------

def cargar_o_crear_indice(ruta_pdf, ruta_indice, ruta_chunks):
    """Si el índice ya existe en disco, lo levanta. Si no, lo arma y lo guarda."""
    ruta_indice, ruta_chunks = Path(ruta_indice), Path(ruta_chunks)

    if ruta_indice.exists() and ruta_chunks.exists():
        # Camino rápido: leer los vectores y los textos que guardamos antes
        indice = faiss.read_index(str(ruta_indice))
        with open(ruta_chunks, encoding="utf-8") as f:
            chunks = json.load(f)
    else:
        # Camino lento (solo la primera vez): PDF -> texto -> chunks -> vectores -> índice
        texto = extraer_texto_pdf(ruta_pdf)
        chunks = dividir_en_chunks(texto)
        vectores = embeddings_normalizados(chunks)

        indice = faiss.IndexFlatIP(vectores.shape[1])   # shape[1] = dimensión del vector (384)
        indice.add(vectores)

        # Guardamos las dos cosas: FAISS solo guarda números, los textos van aparte
        faiss.write_index(indice, str(ruta_indice))
        with open(ruta_chunks, "w", encoding="utf-8") as f:
            json.dump(chunks, f, ensure_ascii=False)

    return indice, chunks


# --------------------------------------------------------------------------
# 4. Buscar
# --------------------------------------------------------------------------

def buscar(indice, chunks, consulta, k=3):
    """Devuelve los k chunks más parecidos a la consulta (solo los textos)."""
    vector_consulta = embeddings_normalizados([consulta])   # misma normalización que los chunks
    similitudes, posiciones = indice.search(vector_consulta, k)
    return [chunks[i] for i in posiciones[0]]


# --------------------------------------------------------------------------
# Prueba rápida, sin agentes
# --------------------------------------------------------------------------

if __name__ == "__main__":
    import time

    RUTA_PDF = CARPETA.parent / "datos" / "etapa1" / "guia_de_marca.pdf"
    CARPETA_ETAPA1 = CARPETA.parent / "etapa1"

    inicio = time.perf_counter()
    indice, chunks = cargar_o_crear_indice(RUTA_PDF,
                                           CARPETA_ETAPA1 / "indice_guia.faiss",
                                           CARPETA_ETAPA1 / "chunks_guia.json")
    print(f"Índice listo en {time.perf_counter() - inicio:.1f} s: "
          f"{indice.ntotal} chunks x {indice.d} dimensiones\n")

    consultas = [
        "cuántos hashtags lleva un post de Instagram",
        "palabras prohibidas",
        "legales para un descuento",
        "cómo escribirle a un cliente que tuvo un problema",
    ]
    for consulta in consultas:
        print("=" * 70)
        print(f"CONSULTA: {consulta}")
        for n, chunk in enumerate(buscar(indice, chunks, consulta, k=2), start=1):
            print(f"\n  [{n}] {chunk[:250]}...")
        print()
