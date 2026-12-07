# Decisiones de diseño (insumo para el informe)

Cada decisión con: qué elegimos, por qué y qué alternativas descartamos. La consigna pide en el
informe "las decisiones de diseño y las alternativas que descartaron" y las "limitaciones conocidas".
Anotar acá apenas se toma una decisión, con la fecha. Formato: **Decisión**, Por qué, Alternativas, Evidencia.

---

## Estructura del proyecto

### Código compartido en `common/` (2026-12-02)
- **Decisión:** un único motor RAG (`common/rag.py`), una única forma de crear el LLM
  (`common/config.py`) y helpers comunes (`common/agent_utils.py`), que usan las dos etapas.
- **Por qué:** Marketing y RRHH necesitan el mismo RAG con distinto documento; las tres áreas
  necesitan el mismo LLM. Duplicarlo haría que una mejora en un lado no llegue al otro.
- **Alternativas:** una copia del RAG en cada área (descartada: duplicación); construir todos los
  módulos comunes antes de empezar (descartada: frena el trabajo en paralelo). SQL y ML se hacen
  por separado y se unifican al final (ver "Pendiente de unificar" en `CLAUDE.md`).

### Carpetas `etapa1/` y `etapa2/` (2026-12-02)
- **Decisión:** respetar las dos carpetas que pide la consigna, cada una con su `main.py`; la
  etapa 2 importa el flujo de Marketing de `etapa1/` en vez de copiarlo.
- **Por qué:** la consigna evalúa la etapa 1 por separado y pide reutilizarla en la etapa 2.

---

## Etapa 1: Marketing

### Tres agentes en secuencia: estratega → redactor → revisor (2026-12-02)
- **Decisión:** el estratega decide QUÉ comunicar (lee historial y guía y arma un brief), el
  redactor escribe la pieza y el revisor controla la guía, corrige y guarda si se pidió.
- **Por qué:** replica el proceso manual que describe el negocio (alguien define, alguien
  escribe, alguien revisa). Cada agente tiene una responsabilidad clara.
- **Alternativas:** un solo agente que haga todo (descartada: la consigna pide tres y mezcla
  responsabilidades); revisor que devuelva la pieza al redactor si falla (descartada por ahora:
  suma llamadas al LLM y el límite de Groq es ajustado; el revisor corrige él mismo).

### El código decide qué recibe cada agente (2026-12-02)
- **Decisión:** solo el estratega ve el historial y busca en la guía. El redactor recibe el brief
  + las reglas del canal. El revisor recibe el brief + las reglas + el borrador.
- **Por qué:** lo pide la consigna ("el revisor recibe la pieza y no todo el historial"), y
  además cada búsqueda es una llamada extra al LLM.
- **Evidencia:** con los tres agentes buscando en la guía, una consulta hacía ~10 llamadas y
  tardaba 60 a 145 s; con solo el estratega buscando, ~5 llamadas.

### Las reglas fijas de la guía van en código, no en el RAG (2026-12-02)
- **Decisión:** la tabla de reglas por canal, las palabras prohibidas y los textos legales están
  en `etapa1/reglas_marca.py`; el código se las pasa al redactor y al revisor según el canal.
  El RAG (`buscar_en_guia`) queda para el texto corrido: tono por segmento, recuperación de
  detractores, ejemplos.
- **Por qué:** al extraer el texto del PDF, las tablas se desordenan (las columnas se mezclan) y
  el chunking de 500 caracteres puede partirlas. En una prueba, el revisor no detectó que faltaba
  el hashtag obligatorio #HorneroEnCasa porque la regla le llegó ilegible.
- **Alternativas:** mejorar la extracción de tablas con `pdfplumber.extract_tables()` y meterlas
  como chunks aparte (posible, pero más complejo); confiar en el RAG para todo (descartada).
- **Costo:** si cambia la guía, hay que actualizar el archivo a mano.

### La tool de escritura solo existe cuando el pedido dice "guardar" (2026-12-02)
- **Decisión:** hay dos versiones del revisor; solo la que se usa cuando el pedido contiene
  "guard" (guardalo, guardala, guardar) tiene la tool `guardar_pieza`.
- **Por qué:** mínimo privilegio. El código decide si se puede escribir, no el LLM.
- **Alternativas:** darle siempre la tool y pedirle en el prompt que solo guarde si se lo piden
  (descartada: depende de que el LLM obedezca).

- **Cambio (2026-12-03):** ver "El código guarda la pieza aprobada". El revisor ya no tiene tools;
  el mínimo privilegio se mantiene y es más fuerte: ningún agente puede escribir en el historial.

### El código guarda la pieza aprobada, no el agente (2026-12-03)
- **Decisión:** si el pedido dice "guardá", después del revisor y del control automático el código
  llama a la tool `guardar_pieza` con el canal y el segmento del brief, el "NOMBRE INTERNO" que
  propone el revisor y el texto de la pieza final (sin "Imagen sugerida"). Si la pieza todavía no
  cumple las reglas medidas, no se guarda y el chat lo avisa. La llamada aparece en el detalle de
  la app como "Tool llamada por el código: guardar_pieza".
- **Por qué:** cuando guardaba el revisor, el resultado no era confiable: guardó la misma pieza 3
  veces (por reintentos), después 2 versiones distintas de una pieza, y con gpt-oss-120b escribió
  la llamada como texto (`<guardar_pieza .../>`) y no guardó nada. Además, el agente guardaba antes
  de que el código midiera la pieza, así que podía quedar guardada una versión que no cumplía.
  Guardar es una acción determinística (siempre los mismos 4 datos): no necesita que el LLM decida.
- **Alternativas:** que guarde el agente y el código lo haga de respaldo si no guardó (descartada:
  hay que detectar si guardó y qué versión, y suma una llamada con `medium`); dejar al agente con
  `ToolCallLimitMiddleware` (descartada: evitaba duplicados pero no que dejara de guardar).
- **Costo:** la tool de escritura existe y se usa, pero no la elige un agente. Es una decisión a
  justificar en el informe si la consigna espera que un agente la llame.
- **Ahorro:** el revisor pasa a `low` siempre (antes, `medium` cuando había que guardar) y hace una
  llamada menos al LLM (la de la tool).

### Instrucción explícita de no inventar datos (2026-12-02)
- **Decisión:** los tres prompts incluyen la misma instrucción: no inventar precios, plazos,
  fechas, códigos, stock, links, garantías ni características de productos, y no agregar
  promociones que el pedido no menciona; dejar marcadores como [fecha de inicio] o [link].
- **Evidencia:** cada punto de la lista salió de un error real en las pruebas: el redactor
  inventó que los aires eran "inverter" y se controlaban "con el celular"; en WhatsApp inventó
  el link "https://horter.no/culinaria"; en el push de Recurrentes agregó "cuotas sin interés" y
  "garantía", que el pedido no mencionaba.

### Pedidos fuera de alcance: el estratega corta el flujo (2026-12-02)
- **Decisión:** si el pedido no es una pieza de marketing, el estratega responde
  "FUERA DE ALCANCE: motivo" sin usar tools, y una arista condicional del grafo
  (`add_conditional_edges`) termina el flujo sin pasar por el redactor ni el revisor.
- **Por qué:** la consigna pide que cada prompt tenga alcance. Sin esto, "¿quién ganó el
  Mundial?" terminaba en un email inventado sobre una "nueva colección". Además ahorra tokens:
  una sola llamada al LLM en vez de cinco.
- **Alternativas:** un agente clasificador antes del estratega (descartada: una llamada más y un
  cuarto agente); un filtro por palabras clave en el código (descartada: frágil).

### La tool de escritura no duplica filas (2026-12-02)
- **Decisión:** `guardar_pieza` revisa si el mismo texto ya está en el historial y, si está, no
  lo agrega de nuevo.
- **Evidencia:** en una prueba, la misma pieza de WhatsApp quedó guardada 3 veces (el revisor
  guardó, devolvió una respuesta vacía y `invocar()` reintentó el agente entero).
- **Alternativas:** no reintentar nunca a un agente que ya usó una tool que escribe (más
  complejo); que el código guarde en vez del agente (descartada por ahora: la consigna pide una
  tool de escritura).
- **Complemento (2026-12-03):** el control por texto idéntico no alcanzó: en la medición de
  tiempos el revisor llamó dos veces a `guardar_pieza` con textos apenas distintos y quedaron dos
  filas. Ahora el revisor que guarda tiene `ToolCallLimitMiddleware(tool_name="guardar_pieza",
  run_limit=1)` de LangChain: como máximo una escritura por pedido. Probado con un modelo
  simulado que intenta guardar dos veces: escribe una sola.

### Datos de contacto en la regla de no inventar (2026-12-03)
- **Evidencia:** el email de recuperación inventó "soporte@hornero.com" y un teléfono de WhatsApp.
  Se agregaron mails y teléfonos a `NO_INVENTAR`, con el marcador [mail de contacto].

### Largos, emojis y hashtags se miden en código, no los cuenta el LLM (2026-12-03)
- **Decisión:** `controlar_pieza(pieza, canal)` (en `etapa1/reglas_marca.py`) mide la pieza con los
  límites de cada canal (`LIMITES_POR_CANAL`): caracteres (en Push, título y texto por separado; en
  Email, caracteres del asunto y palabras del cuerpo), emojis y hashtags (y #HorneroEnCasa en
  Instagram). El revisor recibe esas medidas como "CONTROL AUTOMÁTICO" junto con el borrador. Después
  el código mide la pieza final y, si todavía no cumple, el revisor tiene una sola corrección más.
  Las medidas quedan en el detalle de la app.
- **Por qué:** el LLM no cuenta caracteres (ve tokens, no letras). En una prueba, el revisor
  "recortó a 90 caracteres" un push borrando palabras sueltas ("Descubrí la generación de aires
  combina...") y afirmó "ningún emoji" en una pieza que tenía 👉.
- **Alternativas:** pedirle al LLM que cuente con más énfasis en el prompt (no sirve: no puede);
  que el código recorte el texto (descartada: corta frases a la mitad); reintentar hasta que cumpla
  (descartada: cada intento gasta cupo de Groq; con uno alcanza en la mayoría de los casos).

- **Complemento (2026-12-03): links y mails inventados.** `controlar_pieza` también busca links,
  dominios y mails escritos en la pieza (`http...`, `www...`, `bit.ly/...`, `algo.com`,
  `x@y.com`). Ningún pedido los trae, así que si aparecen son inventados: el revisor tiene que
  cambiarlos por [link] o [mail de contacto], y una pieza que los tenga no se guarda.
  - **Evidencia:** pese a `NO_INVENTAR` en los tres prompts, aparecieron "horter.no/culinaria",
    "soporte@hornero.com" y, ya con el control de largos, "bit.ly/SillonesPremium", que el revisor
    aprobó y quedó guardado. Probado sin LLM con esos tres casos: los detecta todos, sin marcar
    `[link]`, "Link en la bio" ni números como "3.5".
  - **Límite:** otros datos inventados (características de productos, beneficios) no se pueden
    detectar con una regla fija; para esos sigue dependiendo del prompt.

### El modelo de embeddings se carga en segundo plano (2026-12-03)
- **Decisión:** `common/rag.py` ya no carga el modelo al importarse: `obtener_modelo()` lo carga la
  primera vez que hace falta, y `etapa1/main.py` lanza esa carga en un hilo aparte
  (`precargar_modelo()`) apenas abre la página, mientras la persona escribe.
- **Por qué:** importar torch y sentence_transformers y cargar el modelo tardaba 13 s en caliente y
  21,5 s en frío, y la página no abría hasta terminar.
- **Evidencia:** la app queda lista en ~2,6 s (importar agentes y tools, sin torch). La carga del
  modelo sigue tardando ~25 s en frío, pero corre mientras se escribe la consulta; una búsqueda que
  llega antes espera a esa carga (un candado evita cargarlo dos veces) y las siguientes tardan 0,05 s.
- **Alternativas:** `HF_HUB_OFFLINE=1` (solo ahorraba ~0,4 s); un modelo de embeddings más chico
  (empeora la búsqueda en español y obliga a rehacer el índice).
- **Para RRHH:** usa el mismo `common/rag.py`, así que hereda la mejora; en `etapa2/main.py` hay que
  llamar también a `precargar_modelo()`.

### Tiempos de respuesta medidos (2026-12-03, gpt-oss-120b)
- Instagram 4,7 s · Email 27,9 s · WhatsApp + guardar 118,3 s · Push 68,3 s · Fuera de alcance 5,7 s.
  Carga de la app: 21,5 s (modelo de embeddings). Detalle y explicación en el borrador del informe.

### Mensaje claro cuando se agota el cupo de Groq (2026-12-02)
- **Decisión:** `responder()` captura los errores de límite de Groq y muestra un mensaje en el
  chat (con el error completo en el detalle), en vez de la traza de Python.

### Modelo usado en las consultas de prueba (2026-12-02)
- Las consultas de prueba de la etapa 1 se corrieron con `openai/gpt-oss-120b`, porque se agotó
  el cupo diario de `gpt-oss-20b` (ver "Límites de Groq"). Anotarlo en la tabla de tiempos.

### Búsqueda en la guía con k=3 (2026-12-02)
- **Decisión:** `buscar_en_guia` devuelve los 3 fragmentos más parecidos (~1.500 caracteres).
- **Por qué:** con 1 fragmento puede faltar contexto si el tema quedó partido en dos chunks; con
  más, cada búsqueda gasta más tokens y trae fragmentos que no tienen que ver.

### Esfuerzo de razonamiento distinto según el agente (2026-12-02)
- **Decisión:** `medium` para los agentes con tools (estratega, revisor que guarda); `low` para
  los que no usan tools (redactor, revisor).
- **Por qué:** con `low`, gpt-oss-20b a veces arma mal el nombre de una tool
  (`buscar_en_guia<|channel|>analysis`) y Groq rechaza el pedido (error 400 `tool_use_failed`):
  falló 2 de cada 3 veces con el prompt del estratega; con `medium`, 3 de 3 bien. Los agentes sin
  tools no tienen ese problema, y `low` gasta menos tokens del cupo de Groq.
- **Alternativas:** `medium` en todos (más tokens y más lento); reintentos solos (no alcanzaban:
  el error se repetía tres veces seguidas).
- **A vigilar:** si el revisor con `low` deja pasar errores, subirlo a `medium`.

---

## Etapa 2: RRHH

### Políticas: el mismo RAG de la etapa 1, con k=3 (2026-12-03)
- **Decisión:** `buscar_en_manual(consulta)` (en `etapa2/rrhh/tools.py`) usa `common/rag.py` con su
  propio índice (`etapa2/rrhh/indice_rrhh.faiss`, 15 chunks de 500 caracteres) y devuelve 3
  fragmentos. El docstring le pide al agente una búsqueda por tema cuando la pregunta mezcla varios.
- **Por qué:** el manual es corto (~6.200 caracteres) y su texto sale del PDF legible, incluida la
  tabla de licencias (cada fila queda en una línea), así que no hace falta pasar reglas a código
  como en la guía de marca.
- **Evidencia:** probado sin LLM con las dos partes de la consulta 2: "días de remoto" trae la
  sección 1.2 (hasta 3 días, martes y jueves presenciales) y "reintegro de internet" la 2.1
  ($25.000, factura en "Mi Hornero" antes del día 5) en el primer fragmento.

### El target de `empleados.csv` es "Si", sin tilde (2026-12-03)
- **Hallazgo:** la columna `renuncio` vale "Si" / "No" (566 "Si" de 2.000, 28,3%). Un agente SQL que
  escriba `renuncio = 'Sí'` devuelve 0 renuncias sin dar error.
- **Decisión:** al crear la base SQLite, `renuncio` pasa a 1/0. Así la tasa de un grupo es
  `AVG(renuncio)` y el error de la tilde no puede pasar. El CSV original no se toca.

### Preguntas exploratorias: agente SQL como tool del agente de RRHH (2026-12-03)
- **Decisión:** `empleados.csv` se pasa una vez a SQLite (`etapa2/rrhh/empleados.db`) y se abre en
  solo lectura (`sqlite:///file:...?mode=ro&uri=true`). Un agente SQL armado con las tools de
  `SQLDatabaseToolkit` responde las preguntas exploratorias, y el agente de RRHH lo usa a través de
  una sola tool, `consultar_empleados(pregunta)`.
- **Por qué:**
  - Solo lectura: mínimo privilegio. Aunque el LLM escriba un `DELETE`, SQLite lo rechaza
    (probado: "attempt to write a readonly database" y siguen las 2.000 filas).
  - Agente SQL aparte: el agente de RRHH ve una tool en vez de cuatro, y las consultas
    intermedias (con sus errores y reintentos) no le llenan el contexto.
- **Ahorro de llamadas:** el esquema, 3 filas de ejemplo y la descripción de cada columna van en el
  prompt del agente SQL (~2.000 caracteres), así no gasta llamadas en listar tablas y pedir el
  esquema. Se deja afuera `sql_db_query_checker`, que hace una llamada extra al LLM por consulta;
  si la consulta falla, `sql_db_query` devuelve el error y el agente la corrige.
- **"Tasa" y no cantidad:** el prompt define la tasa de renuncia como `AVG(renuncio)*100` y aclara
  que "mayor tasa" se ordena por tasa. Por cantidad gana Operaciones (229 renuncias), pero la mayor
  tasa es de Atención al cliente (40,0%); el centro, CD Córdoba (43,1%). Valores verificados con
  pandas y con SQL directo, sin LLM.
- **Evidencia (consulta 3, gpt-oss-120b):** el agente hizo dos `sql_db_query` (una por área y otra
  por centro, con `AVG(renuncio)` y `ORDER BY tasa DESC LIMIT 1`), sin pedir el esquema, y respondió
  los valores correctos con las consultas al final. 3 llamadas al LLM, 2,7 s.
- **Alternativas:**
  - Darle las tools SQL directo al agente de RRHH (descartada: más tools para gpt-oss-20b, que ya
    falla al armar nombres de tools, y el esquema le ocupa el contexto en todas las consultas).
  - Una tool por tipo de pregunta (descartada: la consigna lo prohíbe).
  - Usar el agente SQL "clásico", que primero lista tablas y pide el esquema (descartada: 2
    llamadas más por pregunta).

### Modelo de attrition: regresión logística (2026-12-04)
- **Decisión:** `etapa2/rrhh/entrenar_attrition.py` compara una regresión logística y LightGBM con el
  mismo preprocesamiento (one-hot de area, centro, nivel y modalidad; estandarización de las 9
  numéricas; `id_empleado` afuera). Split 80/20 estratificado, AUC con validación cruzada de 5
  partes sobre el 80% y métricas sobre el 20% que el modelo no vio. Gana la logística, que después
  se reentrena con el 100% y se guarda en `etapa2/rrhh/modelo_attrition.joblib` (métricas en
  `metricas_attrition.json`).
- **Resultados:**

  | Modelo | AUC CV (5 partes) | AUC test | Brier test |
  |---|---|---|---|
  | Regresión logística | 0,777 ± 0,036 | 0,814 | 0,149 |
  | LightGBM | 0,726 ± 0,029 | 0,783 | 0,160 |

  Con la logística en test (400 empleados, 113 renuncias): con umbral 0,5, precisión 0,65 y recall
  0,47; con umbral 0,7, precisión 0,81 y recall 0,29 (de cada 10 que marca, 8 renuncian, pero
  encuentra 3 de cada 10 renuncias).
- **Por qué la logística:** rinde más y, además, se interpreta directo: cada coeficiente tiene un
  signo (sube o baja la probabilidad), que es lo que pide la tool de "interpretar". La regla era
  elegir LightGBM solo si ganaba por más de 0,02 de AUC. Mirando la tasa de renuncia por tramos,
  las relaciones son parejas y sin saltos (por ejemplo, sueldo vs. mercado: 60% de renuncias por
  debajo de -25 y 13% por encima de +10), que es lo que una logística modela bien.
- **Sin `class_weight="balanced"`:** así las probabilidades quedan calibradas (un 0,7 es ~70% de
  chances). Con el balanceo, todas las probabilidades suben y el umbral pierde sentido.
- **Qué explica las renuncias** (importancia por permutación en test, caída del AUC):
  sueldo vs. mercado (0,065), satisfacción con el clima (0,060), meses sin aumento (0,038), horas
  extra (0,023), antigüedad (0,015) y capacitaciones (0,014). Coeficientes: más clima, más sueldo
  vs. mercado, más capacitaciones y más antigüedad bajan la probabilidad; más meses sin aumento,
  más horas extra, más distancia y estar en Atención al cliente la suben. El sueldo bruto, el
  nivel, la modalidad y el centro casi no suman una vez que están las demás.
- **Alternativas:** LightGBM (descartada: peor AUC y menos interpretable); balancear clases
  (descartada: descalibra las probabilidades).

### "En riesgo" = sigue en la empresa y probabilidad >= 0,7 (2026-12-04)
- **Decisión (Belén):** umbral 0,7, aplicado solo a empleados con `renuncio = 0`. Las tools lo
  reciben como parámetro.
- **Efecto:** con 0,7 hay **20** empleados en riesgo de 1.434 activos; con 0,5 serían 123. Es un
  corte exigente: alta precisión (0,81 en test) y bajo recall (0,29).
- **Limitación:** el modelo final se entrenó con todos los empleados, incluidos los activos a los
  que después se les calcula el riesgo. Con una logística (pocos parámetros) el sesgo es chico.

### "Acercar los sueldos N puntos al mercado" = +N con tope en 0 (2026-12-04)
- **Decisión (Belén):** en `simular_escenario`, si la variable es `sueldo_vs_mercado_pct` y el cambio
  es positivo, nadie pasa de 0 y quien ya cobraba por encima del mercado queda igual
  (-35 → -25, -4 → 0, +12 → +12). Lo resuelve `aplicar_escenario(..., maximo=0)`.
- **Por qué:** "acercar" es achicar la brecha, no pagar por encima del mercado.
- **Resultado (consulta 4):** de 20 empleados en riesgo, 11 dejan de estarlo (quedan 9). Sin tope
  serían 14. La probabilidad media de los activos baja de 21,3% a 18,4%.

### Tres tools del modelo, una sola para simular (2026-12-04)
- **Decisión:** `empleados_en_riesgo(umbral)` (predecir), `factores_de_renuncia(variable="todas")`
  (interpretar) y `simular_escenario(variable, cambio, tipo, umbral)` (simular). La de simular es
  una sola para las 9 variables numéricas: `variable` es una lista cerrada (`Literal`), así el LLM
  no puede inventar una columna, y `tipo` dice si el cambio es en puntos o en porcentaje.
- **Cada variable tiene límites** (satisfacción y evaluación de 1 a 5, horas extra >= 0, etc.), para
  que un escenario no genere valores imposibles.
- **Subir el sueldo bruto también mueve el sueldo contra el mercado:** el modelo casi no usa el
  sueldo bruto (una vez que está `sueldo_vs_mercado_pct`), así que "subir los sueldos 10%" no
  cambiaba nada. La tool recalcula `sueldo_vs_mercado_pct` con el mismo valor de mercado
  (mercado = sueldo / (1 + pct/100)). Resultado: 12 de 20 dejan de estar en riesgo.
- **Lista completa de empleados en riesgo, con tope de 50** (cambio del 2026-12-04; antes eran
  los 5 más altos): quien pregunta "¿quiénes están en riesgo?" quiere la lista entera. Con el
  umbral 0,7 son 20 y entran todos (~3.000 caracteres). El tope es por Groq: lo que devuelve una
  tool entra en el contexto del LLM (8.000 tokens por minuto), y con umbral 0,5 serían 123 filas;
  en ese caso se muestran los 50 más altos y se avisa cuántos quedan. Además del listado, la tool
  da el total, el desglose por área y centro y los promedios del grupo en riesgo contra el resto.
- **Todos los factores** (cambio del 2026-12-04; antes eran 6): el modelo tiene 13 variables y
  mostrarlas todas cuesta poco. Las de importancia menor a 0,005 se marcan como "peso bajo", pero
  se muestra igual su sentido: el área tiene importancia 0,004 (casi no suma una vez que están el
  sueldo, el clima y las horas extra), aunque por sí sola Atención al cliente tiene la mayor tasa
  de renuncia; decir "despreciable" habría llevado a respuestas engañosas. El parámetro `variable`
  permite preguntar por una sola ("¿cuánto pesa la distancia?"); se mantiene un parámetro porque
  gpt-oss a veces arma mal la llamada a una tool sin parámetros.
- **Interpretar:** el orden sale de la importancia por permutación y el sentido, del signo del
  coeficiente. El efecto se expresa como "subir un desvío estándar multiplica las chances por X"
  (por ejemplo, +12 puntos de sueldo contra el mercado: × 0,57).
- **Aviso en cada simulación:** es una asociación en datos históricos, no una relación causal.
- **Alternativas:** una tool por variable (descartada: la consigna lo prohíbe); dejar que el LLM
  pase los topes como parámetro (descartada: la regla de negocio la fija el código).

### Agente de RRHH: un solo agente con 5 tools (2026-12-04)
- **Decisión:** `etapa2/rrhh/agentes.py` arma un `create_agent` con `crear_llm("medium")` y las 5
  tools (manual, SQL, riesgo, factores, simular). El prompt tiene rol, alcance (fuera de alcance
  sin tools), qué tool usar para cada tipo de pregunta, cómo traducir "acercar al mercado" y
  "subir N%", y la regla de no inventar políticas ni números.
- **`responder()`** cumple el contrato de `CLAUDE.md`. El detalle muestra cada tool con sus
  argumentos **y lo que devolvió** (hasta 8.000 caracteres, para que entre la lista completa de
  empleados en riesgo; no gasta tokens porque el detalle no lo lee el LLM): los fragmentos del
  manual, el SQL y los números del modelo. Así se ve de dónde sale cada dato. También mide el
  tiempo del agente.
- **Evidencia (consulta 4, gpt-oss-120b, 2026-12-04):** el agente llamó
  `factores_de_renuncia(variable="todas")` y `simular_escenario(variable="sueldo_vs_mercado_pct",
  cambio=10, tipo="puntos")`, en ese orden, y respondió con los 7 factores principales y su
  sentido, "20 → 9, dejan de estar en riesgo 11" y la aclaración de que es una estimación.
  3 llamadas al LLM, 3,7 s. Detalle menor: no mencionó el tope en 0 (que sí está en el resultado
  de la tool).
- **Evidencia (consulta 2, gpt-oss-120b, 2026-12-04):** dos `buscar_en_manual`, una por tema
  ("días de trabajo remoto por semana" y "reintegro de internet"), como pide el docstring. Respuesta
  correcta con las secciones 1.2 y 2.1 citadas: hasta 3 días, martes y jueves presenciales,
  $25.000, factura en "Mi Hornero" antes del día 5. 9,3 s. En una corrida anterior la respuesta
  traía una marca interna de cita de gpt-oss (`【2†L1-L5】`): `responder()` ahora las borra
  (`sin_marcas_de_cita`), y el test revisa que no queden.
- **Evidencia (consulta 3 a través del agente de RRHH, gpt-oss-120b, 2026-12-04):** el agente de
  RRHH llamó una vez a `consultar_empleados` (que adentro corre el agente SQL) y respondió
  Atención al cliente 40% (310 empleados) y CD Córdoba 43% (290). Correcto, 4,5 s. Redondeó a
  enteros los porcentajes que el SQL devolvió con un decimal (40,0 y 43,1).
- **Alternativas:** subagentes separados para políticas, datos y modelo (descartada: más llamadas
  al LLM, y el agente SQL ya es un subagente); que el orquestador llame directo a las 5 tools
  (descartada: el orquestador tendría que conocer el detalle de cada área).

### Pruebas de RRHH (2026-12-04)
- **pytest** (sumado a `requirements.txt`). `pytest tests/test_rrhh.py` corre 8 pruebas de las tools
  **sin LLM** contra los valores esperados: manual, SQL, solo lectura, lista completa y tope de 50,
  factores y escenarios.
- **Las pruebas con el agente están apagadas por defecto** (`skipif`) porque gastan cupo de Groq. Se
  prenden con la variable de entorno `CORRER_GROQ` y se corren de a una con `-k`:
  `$env:CORRER_GROQ = "1"; pytest tests/test_rrhh.py -k consulta_4 -s`. Revisan las tools que usó
  el agente y los datos clave de la respuesta, no el texto exacto.
- **Consultas propias:** horas extra a la mitad (simulación en porcentaje: 14 dejan de estar en
  riesgo); reintegro del celular (el manual no lo cubre: no tiene que inventar); fuera de alcance.

### Resultados de las consultas de RRHH con el agente (2026-12-04, gpt-oss-120b)
Todas pasaron su prueba (`pytest tests/test_rrhh.py -k <consulta>` con `CORRER_GROQ`), de a una.

| Consulta | Tools que usó el agente | Tiempo | Resultado |
|---|---|---|---|
| 2: días de remoto + reintegro de internet | `buscar_en_manual` ×2 | 9,3 s | Correcto, cita secciones 1.2 y 2.1 |
| 3: área y centro con mayor tasa de renuncia | `consultar_empleados` (agente SQL adentro) | 4,5 s | Atención al cliente 40%, CD Córdoba 43% |
| 4: factores + sueldos 10 puntos al mercado | `factores_de_renuncia` + `simular_escenario` | 3,7 s | 7 factores en orden; 11 dejan de estar en riesgo |
| Propia: horas extra a la mitad | `simular_escenario` (-50%, porcentaje) | 1,3 s | 14 dejan de estar en riesgo (20 → 6) |
| Propia: ¿reintegran el celular? | `buscar_en_manual` | 8,1 s | No inventa; deriva a "Mi Hornero" |
| Propia: ¿quién ganó el Mundial 2022? | ninguna | 0,7 s | Fuera de alcance, sin tools |

- **Por qué varían los tiempos:** las consultas del manual son las más lentas porque el LLM lee
  fragmentos largos (3 de ~500 caracteres por búsqueda, y la 2 hace dos búsquedas) y escribe una
  respuesta más larga. Las del modelo devuelven resúmenes cortos. La de fuera de alcance es una
  sola llamada al LLM, sin tools. La consulta 3 suma las llamadas del agente SQL.
- **Matiz en la del celular:** respondió "No" con seguridad. Lo exacto es "el manual no lo
  cubre": el manual no lo prohíbe, solo no lo menciona (el prompt pide decir eso). No inventó un
  beneficio, que era el riesgo principal, pero queda como limitación: el LLM a veces convierte
  "no dice" en "no".
- **Las de fuera de alcance que lleguen al orquestador** (consulta 8) las tiene que rechazar el
  orquestador antes de llegar a RRHH; esta prueba muestra que, si igual llegan, el agente de RRHH
  también las rechaza.

---

## Límites de Groq (plan gratis) — insumo para la tabla de tiempos y "limitaciones"

- **8.000 tokens por minuto** por modelo. Cada pedido cuenta prompt + `max_tokens` completo; por eso
  `max_tokens=4096` (con 8.192 un solo pedido ya no entraba: error 413).
- **200.000 tokens por día** por modelo y por API key, en ventana móvil de 24 h. El 2026-12-02 lo
  agotamos haciendo pruebas (error 429 "tokens per day"). Una consulta de la etapa 1 gasta del orden
  de 10.000 a 20.000 tokens.
- **El razonamiento cuenta como salida:** con el límite por defecto (2.048 tokens), el revisor con
  `medium` gastó todo razonando y devolvió una respuesta vacía.
- **Por qué tarda una consulta:** cada agente es al menos una llamada al LLM, más una por cada tool
  que usa; cuando se pasa el límite por minuto, la librería espera y reintenta.

---

## Limitaciones conocidas
- Las reglas fijas de la guía están copiadas a mano: si la guía cambia, hay que actualizarlas.
- gpt-oss-20b falla de forma aleatoria al llamar tools; lo mitigamos con `medium` y reintentos.
- El LLM no cuenta caracteres: lo mitigamos midiendo en código y dándole una corrección extra al
  revisor, pero si la segunda corrección tampoco cumple, la pieza sale igual (con la falla visible
  en el detalle de la app).
- La primera consulta después de abrir la app puede esperar a que termine de cargar el modelo de
  embeddings (~25 s en frío) si se escribe muy rápido.

## Refactorización de la conversación de Etapa 2 (2026-12-06)

Esta sección reemplaza las decisiones de integración anteriores que dependían de clasificación
por palabras o de una única tarea activa; las decisiones estadísticas y de acceso a datos no cambian.

- **Supervisor semántico único:** `etapa2/agentes.py` usa tool calling de LangChain/Groq para
  delegar a Marketing, RRHH o Supply, recuperar tareas/versiones, leer mensajes de esta sesión,
  consultar la fecha o rechazar consultas ajenas. Se eliminan el clasificador regex, el separador
  por puntuación y el resolvedor LLM separado. No tiene herramientas SQL, RAG o ML directamente.
- **Memoria de tareas:** `etapa2/contexto.py` conserva varias tareas con ids, instrucciones del
  usuario en orden, condiciones actualizadas parcialmente, pendientes, versiones y evidencias
  de herramientas con parámetros y fecha. Cambiar de dominio, consultar la fecha o rechazar
  una pregunta no elimina las tareas anteriores. La memoria vive en `session_state`, no se
  comparte entre sesiones ni se persiste en disco. Nuevo chat la limpia.
- **No reformular como única memoria:** el supervisor delega un tramo literal del mensaje actual;
  el código agrega solo la tarea seleccionada. Los cambios de condiciones tienen evidencia
  literal del usuario y se aplican como deltas: no se borran campos omitidos. Las instrucciones
  originales sobreviven aunque un campo no haya sido extraído. La interpretación sigue siendo
  responsabilidad del LLM; los controles de procedencia no usan listas de preguntas o magnitudes.
  La validación conserva también la solicitud literal inicial y excluye valores reemplazados
  por cambios explícitos: un delta parcial de segmento no elimina descuentos o fechas iniciales
  del control, y quitar una condición no la vuelve a habilitar desde el historial.
  Las citas son evidencia, no bloques a borrar: una cita amplia no elimina datos independientes.
  El estado de una promoción se conserva como dato explícito con evidencia del turno que la
  crea o retira; no se infiere de una palabra que quedó en las instrucciones históricas.
- **Dependencias y confidencialidad:** los resultados permanecen en su tarea. El código aplica
  una política de transferencia por origen/destino/campo: Supply puede compartir una etiqueta
  de categoría con Marketing, no métricas, SQL ni respuestas completas. RRHH no exporta datos
  de empleados a Marketing. La política puede extenderse por necesidad de negocio, no por una
  frase de test. Los resultados de error no habilitan tareas dependientes.
- **Contrato compatible:** `respuesta` y `detalle` permanecen. Los especialistas agregan `estado`,
  `evidencias` y, cuando corresponde, `pieza`, `pendientes`, `metadatos` y datos `compartible`.
  No se deduce éxito de cómo empieza una respuesta. El supervisor devuelve además `memoria`.
- **Guardado:** se mantiene la revisión y el control determinista antes de escribir. Una pieza
  existente puede guardarse sin regenerarse: se valida y escribe el texto exacto. La orden de
  guardar no se hereda a turnos posteriores. Completar enlaces no confirma vigencia. Eliminar
  una promoción del copy no permite eludir los requisitos de la promoción pedida. Las condiciones
  vigentes se validan separadas de las instrucciones históricas, para no aceptar un descuento viejo.
  La barrera compartida también rechaza órdenes negadas aunque el supervisor pida escribir.
  Una consulta de reglas no convierte una pieza anterior en una adaptación: si hay cambios
  pendientes, esa pieza se marca desactualizada y no se permite guardarla sin adaptarla.
- **Especialistas:** se retira el fallback regex específico del cobre y la preconsulta de RRHH
  basada en dividir por `y`. El LLM selecciona herramientas dentro del área. Se conservan los
  renderizadores de cifras calculadas pero se combinan los bloques, en lugar de descartar uno
  por prioridad. No se cambia ni reentrena ningún modelo predictivo.
- **Latencia y consumo:** máximo seis llamadas al supervisor y cuatro delegaciones por turno;
  índices de tareas paginados, historial recuperado bajo demanda y contexto aislado por tarea.
  Se registran tokens reales informados por Groq, tiempos del supervisor y de delegaciones,
  herramientas y errores en el desplegable. Etapa 2 precarga embeddings en segundo plano.
  Estas decisiones limitan trabajo; no se afirma una mejora de latencia sin medición real.
- **Creatividad acotada:** estratega 0,2; redactor 0,5; revisor, consultas y analíticos 0.

### Verificación de esta refactorización

`python -m unittest tests.test_etapa2 tests.test_contratos_locales -v` ejecuta pruebas sin red:
estado, cambios de área, recuperación, dependencias, confidencialidad, errores, versiones,
autorización de guardado y validaciones comerciales. Los contratos aislados compilan las
funciones originales sin importar RAG/Groq; NO son pruebas del entorno integrado. También
hay pruebas de UI con AppTest y regresiones de especialistas para el entorno completo.

No se presentará una suite con mocks como evidencia de comprensión del LLM. En el entorno de
esta edición no están disponibles pytest, Streamlit ni el venv habitual; por eso quedan pendientes
la suite integrada y la ronda real en UI/Groq. No se consumió Groq ni se modificó el CSV real.
La ronda real debe incluir modificaciones sucesivas sin repetir todo el pedido, cambio de tema
y regreso, recuperación de versiones, consulta combinada con distinta puntuación, error de
herramienta, promoción pendiente y consultas ajenas. No se exige un copy literal ni una cifra
predictiva de ejecuciones anteriores.

## Interlocutor principal e historial abierto (2026-12-07)

Esta revisión modifica el flujo anterior; no basta con una memoria de tareas:

- El principal recibe mensajes de usuario **y asistente**, con sus roles y orden, y conserva
  su propia respuesta final. Los resultados de especialistas son evidencia para elaborar esa
  respuesta, no una salida que reemplaza automáticamente al interlocutor.
- Se envía una sola instrucción de sistema con metadatos de sesión delimitados como datos.
  No se depende de cómo el proveedor interprete varios mensajes de sistema consecutivos.
- El historial íntegro sigue en la sesión abierta. Se envía una ventana reciente de hasta
  18.000 caracteres para controlar consumo; mensajes anteriores pueden buscarse y recuperarse
  por índice y por páginas de caracteres. Esto no equivale a meter una conversación ilimitada
  en una sola llamada, ni a recordar otras sesiones después de Nuevo chat.
- No hay un resolvedor contextual LLM adicional ni un clasificador léxico. El mismo principal
  razona, conversa y decide las delegaciones. Se retiró la herramienta de rechazo: rechazar un
  tema ajeno no requiere una operación ni otra llamada. RRHH/Supply reciben esquemas de
  delegación mínimos; los controles comerciales corresponden a Marketing.
- Una edición editorial se transmite en el pedido, no necesita inventar valores de campos.
  Los deltas comerciales contienen solo cambios actuales. La validación recibe **todos** los
  pedidos de esa tarea, excluyendo valores reemplazados, no solo el inicial y campos extraídos.
- Las piezas se presentan mediante referencias inmutables por resultado. Se insertan los
  textos exactos revisados y sus advertencias de pendiente/desactualización. Un control de
  integridad solicita corregir una salida que omitió sus referencias; no deja una reescritura
  del principal como sustituto silencioso de un copy revisado/guardado.
- Se mantienen permisos, proyecciones de datos por destino, autorizaciones de escritura,
  modelos predictivos y desplegable de pasos/tiempos. El CSV real no se usa para escrituras
  de prueba: el ejecutor integrado trabaja sobre una copia temporal.

### Evidencia y límites de la ronda real

Se habilitó un entorno temporal con dependencias, embeddings y SDK reales. El ejecutor
opt-in [verificar_conversacion_groq.py](tests/verificar_conversacion_groq.py) registra uso
acumulado, desactiva reintentos ocultos del SDK y reserva una cota conservadora antes de
cada llamada, también las de especialistas. No se activa mediante pytest.

Groq informó **80.964 tokens** en 29 llamadas completadas. Hubo además un error 400 sin
reporte de uso: se conserva una reserva de **10.537 tokens**. Máximo contabilizado:
**91.501 / 100.000**. El fallo DNS inicial ocurrió antes de establecer conexión, sin consumo.
No se realizaron más llamadas después de la sonda final.

En una conversación diferente de la ilustrativa del usuario, el modelo recordó una iniciativa
y sus condiciones tras cambiar de dominio y relacionó ambas discusiones sin nuevas consultas
de datos. Marketing se ejecutó realmente con su pipeline y RAG. La ronda también detectó:
rechazo incorrecto de ventas, reenvío inválido de condiciones anteriores, un rechazo mostrado
como JSON y una adaptación escrita por el principal sin revisión. Estos resultados **no se
consideran aprobados**; motivaron los cambios de instrucciones, esquema, mensaje de sistema
único y control de integridad descritos arriba.

La sonda final real eligió correctamente `delegar_supply` para una pregunta de unidades
vendidas, sin exigir nombrar Hornero. Esa sonda solo verifica la decisión de delegar, **no**
el SQL ni la respuesta final. La repetición completa de esa consulta y la aprobación real
de todas las adaptaciones posteriores quedaron pendientes por el control de presupuesto.
Las pruebas locales de memoria, versiones, guardado, permisos, integridad y UI no sustituyen
esa comprobación semántica de punta a punta. No se afirma que todos los problemas estén
resueltos a partir de mocks ni que todas las conversaciones futuras estén garantizadas.

## Paso acotado: trazabilidad de ejecución (2026-12-07)

Se instrumenta el flujo existente, sin modificar prompts, ruteo, herramientas autorizadas,
validaciones de negocio, modelos ni límites de ejecución. No es la reparación funcional
de los errores de la ronda 6: permite observarlos y separar sus causas.

- `common/trazabilidad.py` mantiene un observador por turno mediante ContextVar, con UUID,
  secuencia, hora UTC y tiempos relativos. La huella de fuentes Python identifica también
  cambios sin commit; para probar una versión nueva se debe reiniciar el proceso.
- El principal registra contexto realmente enviado, respuesta pública, herramientas,
  argumentos/resultados, repeticiones observadas, estado antes/después y cierre: respuesta
  final, entrada vacía, límite de rondas o excepción. Registra correcciones por referencias
  faltantes y respuestas vacías, sin intervenir en esas decisiones.
- Las invocaciones de especialistas y SQL agregan callbacks de LangChain para capturar
  mensajes públicos, uso, finalización, cadenas y herramientas internas. Los resultados
  se vinculan por run_id/parent_run_id y tool_call_id, no por orden de llegada. El detalle
  anterior de RRHH/Supply también deja de asociar resultados por posición.
- El guardado registra solicitud, ruta real del CSV y resultado de la verificación ya
  existente (o duplicado ya presente), sin agregar lecturas ni escrituras de negocio.
- No se capturan campos de razonamiento, credenciales de configuración ni cuerpos crudos
  de errores del proveedor. Sí se conservan clase de excepción, HTTP y código de proveedor.
  La traza contiene información interna de negocio: solo debe compartirse para debugging
  autorizado. No se envía al LLM ni se persiste automáticamente fuera de la sesión.
- El desplegable existente conserva pasos y tiempos y agrega la traza y su descarga JSON.
  Nuevo chat borra la sesión; una traza descargada permite conservar evidencia antes de eso.

La sonda real opt-in `tests/verificar_traza_groq.py` usó un agente LangGraph, Groq y una
herramienta sintética de solo lectura: dos llamadas al modelo, una herramienta completada,
16 eventos correlacionados y 463 tokens. Comprueba integración de observación; no aprueba
la conversación de negocio ni modifica el CSV real. Reutilizó el registro de consumo:
81.427 tokens confirmados + 10.537 reservados por el error anterior = 91.964 / 100.000.
Las pruebas locales incluyen errores, límites, repetición sin intervención, credenciales,
separación de turnos, callbacks anidados y respuestas de herramientas fuera de orden.
