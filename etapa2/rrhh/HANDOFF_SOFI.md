# Handoff para Sofi: dónde quedamos y cómo reusar lo de RRHH en Supply Chain

Lo escribió Belén (con Claude). Primera versión: 2026-12-03; **actualizado el 2026-12-04** (el
agente de RRHH está terminado). Es para Sofi y para su Claude.
Primer mensaje sugerido en Claude Code: *"Leé `CLAUDE.md`, `DECISIONES.md` y
`etapa2/rrhh/HANDOFF_SOFI.md`, y seguimos con Supply Chain."*

Entrega: **domingo 2026-12-06**. Unificar: **lo antes posible** (ideal, viernes 4 o sábado 5 a la
mañana): después hay que probar los tres agentes juntos y medir tiempos para el informe.

> Este archivo está en la carpeta de Belén (`etapa2/rrhh/`) porque cada una edita solo la suya.
> Sofi: leelo, pero si querés cambiar algo de `etapa2/rrhh/`, avisale a Belén.

---

## 0. Antes de empezar (cambios en archivos compartidos)
1. `git pull`.
2. **Instalar pytest** (se sumó a `requirements.txt`): `venv\Scripts\pip install pytest`.
3. `.gitignore` ahora ignora `.pytest_cache/`.
4. En `CLAUDE.md` se anotaron, en "Pendiente de unificar", las funciones de SQL, de ML e
   `invocar()`, y cómo se corren los tests.

---

## 1. Estado general

| Parte | Dueña | Estado |
|---|---|---|
| Etapa 1 (Marketing) | Belén | Terminada. Corre con `streamlit run main.py` desde `etapa1/`. |
| `common/` (config, RAG, helpers) | Belén hasta unificar | Estable. No duplicar nada de ahí. |
| **RRHH (agente completo)** | Belén | **Terminado y probado con Groq.** Ver sección 2. |
| Supply Chain | Sofi | En el repo no hay nada todavía (al menos, pusheado). |
| Orquestador (`etapa2/main.py`, `agentes.py`, `tools.py`) | Las dos | Se arma al unificar. No tocarlo sola. |

---

## 2. Cómo quedó RRHH (para usarlo de modelo)

```
Pregunta ─► responder()  (etapa2/rrhh/agentes.py)
               │
               ▼
          agente de RRHH  (create_agent, crear_llm("medium"), 5 tools)
            ├─ buscar_en_manual(consulta)        RAG sobre el manual (common/rag.py)
            ├─ consultar_empleados(pregunta)     adentro: agente SQL (SQLDatabaseToolkit) → empleados.db (solo lectura)
            ├─ empleados_en_riesgo(umbral)       PREDECIR  ┐
            ├─ factores_de_renuncia(variable)    INTERPRETAR├─ modelo_attrition.joblib
            └─ simular_escenario(variable, cambio, tipo, umbral)  SIMULAR ┘
```

| Archivo de `etapa2/rrhh/` | Qué tiene |
|---|---|
| `agentes.py` | El agente (prompt con rol, alcance, qué tool usar y "no inventar") y `responder()`. |
| `tools.py` | Las 5 tools y la carga de datos (índice, base, modelo). Único archivo que toca datos. |
| `sql_utils.py` | Genérico: CSV → SQLite, solo lectura, agente SQL. **Para Supply también.** |
| `ml_utils.py` | Genérico: guardar/cargar modelo y armar escenarios. **Para Supply también.** |
| `entrenar_attrition.py` | Entrena el modelo (se corre una vez, a mano; la app no lo usa). |
| `tests/test_rrhh.py` | Pruebas con pytest (ver sección 5). |

**Resultados con el agente (gpt-oss-120b), todas pasan:**

| Consulta | Tools | Tiempo |
|---|---|---|
| 2: días de remoto + reintegro de internet | `buscar_en_manual` ×2 | 9,3 s |
| 3: área y centro con mayor tasa de renuncia | `consultar_empleados` | 4,5 s |
| 4: factores + sueldos 10 puntos al mercado | `factores_de_renuncia` + `simular_escenario` | 3,7 s |
| Propia: horas extra a la mitad | `simular_escenario` | 1,3 s |
| Propia: ¿reintegran el celular? (no inventar) | `buscar_en_manual` | 8,1 s |
| Propia: ¿quién ganó el Mundial? (fuera de alcance) | ninguna | 0,7 s |

**Detalles de `responder()` que sirven para Supply:**
- El detalle muestra cada tool con sus argumentos **y lo que devolvió** (`detalle_con_resultados`),
  así en la app se ve de dónde sale cada número.
- Mide el tiempo del agente y lo suma al detalle.
- Si se agota el cupo de Groq, devuelve un mensaje claro en vez del error.
- Borra las marcas internas de cita que a veces deja gpt-oss (`【2†L1-L5】`) con
  `sin_marcas_de_cita`. Si en Supply aparecen, copiar esa función (o moverla a `common/` al unificar).

---

## 3. Lo que Supply Chain puede reusar: el agente SQL

La consigna pide lo mismo en las dos áreas: CSV → base SQLite **en solo lectura** → agente con
`SQLDatabaseToolkit`. Está genérico en **`etapa2/rrhh/sql_utils.py`**. Al unificar, ese archivo se
mueve a `common/sql_utils.py` y solo cambia la línea del import.

### Las tres funciones
- `crear_base_sqlite(ruta_csv, ruta_db, tabla, preparar=None) -> Path`
  Pasa el CSV a una tabla de SQLite, solo si la base no existe todavía. `preparar(df) -> df` es
  opcional: sirve para retocar columnas antes de guardar. El CSV de `datos/` no se modifica.
  **Ojo:** si cambiás `preparar`, borrá el `.db` para que se vuelva a crear.
- `abrir_solo_lectura(ruta_db, sample_rows=3) -> SQLDatabase`
  Abre con `sqlite:///file:...?mode=ro&uri=true`. Un `DELETE` da "attempt to write a readonly
  database" (probado).
- `crear_agente_sql(llm, db, descripcion_datos) -> agente`
  `create_agent` con las tools del toolkit **menos `sql_db_query_checker`** (hace una llamada extra
  al LLM por consulta). El esquema, 3 filas de ejemplo y `descripcion_datos` van directo en el
  prompt, así el agente no gasta llamadas en listar tablas ni en pedir el esquema. Al final de la
  respuesta copia las consultas SQL que usó (trazabilidad).

### Cómo lo usa RRHH (copiar el patrón): `etapa2/rrhh/tools.py`
1. `crear_base_sqlite(...)` y `abrir_solo_lectura(...)` al importar el archivo.
2. Un texto `DESCRIPCION_EMPLEADOS` con qué significa cada columna. **Es la parte más importante**:
   el esquema dice qué columnas hay; la descripción dice qué significan. Tiene:
   - los valores posibles de cada categoría (así el LLM no escribe mal una mayúscula o una tilde,
     que da 0 filas sin error);
   - unidades y escalas;
   - definiciones de negocio. Ejemplo: "tasa de renuncia = `ROUND(AVG(renuncio)*100, 1)`;
     'mayor tasa' se ordena por tasa, no por cantidad". Sin eso, por cantidad ganaba otra área y la
     respuesta salía mal.
3. `agente_sql = crear_agente_sql(crear_llm(esfuerzo="medium"), db, DESCRIPCION)`.
4. Una **sola tool** que envuelve al agente SQL (patrón "agente como tool"):
   `consultar_empleados(pregunta: str) -> str`. El agente del área ve una tool en vez de cuatro.
5. `invocar(agente, texto)` para llamarlo con reintentos (gpt-oss a veces arma mal el nombre de la
   tool: error 400 `tool_use_failed`). Hoy hay una copia en `etapa2/rrhh/tools.py` y otra en
   `etapa1/agentes.py`; al unificar va a `common/agent_utils.py`.

### Para `ventas.csv`, más o menos así (en `etapa2/supply_chain/tools.py`)
```python
from etapa2.rrhh.sql_utils import abrir_solo_lectura, crear_agente_sql, crear_base_sqlite
# (al unificar: from common.sql_utils import ...)

RUTA_DB = crear_base_sqlite(RUTA_DATOS / "etapa2" / "ventas.csv", CARPETA / "ventas.db",
                            tabla="ventas")
DB_VENTAS = abrir_solo_lectura(RUTA_DB)

DESCRIPCION_VENTAS = """Tabla ventas: una fila por semana, región y categoría (7.200 filas,
semanas del 2023-01-02 al 2026-10-26).
- semana: lunes de la semana, texto 'AAAA-MM-DD'. Para filtrar un año: strftime('%Y', semana) = '2025'.
- region: AMBA, Centro, Cuyo, Litoral, NOA, Patagonia.
- categoria: Aires acondicionados, Calefacción, Cocina, Electro, Jardín, Muebles.
- temperatura_media_c, lluvia_mm: clima de esa semana en la región.
- precio_cobre_usd_ton: precio del cobre (USD por tonelada).
- unidades_vendidas: unidades vendidas en la semana.
..."""

agente_sql_ventas = crear_agente_sql(crear_llm(esfuerzo="medium"), DB_VENTAS, DESCRIPCION_VENTAS)
```

### Respuesta esperada de la consulta 5 (calculada con pandas, sin LLM)
"¿Qué categoría vendió más unidades en 2025 y en qué región?"
- Categoría: **Electro, 179.728 unidades** en 2025 (sigue Cocina con 136.567).
- Región de Electro con más ventas: **AMBA, 74.894** (Electro + AMBA es también la combinación
  categoría-región más alta).
Conviene calcular así la respuesta esperada antes de probar con el LLM: si el agente da otra cosa,
hay que agregar una aclaración en la descripción.

---

## 4. Lo que Supply Chain puede reusar: el modelo (`etapa2/rrhh/ml_utils.py`)

El **entrenamiento no se comparte** (RRHH es clasificación; ventas, regresión), pero sí estas
utilidades, que al unificar pasan a `common/ml_utils.py`:
- `guardar_modelo(modelo, ruta, **metadatos)` / `cargar_modelo(ruta) -> dict`: el modelo y sus datos
  (variables, métricas) en un solo `.joblib`.
- `aplicar_escenario(datos, variable, cambio, tipo="puntos"|"porcentaje", minimo=None, maximo=None)`:
  copia de los datos con una variable cambiada. **La consulta 6 ("si el cobre sube 20%") es
  `aplicar_escenario(datos, "precio_cobre_usd_ton", 20, tipo="porcentaje")`.**

**Patrón que conviene copiar** (ver `entrenar_attrition.py` y las tools del modelo en `tools.py`):
- Script de entrenamiento aparte, que se corre una vez: split train/test, validación cruzada,
  comparar al menos dos modelos, guardar el elegido con sus métricas en un `.json` (sirve para el
  informe).
- El modelo como `Pipeline` de scikit-learn (preprocesamiento + modelo juntos): después se le pasan
  las columnas originales y él solo las transforma.
- Tres tools: **predecir**, **interpretar** (qué variables pesan y en qué sentido) y **una sola**
  `simular_escenario(variable, cambio, tipo)` con `variable` como `Literal` (lista cerrada, así el
  LLM no inventa una columna) y límites por variable para no generar valores imposibles.
- En la interpretación, la importancia por permutación (`sklearn.inspection.permutation_importance`)
  sirve para cualquier modelo.

---

## 5. Tests con pytest

`tests/test_rrhh.py` es el ejemplo. Supply hace su `tests/test_supply_chain.py`.
- `pytest tests/test_rrhh.py` corre las pruebas **sin LLM** (las tools contra valores calculados
  con pandas). No gastan cupo.
- Las pruebas con el agente **gastan cupo de Groq**, así que están apagadas (`skipif`) salvo que se
  prendan a propósito, y se corren de a una con `-k`:
  ```powershell
  $env:CORRER_GROQ = "1"; pytest tests/test_rrhh.py -k consulta_4 -s
  ```
- Revisan las tools que usó el agente y que la respuesta tenga los datos clave, **sin comparar el
  texto exacto**: hay que quitar negritas (`**`) y aceptar variantes ("3 días" / "tres días"),
  porque el LLM cambia el formato entre corridas (nos pasó con la consulta 2).

---

## 6. Reglas que acordamos (detalle en `CLAUDE.md`)
- **Contrato con Streamlit:** cada área expone en su `agentes.py`
  `responder(pregunta) -> {"respuesta": str, "detalle": [{"titulo", "contenido"}]}`, usando
  `pasos_para_la_app` de `common/agent_utils.py`.
- **LLM:** siempre `crear_llm()` de `common/config.py`. `"medium"` para agentes con tools, `"low"`
  para los que no tienen. No subir `max_tokens`.
- **Archivos generados** (`.db`, `.joblib`, etc.) dentro de `etapa2/supply_chain/`, nunca en
  `datos/` ni en `common/`.
- **Imports absolutos desde la raíz**, y un `__init__.py` vacío en cada carpeta con código.
  `etapa2/__init__.py` y `tests/__init__.py` ya existen.
- **Mínimo privilegio:** el agente de Supply solo ve `ventas.csv` y `pronostico_clima.csv` (y el
  MCP de clima). El de RRHH, solo `empleados.csv` y el manual.

## 7. Groq: cuidar el cupo
- 8.000 tokens por minuto y 200.000 por día, por modelo y por key. Una consulta con agente gasta
  entre 5.000 y 20.000 tokens.
- Probar las tools sin LLM primero; después, de a una consulta.
- Si se agota: `GROQ_MODELO=openai/gpt-oss-120b` en el `.env` (Groq cuenta el cupo por modelo).
- **Las pruebas de RRHH se corrieron con gpt-oss-120b.** Para la tabla de tiempos del informe,
  conviene que las consultas finales de las tres áreas se corran con el mismo modelo.

## 8. Pendiente de unificar (la lista completa está en `CLAUDE.md`)
- **SQL:** `etapa2/rrhh/sql_utils.py` → `common/sql_utils.py`. Si Supply necesita algo distinto (por
  ejemplo, otra forma de preparar los datos), conviene sumarlo como parámetro, no hacer otra versión.
- **ML:** `etapa2/rrhh/ml_utils.py` → `common/ml_utils.py` (ver sección 4).
- **`invocar()`** (y quizás `sin_marcas_de_cita`) → `common/agent_utils.py`.
- **Orquestador** (`etapa2/main.py`, `agentes.py`, `tools.py`):
  - decide a qué área va cada pregunta y llama a `responder()` de Marketing
    (`from etapa1.agentes import responder`), RRHH o Supply;
  - **rechaza lo que está fuera de alcance** (consulta 8);
  - mide la **latencia de punta a punta** con `time.perf_counter()` y la muestra en el detalle;
  - `etapa2/main.py` llama a `precargar_modelo()` de `common/rag.py` al abrir (copiar de
    `etapa1/main.py`).

## 9. Consultas de prueba de la etapa 2 y quién las cubre
| # | Consulta (resumida) | Área | Estado |
|---|---|---|---|
| 1 | Post de Instagram Premium sobre aires | Marketing (etapa 1, se importa) | Listo |
| 2 | Días de remoto + reintegro de internet | RRHH, RAG | **Probada con el agente** |
| 3 | Área y centro con mayor tasa de renuncia | RRHH, SQL | **Probada con el agente** |
| 4 | Factores de renuncia + simular +10 puntos de sueldo | RRHH, modelo | **Probada con el agente** |
| 5 | Categoría que más vendió en 2025 y región | Supply, SQL | Sofi |
| 6 | Cobre +20%: caída de Electro y Aires | Supply, modelo (simular) | Sofi |
| 7 | Aires en Cuyo la semana que viene según pronóstico | Supply, modelo + MCP de clima | Sofi |
| 8 | ¿Quién ganó el Mundial 2022? | Orquestador: fuera de alcance | Al unificar |

Consultas propias: RRHH ya tiene 3 (horas extra a la mitad, celular, fuera de alcance). Falta al
menos una que **combine dos áreas**, que se arma en el orquestador al unificar.

## 10. Decisiones que conviene leer antes de empezar
Están en `DECISIONES.md`, en la sección "Etapa 2: RRHH": el agente SQL como tool, el ahorro de
llamadas, la base en solo lectura, el modelo (por qué regresión logística, métricas, umbral 0,6 (antes 0,7),
"+10 con tope en 0"), las tools del modelo y la tabla de resultados. Cada decisión que tome Supply
también va ahí, con fecha y alternativas descartadas: es el insumo del informe.
