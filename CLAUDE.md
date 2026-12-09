# TP Hornero: sistema multiagente

TP en pareja (Belén y Sofi). Entrega: **domingo 6/12/2026**. Consigna: `Consigna_TP.pdf`.
Repo: https://github.com/BelenFra/Agentes_AI_MiM (privado).

## Quién hace qué

Cada carpeta tiene una sola dueña. Claude solo edita la carpeta de quien lo está usando.
Si hace falta un cambio en la carpeta de la otra, lo anota en "Pendiente de unificar" y no la toca.

| Carpeta | Contenido | Dueña |
|---|---|---|
| `common/` | Código compartido: `config.py`, `agent_utils.py`, `rag.py` (y después `sql_utils.py`, `ml_utils.py`) | Belén hasta la unificación; después, cambios solo de común acuerdo |
| `etapa1/` | Etapa 1: agentes de marketing (estratega, redactor, revisor), reglas fijas de la guía (`reglas_marca.py`), índice de la guía de marca | Belén |
| `etapa2/rrhh/` | Etapa 2: agente de RRHH (políticas con RAG, SQL de empleados, modelo de attrition) | Belén |
| `etapa2/supply_chain/` | Etapa 2: agente de logística (SQL de ventas, modelo de ventas, clima con MCP) | Sofi |
| `etapa2/main.py`, `agentes.py` y `tools.py` | Integración final: el orquestador. Se arman a partir de la plantilla de la cátedra, que hoy está en la raíz | Las dos, solo al unificar |
| `datos/` | CSV y PDF originales: **solo lectura** | Nadie los modifica, salvo `contenidos_aprobados.csv`, que escribe el agente de marketing |
| `tests/` | Pruebas de consultas de cada área (un archivo por área) | Cada una el suyo |

## Estructura de la entrega y cómo se corre

La consigna pide dos carpetas, `etapa1/` y `etapa2/`, cada una con su `main.py`, `agentes.py` y `tools.py`,
y que cada una corra por separado con `streamlit run main.py` **desde su carpeta**. No renombrarlas.
`common/` y `datos/` están en la raíz y las usan las dos etapas: tienen que ir también en el zip.

- **Imports absolutos desde la raíz del repo**: `from common.config import crear_llm`,
  `from etapa1.tools import ...`, `from etapa2.rrhh.tools import ...`. Nunca `from tools import ...`
  (hay más de un `tools.py`).
- **Cada `main.py` suma la raíz a `sys.path`** antes de importar los agentes. Copiar esas líneas de `etapa1/main.py`.
- Para probar un módulo suelto, desde la raíz: `python -m etapa1.agentes`.
- Cada carpeta con código lleva un `__init__.py` vacío.
- La etapa 2 reutiliza Marketing importándolo: `from etapa1.agentes import responder`.

## Cómo se entrega (versión del 2026-12-08)

`entrega/TP_IAGen_2026_FRANCO_APELLIDO.zip` es la entrega armada desde `main` y probada
(descomprimida en una carpeta limpia, las dos apps arrancan). Lleva `etapa1/`, `etapa2/`, `common/`,
`datos/`, `contenidos_aprobados.csv` suelto, el informe en Word, `requirements.txt`, `.env.example` y
`LEEME.txt`. No lleva `.env`, `venv/`, tests ni notas internas.

1. Sumar los cambios que falten y commitearlos en `main`.
2. Completar la portada de `informe/Informe_TP_Hornero.docx` (apellido de Sofi y los dos legajos).
3. Exportar el informe a PDF desde Word: **la consigna pide PDF**. En el zip va el PDF, no el Word.
4. Si cambió código, reemplazar en el zip las carpetas tocadas (sin `.env` ni `venv/`) y renombrarlo
   `TP_IAGen_2026_FRANCO_<APELLIDO>.zip`.
5. Subirlo al campus. Cada día de demora resta 4 puntos; desde el sábado 12/12, desaprobado.

El CSV `datos/etapa1/contenidos_aprobados.csv` ya tiene las 8 filas originales más las 4 piezas de
las consultas de prueba. **No guardar piezas al probar la app**, o entran a la entrega.

Repo: https://github.com/BelenFra/Agentes_AI_MiM · Zip:
https://github.com/BelenFra/Agentes_AI_MiM/blob/main/entrega/TP_IAGen_2026_FRANCO_APELLIDO.zip

```
Agentes_AI_MiM/
├── etapa1/              Marketing: main.py, agentes.py, tools.py, memoria.py, resolvedor.py,
│                        reglas_marca.py, índice FAISS de la guía            → va en el zip
├── etapa2/              main.py, agentes.py, tools.py, flujo.py (supervisor), contexto.py → zip
│   ├── rrhh/            agente de RRHH: RAG del manual, SQL de empleados, modelo de attrition
│   └── supply_chain/    agente de Supply: SQL de ventas, modelo de ventas, clima por MCP
├── common/              config.py (crear_llm), rag.py, agent_utils.py, trazabilidad.py → zip
├── datos/               CSV y PDF de la consigna, contenidos_aprobados.csv            → zip
├── informe/             Informe_TP_Hornero.docx y los diagramas (en el zip va el PDF)
├── entrega/             TP_IAGen_2026_FRANCO_APELLIDO.zip
├── tests/               pytest (sin Groq) y auditoría con Groq                    (no va)
├── DECISIONES.md        decisiones de diseño con alternativas: insumo del informe  (no va)
├── CLAUDE.md            reglas del repo y esta guía de entrega                     (no va)
├── requirements.txt, .env.example                                                → zip
└── main.py, agentes.py, tools.py, ejemplo_mcp.py   plantilla de la cátedra       (no va)
```

## Reglas que respetan las dos partes

Son las tres cosas que más cuesta cambiar al unificar. No cambiarlas sin avisar a la otra.

1. **Lo que devuelve cada agente a Streamlit.** Cada área expone, en su `agentes.py`, una función
   `responder(pregunta: str) -> dict` que devuelve:
   - `"respuesta"`: str con el texto final del chat.
   - `"detalle"`: list de `{"titulo": str, "contenido": str}` con los pasos intermedios.
     Usar `pasos_para_la_app(resultado)` de `common/agent_utils.py`.
2. **El LLM se crea siempre con `crear_llm()` de `common/config.py`.** No crear `ChatGroq` a mano.
   `crear_llm(esfuerzo="medium")` para agentes con tools; `"low"` (por defecto) para los que no usan
   tools. Ver "Límites de Groq". La API key sale del `.env` de la raíz (nunca escribirla en el código).
3. **Rutas.** Los datos se leen con `RUTA_DATOS` de `common/config.py` (`datos/etapa1/`, `datos/etapa2/`).
   Todo lo que se genera (bases `.db`, índices FAISS, chunks, modelos `.joblib`) se guarda
   **dentro de la carpeta de cada área**, nunca en `datos/` ni en `common/`.

## Componentes compartidos (ya existen, no duplicar)

- **RAG**: `common/rag.py` es el único motor. `cargar_o_crear_indice(ruta_pdf, ruta_indice, ruta_chunks)`
  y `buscar(indice, chunks, consulta, k)`. Marketing lo usa con la guía de marca; RRHH, con
  `manual_politicas_rrhh.pdf` y su propio índice en `etapa2/rrhh/`. El modelo de embeddings se
  carga recién en la primera búsqueda; cada `main.py` llama a `precargar_modelo()` al abrir para
  cargarlo en segundo plano (ver `etapa1/main.py`).
- **Helpers de agentes**: `preguntar`, `mostrar_pasos` y `pasos_para_la_app` en `common/agent_utils.py`.
- **Configuración**: `RUTA_DATOS`, `MODELO` y `crear_llm()` en `common/config.py`.

## Evaluación y observabilidad

- **Pasos intermedios y trazabilidad de tools**: `pasos_para_la_app` (en `common/agent_utils.py`).
- **Latencia** (obligatoria en la etapa 2, se muestra en el detalle de la app): medir con `time.perf_counter()` alrededor de la invocación. Si las dos la necesitan,
  se agrega como helper en `common/agent_utils.py` (anotarlo en "Pendiente de unificar").
- **Testing de consultas**: `tests/test_<area>.py` con pytest (`pytest tests/`), con las consultas de ejemplo
  de cada área. Las que llaman a Groq van con `skipif` y se prenden con `$env:CORRER_GROQ = "1"`
  (ver `tests/test_rrhh.py`).

## Límites de Groq (leer antes de probar)

El 2026-12-02 agotamos el cupo diario de una API key haciendo pruebas. Plan gratis, por modelo y por key:
- **8.000 tokens por minuto.** Cada pedido cuenta prompt + `max_tokens`; por eso `max_tokens=4096`
  en `crear_llm()`. No subirlo (con 8.192 da error 413).
- **200.000 tokens por día**, en ventana móvil de 24 h (error 429 "tokens per day"). Una consulta
  de la etapa 1 gasta ~10.000 a 20.000 tokens: alcanza para ~10 a 15 consultas por día.

Cómo cuidarlo:
- Probar de a una consulta, no tandas. Antes de una tanda (o de pedirle a Claude que pruebe), avisar.
- Probar las tools sueltas (sin LLM) antes de probar el agente entero.
- Cada una usa su propia key: los cupos son independientes.
- Si se agota el cupo: agregar `GROQ_MODELO=openai/gpt-oss-120b` al `.env` (Groq cuenta el cupo por
  modelo). Solo modelos `gpt-oss` (usan `reasoning_effort`). Volver a sacarlo cuando se libere.
- Errores típicos de gpt-oss-20b: nombre de tool roto (400 `tool_use_failed`) y respuesta vacía.
  `invocar()` de `etapa1/agentes.py` reintenta en esos casos.

## Decisiones de diseño

Cada decisión, con por qué y alternativas descartadas, se anota en `DECISIONES.md`: es el insumo del informe.

## Pendiente de unificar

Funciones que hace cada una por su lado y al final se juntan en `common/`.
**Cada vez que una crea una función de este tipo, la anota acá** (archivo, nombre, firma y qué devuelve).
Unificar el jueves 3 o el viernes 4 de diciembre, no el domingo: después hay que probar los tres agentes juntos.

### SQL (CSV → SQLite, conexión de solo lectura, agente SQL) → `common/sql_utils.py`
- RRHH (Belén): `etapa2/rrhh/sql_utils.py`, ya genérico (pasarlo a `common/` casi sin cambios):
  - `crear_base_sqlite(ruta_csv, ruta_db, tabla, preparar=None) -> Path`: CSV → tabla SQLite si la
    base no existe. `preparar(df) -> df` opcional (RRHH lo usa para pasar `renuncio` de Si/No a 1/0).
  - `abrir_solo_lectura(ruta_db, sample_rows=3) -> SQLDatabase`: abre con `?mode=ro&uri=true`.
  - `crear_agente_sql(llm, db, descripcion_datos) -> agente`: `create_agent` con las tools de
    `SQLDatabaseToolkit` **sin `sql_db_query_checker`** (hace una llamada extra al LLM), con el
    esquema y la descripción de columnas ya en el prompt.
  - `respuesta_con_sql(resultado) -> str` (2026-12-08): respuesta del agente SQL + `SQL:` con las
    consultas que se ejecutaron sin error, armado por código. La usan `consultar_empleados` y
    `consultar_ventas` (Supply). Ver `DECISIONES.md`.
- Supply (Sofi): _pendiente_

### ML (guardar y cargar modelo, armar escenarios para simular) → `common/ml_utils.py`
- RRHH (Belén): `etapa2/rrhh/ml_utils.py`, ya genérico:
  - `guardar_modelo(modelo, ruta, **metadatos) -> Path`: guarda en un `.joblib` un dict con
    `modelo`, `fecha` y los metadatos (variables, métricas...).
  - `cargar_modelo(ruta) -> dict`: devuelve ese dict (error claro si no existe el archivo).
  - `aplicar_escenario(datos, variable, cambio, tipo="puntos"|"porcentaje", minimo=None,
    maximo=None) -> DataFrame`: copia de los datos con una variable cambiada (+N puntos o +N%),
    con topes opcionales que no empeoran a quien ya estaba fuera del tope. Sirve para
    "cobre +20%" (`tipo="porcentaje"`).
- Supply (Sofi): _pendiente_
- Ojo: el entrenamiento **no** se unifica (clasificación y regresión son problemas distintos). Solo se unifican las utilidades.

### Otros
- `common/agent_utils.py`: `pide_guardado(mensaje) -> bool`, barrera compartida de orden
  afirmativa y negación para escrituras; `evidencias_de_tools(resultado) -> list[dict]`,
  con herramienta, parámetros, contenido, estado y fecha. La refactorización de Etapa 2
  está documentada en la última sección de `DECISIONES.md`.
- `invocar(agente, texto, intentos=3) -> (respuesta, resultado)`: reintenta ante 400
  `tool_use_failed` o respuesta vacía. Está en `etapa1/agentes.py` y copiada en
  `etapa2/rrhh/tools.py`. Moverla a `common/agent_utils.py`.
- `resolver_turno(...)`: el orquestador nuevo de la etapa 2 (Sofi, 2026-12-07) ya no lo usa; se
  movió a `etapa1/resolvedor.py` (lo usa la memoria de la app de la etapa 1, `etapa1/memoria.py`).
  `etapa2/contexto.py` ahora es la memoria de tareas del supervisor.
- **Unificación 2026-12-07 (Belén):** se unió la rama `sofi` (orquestador nuevo y trazabilidad)
  con `main`. `crear_llm` conserva `temperatura` (Sofi) y `max_retries=5` (Belén).
  `tests/test_contratos_locales.py` ahora copia también las constantes de `etapa1/agentes.py`
  (PROMOCION, TIPO_PROMO...) y las funciones nuevas de legales; el verificador LLM se apaga ahí.
  El test de la app de la etapa 1 simula `etapa1.resolvedor.resolver_turno`.
- **Para Sofi, cambios de Belén en `etapa2/supply_chain/` (2026-12-07):** en la consulta 7 de la
  consigna el LLM escribió la categoría distinto y el `ValueError` cortó al agente de Supply.
  Se agregó `normalizar(valor, columna)` en `escenarios.py` (mayúsculas, tildes, singular) y
  `pronosticar_ventas_con_clima` y `simular_escenario_ventas` devuelven `{"error": ...}` al LLM
  en vez de lanzar. Ver `DECISIONES.md`, consultas de prueba de la etapa 2.
  También: `interpretar_modelo_ventas` devuelve `sensibilidad_por_categoria` (sentido de cada
  variable por categoría) y `_resumen_interpretacion` en `agentes.py` lo muestra.
  `matplotlib` se agregó a `requirements.txt` (lo usa `etapa2/rrhh/validar_attrition.py`).
- **Para Sofi, cambios de Belén en archivos compartidos (2026-12-06):**
  - `common/config.py`: `max_retries` vuelve de 1 a 5. Con 1, la librería no esperaba ante el
    429 por tokens por minuto, y las consultas de la etapa 1 (5 a 7 llamadas seguidas) cortaban
    con error. Se mantiene `request_timeout=60`. Si lo bajaste por otro motivo, avisá.
  - `etapa2/contexto.py`: en `INSTRUCCIONES` se aclara que `pedido_resuelto` es la instrucción
    para el especialista, escrita como un pedido, y nunca la pieza. En una prueba, el resolvedor
    devolvió la pieza entera con un 15% inventado; tu control la rechazó, pero el seguimiento
    fallaba. Con la aclaración, la misma prueba devolvió un pedido.
- **Para Sofi, app de la etapa 2 (Belén, 2026-12-07):** `etapa2/main.py` tiene ahora el mismo
  diseño que la etapa 1: faltaban los estilos de la barra superior, la caja de texto, el botón
  "Nuevo chat" (queda dentro de un tooltip, por eso el selector es `div.stButton button`) y el
  texto claro. Solo cambió el diseño: no guarda historial y `responder()` no cambió.
  (2026-12-08: la etapa 1 tampoco guarda historial; se sacaron la barra lateral,
  `etapa1/conversaciones.json` y `HORNERO_DIR_CONVERSACIONES`.)
- **Para Sofi, `etapa2/agentes.py` (Belén, 2026-12-07):** con gpt-oss-20b el supervisor copió la
  marca `[Mensaje 4]` del historial (`contexto.py` la agrega) al principio de su respuesta. Se
  borra con `MARCA_MENSAJE` solo a comienzo de línea; test en `tests/test_marketing_local.py`.
  Además, el control de cita literal de `delegar` comparaba letra por letra: una consulta pegada
  del PDF (con salto de línea) llegaba del modelo con un espacio y se rechazaba hasta agotar las
  6 rondas ("Llegué al límite de pasos"). Ahora compara con `unir_espacios` (espacios y saltos
  cuentan igual; las palabras tienen que coincidir) y la pista de fragmentos va sin saltos.
  También hay un control de contactos en la respuesta final del supervisor
  (`contactos_no_confirmados`): con gpt-oss-20b contestó solo e inventó "atencion@hornero.com".
  Mails, links y teléfonos que no estén en la pregunta, los mensajes del usuario, las salidas de
  las tools o la memoria de tareas se reemplazan por "[contacto no confirmado]", con un aviso al
  final y el paso "Control de contactos" en el detalle. Se aplica antes de insertar las piezas
  (ya controladas por Marketing). `DIRECCION` propia: la de `etapa1/reglas_marca.py` corta
  `hornero.com.ar` en `hornero.com`. Teléfonos: `telefonos_no_confirmados` de la etapa 1.
  Referencias de piezas: `delegar_marketing` y `recuperar_tarea` le daban nombres distintos a la
  misma pieza (`[[pieza:t1:r5:d1]]` y `[[pieza:t1]]`); el control exigía las dos y el turno se
  agotaba alternando. Ahora `Sesion.referencia_de_pieza` reutiliza el nombre si la misma tarea y
  el mismo texto ya se entregaron en el turno (versiones y variantes distintas siguen con nombres
  distintos). Si tras un recordatorio el modelo sigue sin poner la referencia, el código agrega la
  pieza (evento `piezas_agregadas_por_codigo`). Al cortar por límite, las salidas no se repiten.
  `MAX_RONDAS` se puede cambiar con `HORNERO_MAX_RONDAS` en el `.env` (por defecto 6) y hay un
  tope opcional de tokens del supervisor por turno, `HORNERO_MAX_TOKENS_TURNO` (sin definir: sin
  tope; corta lo que llegue primero). Para pruebas Belén los tiene en 50 rondas y 1.000.000 tokens.
  Control de respuesta rota: dos veces el 120b escribió ~1.300 tokens de puntos, saltos de línea
  y espacios invisibles al recibir la pieza de Marketing. `respuesta_rota()` lo detecta (umbrales
  calibrados con `tests/resultados_groq`: ninguna respuesta buena se marca), también una respuesta
  cortada por `finish_reason == "length"`. Se reintenta una vez sin la respuesta rota y con un
  aviso; si vuelve a fallar, se muestran las salidas de los especialistas.
  Control de guardado: `afirma_guardado_falso()` agrega una aclaración si la respuesta dice
  "quedó guardado/registrado" y ninguna tarea tiene estado "guardado". Ojo: en la prueba P1 del
  informe (`tests/resultados_groq/prueba_2.json`) el supervisor dijo "La pieza generada está
  guardada" y el CSV no cambió; con este control ahora se aclara.
- **Unificación acordada, a hacer después (Belén, 2026-12-07):**
  - Mover `etapa2/rrhh/sql_utils.py` y `ml_utils.py` a `common/` y cambiar los imports en el
    mismo cambio: RRHH (`tools.py`, `entrenar_attrition.py`, `validar_attrition.py`), Supply
    (`tools.py`, `escenarios.py`, `entrenar_ventas.py`; avisar a Sofi) y `tests/test_rrhh.py`.
    Alternativa sin cortar a Sofi: dejar en `etapa2/rrhh/` un reexport de una línea
    (`from common.sql_utils import *`) hasta que ella cambie sus imports.
    No hace falta reentrenar: ningún `.joblib` referencia `ml_utils` (verificado el 2026-12-07).
  - Unificar `invocar` en `common/agent_utils.py`: hoy hay tres versiones (`etapa1/agentes.py`,
    `etapa2/rrhh/tools.py` con 2 intentos y `_invocar` en `etapa2/supply_chain/agentes.py`).
  - Correr `pytest tests/` después del cambio.
- **Supervisor de la etapa 2 (Belén, 2026-12-08):** el diseño por defecto pasa a ser el **flujo
  fijo** (`etapa2/flujo.py`: planificar → ejecutar → componer). El supervisor libre anterior
  (`_responder` en `etapa2/agentes.py`) queda con sus defectos corregidos y se activa con
  `HORNERO_SUPERVISOR=libre` en el `.env`. Por qué, mediciones y cómo seguir probándolo:
  `DECISIONES.md` ("Supervisor de flujo fijo…") y `etapa2/SUPERVISOR_LIBRE.md`.
  `tests/conftest.py` fija el libre en los tests, porque `tests/test_etapa2.py` simula sus partes
  internas.
- **Zip de entrega:** la consigna nombra solo `etapa1/`, `etapa2/`, el CSV y el PDF, pero las dos
  etapas importan `common/` y leen `datos/`. Decisión: incluir `common/` y `datos/` en el zip y
  aclararlo en el informe (descartado: meter `common/` dentro de `etapa1/`, cambia todos los imports).
- _(anotar acá cualquier otra función que aparezca repetida)_

## Cómo trabajamos con git

- Cada una tiene su clon local, fuera de Google Drive, con su propio `venv/` y su `.env` (copiar `.env.example`).
- `git pull` antes de empezar a trabajar; commit y `git push` a `main` seguido, apenas algo funciona.
- Como cada una toca solo sus carpetas, no debería haber conflictos. Si hay que tocar `common/`,
  la raíz o este archivo, avisar a la otra antes.
- Nunca subir `.env` ni `venv/` (ya están en `.gitignore`).
