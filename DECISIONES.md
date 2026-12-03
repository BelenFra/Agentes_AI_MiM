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
