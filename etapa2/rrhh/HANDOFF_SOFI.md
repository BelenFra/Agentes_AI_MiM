# Handoff para Sofi: dónde quedamos y cómo reusar lo de RRHH en Supply Chain

Lo escribió Belén (con Claude) el 2026-12-03 a la noche. Es para Sofi y para su Claude.
Primer mensaje sugerido en Claude Code: *"Leé `CLAUDE.md`, `DECISIONES.md` y
`etapa2/rrhh/HANDOFF_SOFI.md`, y seguimos con Supply Chain."*

Entrega: **domingo 2026-12-06**. Unificar: **viernes 4** a más tardar.

> Este archivo está en la carpeta de Belén (`etapa2/rrhh/`) porque cada una edita solo la suya.
> Sofi: leelo, pero si querés cambiar algo de `etapa2/rrhh/`, avisale a Belén.

---

## 1. Estado general

| Parte | Dueña | Estado |
|---|---|---|
| Etapa 1 (Marketing) | Belén | Terminada y pusheada. Corre con `streamlit run main.py` desde `etapa1/`. |
| `common/` (config, RAG, helpers) | Belén hasta unificar | Estable. No duplicar nada de ahí. |
| RRHH: políticas (RAG) | Belén | **Hecho y probado** (consulta 2, sin LLM). |
| RRHH: agente SQL | Belén | **Hecho y probado** (consulta 3, con Groq: respuesta correcta, 2,7 s). |
| RRHH: modelo de attrition + tools | Belén | Pendiente (viernes 4). |
| RRHH: agente + `responder()` | Belén | Pendiente. |
| Supply Chain | Sofi | En el repo no hay nada todavía (al menos, pusheado). |
| Orquestador (`etapa2/main.py`, `agentes.py`, `tools.py`) | Las dos | Se arma al unificar. No tocarlo sola. |

---

## 2. Lo que Supply Chain puede reusar YA: el agente SQL

La consigna pide lo mismo en las dos áreas: CSV → base SQLite **en solo lectura** → agente con
`SQLDatabaseToolkit`. Belén lo hizo genérico en **`etapa2/rrhh/sql_utils.py`** para que lo usen
las dos. Al unificar, ese archivo se mueve a `common/sql_utils.py` y solo cambia la línea del import.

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

## 3. Reglas que acordamos (detalle en `CLAUDE.md`)
- **Contrato con Streamlit:** cada área expone en su `agentes.py`
  `responder(pregunta) -> {"respuesta": str, "detalle": [{"titulo", "contenido"}]}`, usando
  `pasos_para_la_app` de `common/agent_utils.py`.
- **LLM:** siempre `crear_llm()` de `common/config.py`. `"medium"` para agentes con tools, `"low"`
  para los que no tienen. No subir `max_tokens`.
- **Archivos generados** (`.db`, `.joblib`, etc.) dentro de `etapa2/supply_chain/`, nunca en
  `datos/` ni en `common/`.
- **Imports absolutos desde la raíz**, y un `__init__.py` vacío en cada carpeta con código.
  `etapa2/__init__.py` ya existe.
- **Mínimo privilegio:** el agente de Supply solo ve `ventas.csv` y `pronostico_clima.csv` (y el
  MCP de clima). El de RRHH, solo `empleados.csv` y el manual.

## 4. Groq: cuidar el cupo
- 8.000 tokens por minuto y 200.000 por día, por modelo y por key. Una consulta con agente gasta
  entre 5.000 y 20.000 tokens.
- Probar las tools sin LLM primero; después, de a una consulta.
- Si se agota: `GROQ_MODELO=openai/gpt-oss-120b` en el `.env` (Groq cuenta el cupo por modelo).
- La consulta 3 de RRHH, con el agente SQL, gastó 3 llamadas al LLM y tardó 2,7 s.

## 5. Pendiente de unificar (la lista completa está en `CLAUDE.md`)
- **SQL:** `etapa2/rrhh/sql_utils.py` → `common/sql_utils.py`. Si Supply necesita algo distinto (por
  ejemplo, otra forma de preparar los datos), conviene sumarlo como parámetro, no hacer otra versión.
- **ML:** utilidades de guardar y cargar el modelo y de armar escenarios → `common/ml_utils.py`.
  El entrenamiento no se unifica (RRHH es clasificación; ventas, regresión). Supply necesita la
  misma idea de tool general: `simular_escenario(variable, cambio)`, no una tool por variable
  (consulta 6: "si el cobre sube 20%...").
- **`invocar()`** → `common/agent_utils.py`.
- **Latencia:** se mide en el orquestador con `time.perf_counter()` y va en el detalle de la app.
- **`etapa2/main.py`** tiene que llamar a `precargar_modelo()` de `common/rag.py` al abrir (lo
  necesita el RAG de RRHH y el de Marketing). Copiar cómo lo hace `etapa1/main.py`.

## 6. Consultas de prueba de la etapa 2 y quién las cubre
| # | Consulta (resumida) | Área | Estado |
|---|---|---|---|
| 1 | Post de Instagram Premium sobre aires | Marketing (etapa 1, se importa) | Listo |
| 2 | Días de remoto + reintegro de internet | RRHH, RAG | Tool lista |
| 3 | Área y centro con mayor tasa de renuncia | RRHH, SQL | Lista y probada |
| 4 | Factores de renuncia + simular +10 puntos de sueldo | RRHH, modelo | Pendiente |
| 5 | Categoría que más vendió en 2025 y región | Supply, SQL | Sofi |
| 6 | Cobre +20%: caída de Electro y Aires | Supply, modelo (simular) | Sofi |
| 7 | Aires en Cuyo la semana que viene según pronóstico | Supply, modelo + MCP de clima | Sofi |
| 8 | ¿Quién ganó el Mundial 2022? | Orquestador: fuera de alcance | Al unificar |

Además hay que proponer al menos 2 consultas propias (por ejemplo, una que combine dos áreas).

## 7. Decisiones que conviene leer antes de empezar
Están en `DECISIONES.md`, en la sección "Etapa 2: RRHH": el agente SQL como tool, el ahorro de
llamadas, la base en solo lectura y el pase de "Si"/"No" a 1/0. Cada decisión que tome Supply
también va ahí, con fecha y alternativas descartadas: es el insumo del informe.
