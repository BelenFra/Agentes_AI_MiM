# Handoff: seguir con el agente de RRHH (etapa 2)

Para empezar un chat nuevo de Claude Code en `C:\Users\belen\Documents\Projects\Agentes_AI_MiM`.
Primer mensaje sugerido: *"Leé `etapa2/rrhh/HANDOFF.md`, `CLAUDE.md` y `DECISIONES.md`, y seguimos con el agente de RRHH."*

Escrito el 2026-12-03. Entrega: **domingo 2026-12-06**. Unificar con Sofi: **jueves 3 o viernes 4**.

---

## Estado al 2026-12-06 (leer primero)
Pruebas extra sin Groq (bloque A): casos borde de las tools corregidos (umbral, extrapolación,
límites), tests de `ml_utils` y `sql_utils` (21 pruebas sin LLM pasan) y validación extra del modelo
(`validar_attrition.py` → `validacion_attrition.md`). Hallazgos en `DECISIONES.md` ("Validación
extra del modelo" y "Casos borde"). Umbral: 0,7 tenía recall 18% (F1
máximo en 0,35) → Belén eligió 0,6 (57 en riesgo); el prompt ahora pide transmitir los avisos de
las tools. Sofi todavía no subió Supply Chain. Falta el bloque B (pruebas con Groq) y volver a
correr la consulta 4 y la de horas extra con el umbral nuevo.

## Estado al 2026-12-04
Hechos los pasos 3, 4 y 5:
- Modelo de attrition entrenado (`entrenar_attrition.py`): regresión logística, AUC 0,81 en test.
  Utilidades en `ml_utils.py`.
- Tools `empleados_en_riesgo`, `factores_de_renuncia` y `simular_escenario`, con umbral 0,7 y el
  "+10 con tope en 0" (decisiones de Belén).
- Agente y `responder()` en `etapa2/rrhh/agentes.py`.
- `tests/test_rrhh.py` con pytest (`pytest tests/test_rrhh.py`): 8 pruebas sin LLM pasan; las 6
  con Groq se prenden con `$env:CORRER_GROQ = "1"` y `-k consulta_4`.

Consultas 2, 3, 4 y las 3 propias probadas con el agente (gpt-oss-120b): todas pasan (tabla en
DECISIONES.md, "Resultados de las consultas de RRHH con el agente"). Falta: commit y unificar
con Sofi (orquestador).

## Estado al cierre del 2026-12-03
Hechos los pasos 1 y 2 del plan de abajo. **Nada commiteado todavía** (`etapa2/`, `CLAUDE.md`,
`DECISIONES.md` y el CSV de la etapa 1 están sin commitear).
- **Paso 1 (RAG):** `buscar_en_manual(consulta)` en `etapa2/rrhh/tools.py`, índice propio
  (`indice_rrhh.faiss`, 15 chunks). Probado sin LLM con la consulta 2: trae las secciones 1.2 y 2.1.
- **Paso 2 (SQL):** `etapa2/rrhh/sql_utils.py` (genérico, para unificar con Sofi) +
  `consultar_empleados(pregunta)` en `tools.py`, que adentro llama a un agente SQL.
  `empleados.db` en solo lectura, con `renuncio` pasado a 1/0 (en el CSV es "Si"/"No" sin tilde).
  Consulta 3 probada con gpt-oss-120b: Atención al cliente 40,0% y CD Córdoba 43,1% (correcto), 2,7 s.
- Anotado en `CLAUDE.md` ("Pendiente de unificar": SQL y `invocar()`) y en `DECISIONES.md`.
  Avisarle a Sofi que se tocó `CLAUDE.md`.

**Sigue: paso 3 (modelo de attrition).** Definiciones propuestas, **a confirmar por Belén**:
- "En riesgo" = empleados con `renuncio = 0` y probabilidad >= 0,5 (umbral como parámetro).
- "Acercar 10 puntos al mercado" = sumar 10 a `sueldo_vs_mercado_pct` con tope en 0
  (-35 → -25, -4 → 0, +12 queda igual).

Después: paso 4 (agente RRHH + `responder()`), paso 5 (`tests/test_rrhh.py`), y unificar con Sofi.

---

## Cómo trabajo con Claude (Belén)
- Dame el código completo para copiar, no esqueletos con huecos.
- Explicá para qué sirve cada función y cada archivo, y definí los términos técnicos.
- Español rioplatense.
- Avisá antes de correr algo con Groq (gasta cupo) y avisá si una prueba va a tardar.
- Commit y push solo cuando te lo pida.

## Dónde quedó la etapa 1 (terminada y subida)
Último commit: `da06fb1` en `main`. Funciona con `streamlit run main.py` desde `etapa1/`.
- **Agentes:** estratega → redactor → revisor, armados con un `StateGraph`. El estratega corta el
  flujo si el pedido está fuera de alcance.
- **Reglas de la guía:** las fijas están en código (`etapa1/reglas_marca.py`). `controlar_pieza()`
  mide largos, emojis, hashtags y links inventados. El revisor recibe esas medidas y tiene una
  sola corrección extra.
- **Guardado:** lo hace **el código** (no un agente), llamando a la tool `guardar_pieza`, y solo
  si la pieza cumple las reglas.
- **Modelo de embeddings:** se carga en segundo plano al abrir la app con
  `precargar_modelo()` de `common/rag.py`. **`etapa2/main.py` también tiene que llamarlo.**
- Todas las decisiones, con su evidencia, están en `DECISIONES.md`, que es el insumo del informe.

**Cabos sueltos de la etapa 1:**
1. **`datos/etapa1/contenidos_aprobados.csv` no está commiteado** y tiene la fila
   "Descuento Cocina 15%", que es la de la **consulta 3**. La consigna pide entregar el CSV con
   "las 8 filas originales más las de las consultas de prueba de las dos etapas", así que esa
   fila va. Opciones:
   - commitearla tal cual;
   - volver a correr la consulta 3 con la versión final (la fila actual se guardó antes del
     control de links y de largos) y commitear esa.
2. **Falso positivo del control de links:** una pieza original del CSV usa `hornero.com.ar/jardin`.
   Si es el dominio real de la marca, `DIRECCION` en `reglas_marca.py` debería aceptarlo.
3. **Datos inventados que el código no detecta:** el redactor a veces inventa características
   ("control inteligente") o agrega "Bases y condiciones" sin promoción. Ya está anotado como
   limitación.
4. **Borrador del informe en Claude Docs:** "Informe TP Hornero: Etapa 1 (borrador)",
   https://claude.ai/artifact/6SMx91WfCihQdwZcEZhpjf. Hay que actualizarlo con:
   - el control en código;
   - el guardado por código;
   - la carga diferida.

   Además, hay un comentario sin responder: ¿re-medir los tiempos con 20b o aclarar que la
   tabla es con 120b?

## Qué me toca en la etapa 2: el agente de RRHH (`etapa2/rrhh/`)
Sofi hace Supply Chain (`etapa2/supply_chain/`). El orquestador (`etapa2/main.py`, `agentes.py`,
`tools.py`) lo armamos **las dos al unificar**: no tocarlo sola.

### Lo que pide la consigna para RRHH
- **Políticas:** RAG sobre `datos/etapa2/manual_politicas_rrhh.pdf`. Temas: trabajo híbrido,
  reintegro de gastos, capacitación, licencias, beneficios y código de conducta. **Nunca
  inventar políticas.**
- **Preguntas exploratorias:** un agente SQL con `SQLDatabaseToolkit` sobre `empleados.csv`, con
  la base abierta **en solo lectura**. No hacer una tool por cada tipo de pregunta.
- **Modelo de attrition** (probabilidad de renuncia), entrenado por nosotras como en la Clase 2,
  con tools para:
  - **predecir** (empleados en riesgo);
  - **interpretar** (qué variables pesan y en qué sentido);
  - **simular** escenarios.
- **Tools generales:** una sola `simular_escenario(variable, cambio)`, no una tool por variable.
- **Mínimo privilegio:** el agente de RRHH accede solo a los datos de RRHH.
- **Latencia:** se mide en el orquestador; ya está prevista en el contrato `responder()`.
- **Informe:** cómo entrenamos y validamos el modelo, y qué encontramos al interpretarlo.

### Consultas de prueba que son de RRHH
2. "¿Cuántos días por semana puedo trabajar remoto y cómo pido el reintegro de internet?" (RAG)
3. "¿Qué área tiene la mayor tasa de renuncia? ¿Y qué centro?" (SQL)
4. "¿Qué factores explican más las renuncias? ¿Cuántos empleados en riesgo dejarían de estarlo si
   acercamos los sueldos 10 puntos al mercado?" (interpretar + simular)

También hay que proponer al menos 2 consultas propias. Por ejemplo, una que combine RRHH y
Marketing, o un caso límite.

### Datos: `datos/etapa2/empleados.csv` (2.000 filas)
Columnas:
- `id_empleado`, `area`, `centro`, `nivel`, `modalidad` (remoto, presencial, ...)
- `antiguedad_anios`, `sueldo_bruto`, `sueldo_vs_mercado_pct` (por ejemplo, -35.0)
- `meses_sin_aumento`, `horas_extra_mes`, `distancia_km`, `ultima_evaluacion`
- `capacitaciones_ultimo_anio`, `satisfaccion_clima`
- `renuncio` (Sí/No) = target

Los datos son sintéticos pero tienen patrones reales: la evaluación compara las respuestas
contra esos patrones.

### Plan propuesto (a confirmar en el chat nuevo)
1. **RAG del manual:** reutilizar `common/rag.py`
   (`cargar_o_crear_indice(pdf, etapa2/rrhh/indice_rrhh.faiss, etapa2/rrhh/chunks_rrhh.json)`)
   y crear la tool `buscar_en_manual(consulta)`. Probarla sin LLM con la consulta 2.
2. **SQL:** pasar el CSV a SQLite en `etapa2/rrhh/empleados.db`. Abrirla en solo lectura con
   `sqlite:///file:...?mode=ro&uri=true` y armar el agente SQL con `SQLDatabaseToolkit`.
   Probarlo con la consulta 3. **Anotar las funciones en "Pendiente de unificar → SQL" de
   `CLAUDE.md`**, porque Sofi hace lo mismo con `ventas.csv`.
3. **Modelo de attrition:** script de entrenamiento aparte (`etapa2/rrhh/entrenar_attrition.py`):
   - split train/test, una regresión logística (interpretable) y quizás un árbol para comparar;
   - métricas: AUC, matriz de confusión;
   - guardarlo en `etapa2/rrhh/modelo_attrition.joblib`.

   Las tools:
   - `empleados_en_riesgo(umbral)`
   - `factores_de_renuncia()`, con coeficientes o importancias y su sentido
   - `simular_escenario(variable, cambio)`

   Definir en `DECISIONES.md`:
   - qué es "en riesgo": un umbral de probabilidad, aplicado a los empleados que no renunciaron;
   - cómo se interpreta "acercar 10 puntos al mercado": sumar 10 a `sueldo_vs_mercado_pct`
     hasta 0 como máximo, o sumar 10 sin tope.

   **Anotar las utilidades de guardar y cargar el modelo en "Pendiente de unificar → ML".**
4. **Agente RRHH:** `create_agent` con `crear_llm(esfuerzo="medium")`, las tools de arriba y un
   prompt con rol, alcance y la regla de no inventar políticas ni números. Exponerlo con
   `responder(pregunta) -> {"respuesta", "detalle"}` en `etapa2/rrhh/agentes.py`, usando
   `pasos_para_la_app`.
5. **Tests:** `tests/test_rrhh.py` con las consultas 2, 3 y 4.

## Reglas del repo (resumen de `CLAUDE.md`)
- **Imports absolutos desde la raíz:** `from common.config import crear_llm`,
  `from etapa2.rrhh.tools import ...`. Cada carpeta con código lleva un `__init__.py` vacío.
- **El LLM se crea siempre con `crear_llm()`.** Usar `"medium"` con tools y `"low"` sin tools.
  `max_tokens=4096`: no subirlo.
- **Archivos generados** (`.db`, `.faiss`, `.json`, `.joblib`): dentro de `etapa2/rrhh/`, nunca
  en `datos/` ni en `common/`.
- **Si hay que tocar `common/`, la raíz o `CLAUDE.md`,** avisarle a Sofi antes.
- **Groq (plan gratis):** 8.000 tokens por minuto y 200.000 por día por modelo y por key. Probar
  de a una consulta y probar las tools sueltas antes que el agente. Hoy el `.env` tiene
  `GROQ_MODELO=openai/gpt-oss-120b` porque se agotó el cupo de 20b. Volver a sacarlo cuando se
  libere.
- **Correr con el venv activado:** `venv\Scripts\activate`. Si el puerto 8501 queda ocupado por
  un Streamlit viejo, cerrarlo.
