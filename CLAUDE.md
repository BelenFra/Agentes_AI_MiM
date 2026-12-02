# TP Hornero: sistema multiagente

TP en pareja (Belén y Sofi). Entrega: **domingo 6/12/2026**. Consigna: `Consigna_TP.pdf`.

## Quién hace qué

Cada carpeta tiene una sola dueña. Claude solo edita la carpeta de quien lo está usando.
Si hace falta un cambio en la carpeta de la otra, lo anota en "Pendiente de unificar" y no la toca.

| Carpeta | Contenido | Dueña |
|---|---|---|
| `etapa1/` | Etapa 1: agentes de marketing, `rag.py` | Belén |
| `rrhh/` | Etapa 2: agente de RRHH (políticas con RAG, SQL de empleados, modelo de attrition) | Belén |
| `supply_chain/` | Etapa 2: agente de logística (SQL de ventas, modelo de ventas, clima con MCP) | Sofi |
| `main.py`, `agentes.py` y `tools.py` en la raíz | Integración final (estructura pedida por la cátedra) | Las dos, solo al unificar |
| `datos/` | CSV y PDF originales: **solo lectura** | Nadie los modifica, salvo `contenidos_aprobados.csv`, que escribe el agente de marketing |

## Reglas que respetan las dos partes

Son las tres cosas que más cuesta cambiar al unificar. No cambiarlas sin avisar a la otra.

1. **Lo que devuelve cada agente a Streamlit.** Cada área expone una función
   `responder(pregunta: str) -> dict` que devuelve:
   - `"respuesta"`: str con el texto final del chat.
   - `"detalle"`: list de `{"titulo": str, "contenido": str}` con los pasos intermedios.
     Usar `pasos_para_la_app(resultado)` de `etapa1/agentes.py`.
2. **El LLM se crea igual en todos lados.** Copiar la configuración de `etapa1/agentes.py`:
   ```python
   ChatGroq(api_key=os.getenv("GROQ_API_KEY"), model="openai/gpt-oss-20b",
            temperature=0.0, max_retries=5, reasoning_effort="low")
   ```
   La API key sale del `.env` (nunca escribirla en el código).
3. **Rutas.** Los datos se leen desde `RUTA_DATOS = Path(__file__).parent.parent / "datos"`
   (`datos/etapa1/`, `datos/etapa2/`). Todo lo que se genera (bases `.db`, índices FAISS,
   chunks, modelos `.joblib`) se guarda **dentro de la carpeta de cada área**, nunca en `datos/`.

## Componentes que se reutilizan (no duplicar)

- **RAG**: hay un solo motor, `etapa1/rag.py`. `cargar_o_crear_indice(ruta_pdf, ruta_indice, ruta_chunks)`
  recibe las rutas como parámetro. RRHH lo reutiliza con `manual_politicas_rrhh.pdf` y su propio
  índice. No escribir otro motor RAG.
- **Helpers de agentes**: `preguntar`, `mostrar_pasos` y `pasos_para_la_app` en `etapa1/agentes.py`.

## Pendiente de unificar

Funciones que hace cada una por su lado y al final se juntan en un módulo común (`common/`).
**Cada vez que una crea una función de este tipo, la anota acá** (archivo, nombre, firma y qué devuelve).
Unificar el jueves 3 o el viernes 4 de diciembre, no el domingo: después hay que probar los tres agentes juntos.

### SQL (CSV → SQLite, conexión de solo lectura, agente SQL) → `common/sql_utils.py`
- RRHH (Belén): _pendiente_
- Supply (Sofi): _pendiente_

### ML (guardar y cargar modelo, armar escenarios para simular) → `common/ml_utils.py`
- RRHH (Belén): _pendiente_
- Supply (Sofi): _pendiente_
- Ojo: el entrenamiento **no** se unifica (clasificación y regresión son problemas distintos). Solo se unifican las utilidades.

### Otros
- _(anotar acá cualquier otra función que aparezca repetida)_

## Notas

- El proyecto está en Google Drive: si las dos editan el mismo archivo a la vez, se pisan. Por eso cada carpeta tiene una sola dueña.
- Un solo venv, en la carpeta de la materia (un nivel arriba de `TP/`).
