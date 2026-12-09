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

### App de la etapa 1: historial guardado y memoria de seguimiento (2026-12-06)
- **Decisión:** la app usa el diseño de la etapa 2, guarda las conversaciones en
  `etapa1/conversaciones.json` (fuera de git) y entiende pedidos de seguimiento ("hacela más
  corta", "ahora guardala") con `etapa1/memoria.py`, que reusa `resolver_turno` de
  `etapa2/contexto.py`.
- **Cómo funciona la memoria:** cada conversación guarda su pedido activo (solo texto del usuario,
  nunca del asistente). Desde el segundo mensaje, una llamada corta al LLM (esfuerzo low, hasta 700
  tokens) decide si es continuación, pedido nuevo o ambiguo. En una continuación, el pipeline recibe
  el pedido reescrito completo, y los datos confirmados salen de todos los mensajes del usuario. Si
  el resolvedor agrega cifras o links que el usuario no dio, o un guardado que no pidió, el código lo
  rechaza y no se llama al pipeline.
- **Por qué:** sin memoria, cada mensaje se procesaba como el primero y "hacela más corta" generaba
  una pieza nueva desde cero.
- **Actualización (2026-12-08): se sacó el historial guardado.** La barra lateral con conversaciones
  anteriores y `etapa1/conversaciones.json` no funcionaban bien, así que se quitaron: la conversación
  vive en la sesión y "Nuevo chat" (en el encabezado, como en la etapa 2) o recargar la página la
  borran. Se conserva la memoria de seguimiento dentro de la conversación abierta. Las piezas
  guardadas siguen en `datos/etapa1/contenidos_aprobados.csv`, que es otra cosa.
- **Alternativas:** pasarle al estratega toda la conversación (descartada: más tokens en cada
  llamada y se mezclaría texto del asistente con datos confirmados); checkpointer de LangGraph
  (descartada: guarda el estado del grafo, pero igual hace falta decidir si el mensaje continúa el
  pedido anterior); escribir un resolvedor propio (descartada: duplicaría el de la etapa 2).
- **Costo:** una llamada extra al LLM por cada mensaje que no sea el primero de la conversación.
- **Limitaciones:** el historial es local y compartido (no hay usuarios), y si dos personas
  escriben a la vez una puede pisar lo de la otra. La etapa 1 importa de `etapa2/`.

### Controles nuevos tras correr las consultas finales (2026-12-07) — PARA EL INFORME
Al correr las 4 consultas para el informe (6/12) aparecieron tres problemas:
- **Consulta 2 (email):** un WhatsApp inventado (+54 9 11 1234 5678), "tu próxima compra, sin
  cargo" en el asunto y "mejoramos la coordinación con el transportista". El código no detectaba
  teléfonos ni "sin cargo" suelto, y el patrón de medidas operativas exigía "ya". Peor: "Escribí un
  **email**" en el pedido cumplía una parte del patrón y daba por confirmada toda la categoría.
- **Consulta 3 (WhatsApp):** el revisor agregó los legales completos y la pieza quedó en 302
  caracteres (máximo 300); la segunda corrección no la acortó. Aunque entrara, no se habría
  guardado: el pedido no trae vigencia ni link de bases y condiciones.
- **Consulta 4 (push):** el estratega inventó "una nueva línea de aires inteligentes con
  eficiencia energética". El control la marcó en la pieza, pero el revisor no la sacó: toma el
  brief como cierto.

**Decisiones:**
- **Teléfonos** (`TELEFONO` y `telefonos_no_confirmados` en `reglas_marca.py`): 8 o más dígitos;
  si no vinieron en el pedido, el revisor los cambia por `[teléfono]` y la pieza no se guarda.
- **Sinónimos de promociones** ("sin cargo", "sin costo", "gratis", "de regalo") y medidas
  operativas sin "ya". La comparación con el pedido es **frase por frase**, no por categoría.
- **Control del brief** (`control_del_brief`): las mismas reglas, sin LLM, sobre el brief. Lo que
  encuentra se agrega al brief como "no lo uses". En la consulta 4 sacó "inteligente".
- **Legales de WhatsApp armados por código** (`con_legales_whatsapp`): el LLM escribe el texto y
  el código reemplaza los legales por una línea fija con los datos confirmados ("Válido hasta
  31/12. No acumulable. Bases y condiciones: hornero.com.ar/bases"); si falta un dato, queda el
  marcador. Así el control le dice al revisor cuántos caracteres le quedan.
- **Consulta 3 en dos mensajes:** la consigna no da vigencia ni link, así que la pieza sale con
  marcadores y no se guarda; un seguimiento ("vale hasta el 31/12, el link es…, guardala") la
  completa y se guarda, usando la memoria de la app.
- **Verificador con LLM** (`verificar_afirmaciones`, propuesta de Belén): una llamada corta, sin
  tools, que lista las afirmaciones de la pieza que el usuario no confirmó, incluidos sinónimos que
  el código no ve. Lo que marca va al revisor en la segunda corrección. **No bloquea el guardado:**
  probado como bloqueo, marcó cosas confirmadas (el 15% del pedido, "No acumulable", "comprá
  fácil") y ninguna pieza se guardaba. Guardar sigue dependiendo solo de controles por código,
  que son comprobables.
- **Alternativas descartadas:** verificador que bloquea (falsos positivos); verificador con más
  razonamiento (más tokens con el cupo casi agotado); que el estratega vuelva a escribir el brief
  si inventa (una llamada más por consulta).

**Resultados (gpt-oss-120b, 7/12):**

| Consulta | Resultado | Tiempo |
|---|---|---|
| 2 | Sin teléfono ni "sin cargo"; beneficio y contacto como marcadores. Marcó "estamos revisando nuestros procesos" | 23,8 s |
| 3, primer mensaje | Con `[DD/MM]` y `[link]`; no se guarda | 19,2 s |
| 3, seguimiento | Completa y guardada en `contenidos_aprobados.csv` | 73,6 s |
| 4 | Sin "inteligente" ni "bajan el consumo"; quedó "los nuevos aires" | 85,2 s |

**Limitaciones:** "los nuevos aires acondicionados" no lo marca ningún control (el patrón pide
"nueva línea/colección/modelos"); el verificador suma una llamada por pieza (~2.000 tokens).

### Consultas de la etapa 1, segunda ronda (2026-12-08) — PARA LA TABLA DEL INFORME

Se volvieron a correr las 4 consultas de la consigna con gpt-oss-120b, como las corre la app
(`responder_con_memoria`), sobre una copia del CSV. La consulta 3 se probó con un seguimiento:
"La vigencia es del 1 al 31 de diciembre de 2026 y las bases están en hornero.com.ar/bases. Guardalo."

**Qué falló antes de los arreglos:**
- **Imagen sugerida:** no aparecía en el chat en ninguna consulta (solo en "Ver pasos"). La consigna
  pide que el sistema la sugiera en una línea.
- **Consulta 1:** el verificador marcó "Link en la bio" como dato no confirmado, el revisor lo
  cambió por `[link a la bio]` y el post quedó como borrador pendiente, aunque es el llamado que
  pide la guía para Instagram.
- **Consulta 3:** el redactor escribió "15 % de descuento **en tu primera compra**" (condición
  inventada que ningún control veía). En el seguimiento la pieza **no se guardó**: el redactor
  agregó `👉 [link corto]` además del link de las bases. Al arreglarlo aparecieron tres cosas más:
  el resolvedor de contexto rechazaba el seguimiento porque comparaba `hornero.com.ar/bases.` (con
  el punto de la oración) con `hornero.com.ar/bases`; el link de las bases quedaba repetido en el
  cuerpo ("Bases: hornero.com.ar/bases"); y "15 % de ahorro" no se reconocía como promoción.

**Decisiones:**
- **La imagen se muestra en el chat, debajo de la pieza** (`linea_de_imagen` en
  `reglas_marca.py`). No entra en `pieza` (el texto publicable), no se mide y no se guarda en el CSV.
  Descartado: dejarla solo en el detalle (la consigna la pide en la respuesta).
- **Llamados de la guía fuera del verificador** (`es_llamado_de_la_guia`): si el verificador marca
  solo el llamado del canal ("Link en la bio", "Encontralo en la app"), el código descarta la duda.
  También se le aclara en el prompt, y que no marque lo que un producto hace por definición.
- **Condiciones de la promoción** (nueva categoría en `AFIRMACIONES`): "en tu primera compra",
  "compra mínima", "solo por hoy". No incluye "compras superiores a" ni "con tarjetas de": son parte
  de los legales de la guía.
- **Exclusividad:** se suman "primicia", "acceso anticipado", "antes que nadie" y "preventa"
  (en la consulta 1 salió "Como cliente Premium, tenés la primicia").
- **WhatsApp con promoción, un solo link:** la guía permite un link corto, y con promoción es el
  de las bases. Si el usuario no dio otro link (contando links distintos), el código saca los
  marcadores de link del cuerpo y lo que los presentaba ("Más info:"), y borra del cuerpo el link de
  las bases si ya está en los legales. Si el usuario dio un link para el llamado, se conserva.
- **Resolvedor:** los links se comparan sin la puntuación final, y el error dice qué cifra o link
  rechazó (antes no se sabía).

**Resultados después de los arreglos (gpt-oss-120b):**

| Consulta | Resultado | Tiempo |
|---|---|---|
| 1 | Lista para publicar, con "Link en la bio" e imagen sugerida | 24,6 s |
| 3, primer mensaje | Con marcadores de vigencia y bases; no se guarda | 24,1 s |
| 3, seguimiento | **Guardada** en el CSV con vigencia y bases | 12,2 s |

La consulta 2 (20 s) y la 4 (16 s) no se repitieron: sus arreglos son los mismos de imagen y verificador.
El link repetido y "% de ahorro" se arreglaron después de la última corrida y se probaron solo con
tests locales.

**Limitaciones que quedan:** en el seguimiento de la 3, el texto se parece a un WhatsApp del
historial que el brief pedía no repetir ("15 % de descuento… comprá fácil"); ningún control compara
la pieza con el historial. En la 2, el redactor supuso que el problema fue un "retraso". El
verificador sigue marcando frases obvias en algunas corridas (en la 4 sacó "refrescan cada ambiente").
(Las dos primeras se arreglaron en la tercera ronda, abajo.)

### Consultas de la etapa 1, tercera ronda (2026-12-08) — PARA LA TABLA DEL INFORME

Con el cupo pago de Groq (5 M tokens por día) se corrió cada consulta varias veces, en paralelo,
igual que la ronda anterior (`responder_con_memoria`, copia del CSV, gpt-oss-120b). La consulta
débil era la 4 (push para Recurrentes sobre aires): en 5 corridas, solo 2 salían bien.

**Qué falló y qué se decidió:**
- **Afirmaciones de producto que el pedido no trae (consulta 4).** El estratega ponía en el brief
  "MENSAJE CLAVE: aires de alta eficiencia energética" o "SITUACIÓN: Lanzamiento"; aunque el código
  avisaba "no lo uses", el redactor y el revisor lo volvían a escribir. **Decisión:** el código
  **tacha** esas frases del brief (`TACHADO = "[dato no confirmado]"`) antes de pasárselo al
  redactor, y si marca un lanzamiento reescribe la línea SITUACIÓN. Se tacha antes de reescribir,
  para no tachar la aclaración del código. Si el redactor copia el marcador en la pieza, es una
  alerta corregible ("sacá esa idea y el marcador"). Se sumaron a `AFIRMACIONES` las frases que
  aparecieron en las corridas: "gestionalo desde la app", "última generación", "silencioso",
  "confort y ahorro", "cuida tu bolsillo", "menor consumo"/"consumo bajo", "control total",
  "controlá tu clima", "con un toque", "cuidan el planeta".
  Descartado: solo avisar (no alcanzaba) y frenar la pieza sin corregirla (quedaba pendiente siempre).
- **El revisor corrige con la frase exacta.** Con la alerta "atribuye características no confirmadas"
  a secas, dejó "cuida tu bolsillo" en tres vueltas. Ahora la alerta cita las frases y, si la
  corrección agrega un problema nuevo, hay otra vuelta (`MAX_CORRECCIONES = 2`, o sea hasta tres
  versiones). Lo que el usuario tiene que completar (vigencia, bases) no dispara otra vuelta
  (`NO_CORREGIBLES`): el revisor no puede inventarlo.
- **Repetición con el historial** (`frases_del_historial`): compara la pieza con las del mismo
  segmento (todas si el segmento es "Todos") por secuencias de 6 palabras. No cuentan las frases de
  la guía (la de recuperación "Sabemos que tu experiencia no fue la que esperabas" la recomienda la
  guía), las del usuario ni las oraciones de la oferta. La alerta cita la pieza y la frase del
  historial. En la consulta 2 detectó un asunto copiado de un email del 2026-10-23.
- **Problema supuesto en la consulta 2:** "retraso", "demora", "llegó dañado" pasan a ser una
  afirmación no confirmada (el pedido dice "problemas con una entrega", no cuál).
- **Push sin botón ni links:** la guía dice que el push abre la app. El código saca las líneas
  "Botón:", cambia "Entrá [link]" por "Entrá a la app", saca marcadores al final de una línea, las
  líneas que solo tienen marcadores y signos ("[texto del botón CTA] –") y las viñetas sueltas.
- **Marca mal escrita:** "Hornro", "Honero" o "Orner" son un problema (los links y hashtags no cuentan).
- **El aviso de no guardado dice el motivo** (`motivos`), no solo "no la guardé".

**Resultados (gpt-oss-120b), corridas de la tercera ronda:**

| Consulta | Corridas | Resultado |
|---|---|---|
| 1 | 4 | 2 listas para publicar; 2 pendientes con motivo correcto ("acceso anticipado" inventado, un `[hashtag oficial]`) |
| 2 | 3 | 3 pendientes, todas por motivos correctos: faltan el beneficio y el contacto (marcadores), y en dos casos el código detectó "estamos trabajando para…" (medida no confirmada) o un asunto repetido del historial |
| 3 + seguimiento | 4 | 3 guardadas en el CSV; 1 no se guardó porque superaba 300 caracteres con el nombre (el control lo vio) |
| 4, antes de tachar el brief | 5 | 2 bien |
| 4, con el brief tachado | 21 | 14 bien (contando las pendientes por un motivo correcto); 7 con defectos que llevaron a los últimos arreglos (marcador copiado del brief, "control total", "controlá tu clima", "consumo bajo", líneas sueltas `[texto del botón CTA] –` y `•`) |
| 4, después de esos arreglos | 4 | 4 bien |

**"Guardala" guarda la pieza que se mostró (2026-12-08).** Al cargar el CSV de la entrega apareció
que, en la app de la etapa 1, "Guardala." fallaba ("No pude interpretar..."): el resolvedor devolvía
el pedido vacío (se le pide omitir la orden de guardar) y además lo marcaba como "consulta". Y cuando
funcionaba, el pipeline corría de nuevo y se guardaba **otra versión**, no la que la persona aprobó.
**Decisión:** si el mensaje solo pide guardar (`solo_pide_guardar` en `etapa1/memoria.py`: "guardala",
"sí, guardala tal cual"; nada de cambios ni datos nuevos), se guarda la última pieza tal cual con
`pieza_existente`, como ya hacía la etapa 2: sin LLM (1,5 s) y con los controles de nuevo antes de
escribir. Con datos nuevos ("la vigencia es… Guardalo") se vuelve a redactar. El resolvedor completa
el pedido vacío con el anterior solo si hay orden de guardar, y fija el modo "pieza".
También se sacan las negritas de markdown de la pieza ("**Link en la bio**" se guardaba con asteriscos).

**CSV de la entrega.** `datos/etapa1/contenidos_aprobados.csv` se volvió a las 8 filas originales
(la fila del 7/12 era de una prueba) y se cargó corriendo las consultas de la consigna como la app,
sobre el CSV real, con "Guardala" cuando la pieza salió aprobada: etapa 1, consultas 1, 3 (con el
seguimiento de vigencia y bases) y 4; etapa 2, consulta 1 ("Guardá exactamente ese post"). La
consulta 2 no se guarda: queda pendiente por el beneficio y el contacto, que el sistema no inventa.
Total: 12 filas.

**Limitaciones que quedan:** son de redacción, no de datos: CTAs flojos ("Explorá la selección"),
alguna frase rara ("aires que cuidan el clima") y la descripción de la imagen puede mencionar cosas
que el texto no afirma (un celular con la app). La lista de `AFIRMACIONES` es por palabras: una
afirmación dicha con otras palabras solo la ve el verificador LLM, que es consejero y no bloquea.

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
  **Medido el 2026-12-06:** 20 en riesgo con el modelo final vs. 25 con predicciones fuera de
  muestra (ver "Validación extra del modelo").
- **Cambio (2026-12-06): el umbral pasa a 0,6 (decisión de Belén).** La validación extra mostró que
  con 0,7 el modelo detectaba solo el 18% de las renuncias (recall fuera de muestra). 0,6 es un
  punto intermedio: sigue priorizando acertar (precisión 0,73: de cada 4 marcados, 3 renuncian) pero
  encuentra 3 de cada 10 renuncias (recall 0,30), contra menos de 2 con 0,7. Marca **57** empleados
  activos en riesgo (4%). Se descartó 0,35 (F1 máximo, 292 marcados): para una lista que RRHH tiene
  que revisar caso por caso, la mitad serían falsas alarmas.
- **Efecto en las tools:**
  - acercar sueldos 10 puntos al mercado: 57 → 29, **28 dejan de estar en riesgo** (con 0,7
    eran 20 → 9, 11);
  - horas extra a la mitad: 57 → 16, 41 dejan de estar en riesgo.

  El umbral está en `tools.py` y en `entrenar_attrition.py` (para las métricas): hay que cambiarlo
  en los dos.
- **La lista de empleados en riesgo se achicó:** con 0,6 son 57 y el tope era 50. Además, la lista
  de 50 ocupaba ~7.000 caracteres (~2.000 tokens), y prompt + tools + resultados + `max_tokens`
  (4.096) quedaban al borde de los 8.000 tokens que acepta Groq por pedido. Ahora cada fila tiene
  solo id, área, centro, nivel y probabilidad (los factores van como promedios del grupo), y el
  tope es 60: los 57 ocupan ~3.600 caracteres. Hay un test que controla el largo.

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
**Ojo:** se corrieron con el umbral 0,7. Con 0,6 cambian los números de la consulta 4 (28 dejan de
estar en riesgo) y de horas extra (41): hay que volver a correrlas para la tabla final.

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

### Validación extra del modelo (2026-12-06) — PARA EL INFORME
Script: `etapa2/rrhh/validar_attrition.py`. Tablas completas en `etapa2/rrhh/validacion_attrition.md`
(y `.json`). Las métricas salen de **predicciones fuera de muestra**: validación cruzada de 5 partes
sobre los 2.000 empleados, así cada empleado recibe la probabilidad de un modelo que no lo vio.

1. **El AUC real es ~0,79-0,80, no 0,81.** Fuera de muestra da 0,787; repitiendo el split train/test
   con 20 semillas, 0,796 ± 0,020 (de 0,754 a 0,844). El 0,814 de la primera partición estaba en la
   parte alta: **una sola partición no alcanza para reportar el rendimiento**. Es el número que
   conviene poner en el informe.
2. **La elección de la logística es robusta:** gana a LightGBM en **20 de 20** particiones
   (0,796 vs. 0,761 de AUC medio).
3. **Las probabilidades están bien calibradas:** en cada tramo, la tasa real de renuncia está a
   menos de 5 puntos de la probabilidad media que da el modelo (ej.: tramo 0,6-0,7 → modelo 0,65,
   real 0,64; tramo 0,8-1 → 0,86 vs. 0,92). Por eso tiene sentido definir el riesgo con un umbral de
   probabilidad. Lo explica no haber balanceado las clases.
4. **El umbral 0,7 es muy exigente** (fuera de muestra):

   | Umbral | Precisión | Recall | F1 | Activos en riesgo |
   |---|---|---|---|---|
   | 0,35 (F1 máximo) | 0,55 | 0,62 | 0,58 | 292 |
   | 0,5 | 0,66 | 0,42 | 0,51 | 122 |
   | **0,7 (elegido)** | **0,80** | **0,18** | **0,29** | **25** |

   Con 0,7, de cada 10 empleados marcados renuncian 8, pero el modelo encuentra menos de 2 de cada
   10 renuncias. Con 0,35 encuentra 6 de cada 10, con 1 de cada 2 marcados acertado. Cuál conviene
   depende de qué haga RRHH con la lista: para una acción cara (aumento, contraoferta) sirve un umbral
   alto; para una barata (charla con el líder, encuesta) conviene uno bajo. **Es la principal
   decisión de negocio del modelo y hay que explicitarla en el informe.**
5. **Los factores principales son estables:** sueldo vs. mercado, clima, meses sin aumento y horas
   extra son los 4 primeros en 19 de 20 particiones. **Clima y sueldo están prácticamente empatados**
   (puesto medio 1,4 y 2,0): en la partición que usa la tool sale primero el sueldo, en el promedio
   el clima. En el informe conviene decir "sueldo y clima, casi empatados", no "el sueldo primero".
6. **Las renuncias son multicausales:** ninguna variable sola predice bien (AUC con una sola
   variable: clima 0,70, sueldo 0,66, horas extra 0,65, área 0,61, meses sin aumento 0,61); todas
   juntas, 0,79.
7. **Sesgo de evaluar con datos vistos, medido:** el modelo final (que vio a todos los empleados)
   marca 20 activos en riesgo; con predicciones fuera de muestra son 25. La probabilidad media casi
   no cambia (0,213 vs. 0,216). Es chico, como se esperaba de una logística.

### Casos borde de las tools (2026-12-06) — PARA EL INFORME
Probados sin LLM; quedaron como tests en `tests/test_rrhh.py` (21 pruebas sin LLM, todas pasan).
- **Un error de argumentos no rompe al agente:** probado con un modelo simulado que pide simular la
  variable "edad" (no existe). Como `variable` es un `Literal`, LangChain rechaza la llamada y le
  devuelve el error al LLM como mensaje, para que corrija. Pero un error que la tool lanza **desde
  adentro** sí corta al agente: por eso las validaciones nuevas **devuelven** un mensaje en vez de
  lanzar una excepción.
- **Umbral fuera de rango** (antes no se validaba): con 0 o -0,2 marcaba a los 1.434 activos; con
  1,5 o 70 no marcaba a nadie. El LLM puede pasar "70" queriendo decir 70%, y la respuesta habría
  sido "nadie está en riesgo", que es falsa. Ahora: entre 1 y 100 se interpreta como porcentaje y se
  avisa; 0, negativos o más de 100 devuelven un mensaje de error. Si nadie supera el umbral, se
  informa la probabilidad más alta.
- **Extrapolación:** un escenario como "+20 años de antigüedad" saca al 67% de los activos del rango
  con que se entrenó el modelo (0,1 a 22,7 años), y la logística extrapola la tendencia sin límite.
  Ahora la simulación avisa cuántos empleados quedan fuera del rango y que para ellos el resultado
  es poco confiable. "Acercar sueldos 10 puntos" no saca a nadie del rango.
- **Límites de escala:** "+3 puntos de clima" deja a 1.381 empleados en 5 (el máximo). Ahora se avisa.
- **Escenarios imposibles:** cambio 0 y bajas de 100% o más (sueldo en 0) devuelven un mensaje.
- **Texto corregido:** bajar el sueldo bruto decía "subir el sueldo bruto también mejora...".
- **Bajar el sueldo contra el mercado** no aplica el tope en 0 (es solo para acercar) y sube el
  riesgo: 20 → 62 con -10 puntos (con el umbral 0,6: 57 → 135).
- **Cómo llegan los avisos a la persona:** las validaciones y los avisos están en el código de las
  tools, no en el prompt: la tool los escribe en el texto que devuelve, y el LLM lo lee. Pero en la
  consulta 4 el agente omitió el tope en 0, aunque la tool lo informaba. Por eso el prompt suma
  tres reglas: incluir en la respuesta las aclaraciones y avisos de las tools (tope en 0, umbral
  reinterpretado, límites de escala, "ATENCIÓN" por extrapolación); ante un mensaje de error,
  explicarlo o corregir la llamada sin inventar un resultado; y mostrar la lista de empleados en
  riesgo completa.
- **Evidencia (consulta 4 con umbral 0,6, gpt-oss-120b, 2026-12-06):** números correctos (57 → 29,
  28 dejan de estar en riesgo, 2,5 s), pero **otra vez omitió el tope en 0**, pese a la regla nueva
  del prompt. Igual que con los largos en la etapa 1: una instrucción en el prompt no garantiza que
  el LLM la cumpla.
- **`ml_utils` y `sql_utils`** probados con datos chiquitos: topes de `aplicar_escenario` (sin
  empeorar a quien ya estaba fuera del tope), que no modifica los datos originales, guardar y cargar
  el modelo, y que la base en solo lectura rechaza DELETE, DROP, INSERT y UPDATE.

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
- gpt-oss (20b y también 120b) falla de forma aleatoria al llamar tools (400 `tool_use_failed`); lo mitigamos con `medium` y reintentos en cada agente, incluido el supervisor de la etapa 2.
- El LLM no cuenta caracteres: lo mitigamos midiendo en código y dándole una corrección extra al
  revisor, pero si la segunda corrección tampoco cumple, la pieza sale igual (con la falla visible
  en el detalle de la app).
- La primera consulta después de abrir la app puede esperar a que termine de cargar el modelo de
  embeddings (~25 s en frío) si se escribe muy rápido.
- **RRHH, modelo de attrition:** AUC ~0,80 (fuera de muestra); con el umbral 0,6 detecta ~30%
  de las renuncias. Las simulaciones muestran asociación, no causalidad, y fuera del rango de los
  datos de entrenamiento el modelo extrapola (la tool lo avisa).
- **RRHH, agente:** a veces convierte "el manual no lo dice" en "no" (consulta del celular), y
  redondea porcentajes del SQL (43,1% → 43%).
- **Etapa 2, supervisor:** un mensaje que mezcla algo de Hornero con algo fuera de alcance no se
  rechaza en parte, y una pieza que necesita un dato de RRHH queda con un marcador. Ver "Supervisor
  de flujo fijo en lugar del supervisor libre".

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

## Unificación y prueba del orquestador nuevo con Groq (2026-12-07, Belén)

Al unir la rama `sofi` con `main` se resolvieron 4 conflictos (`common/config.py`,
`etapa1/agentes.py`, `etapa2/contexto.py`, `DECISIONES.md`) conservando lo de las dos.
`resolver_turno` pasó a `etapa1/resolvedor.py`: el supervisor nuevo no lo usa y la memoria de la
app de la etapa 1 sí. Después se probaron 5 conversaciones con Groq (gpt-oss-120b), con el
historial de Marketing en una copia temporal del CSV.

Problemas encontrados y arreglos:
- **Marketing no corría desde la etapa 2.** El modelo manda `null` en `evidencia_guardado` y
  `promocion` cuando no aplican, y el esquema no lo aceptaba: Groq devolvía 400. Ahora el
  esquema acepta `null`; el código ya lo trataba como "no hay" (sin evidencia no se guarda).
- **El supervisor agotaba sus 6 rondas.** Reescribía el pedido con datos de otra tarea ("Electro,
  que vendió 179 728 unidades") o ponía la pieza inventada en `cambios`. Los controles lo
  rechazaban bien, pero el modelo repetía la misma llamada. Ahora el rechazo trae una pista
  (`como_corregir`) con los fragmentos literales del mensaje que puede copiar, y el prompt dice que
  la pieza nunca va en `cambios`. Con la pista corrigió al primer reintento. El control no se
  relajó: el pedido sigue teniendo que ser literal.
- **Decía "guardada" sin haber guardado** y copiaba el post además de insertar la referencia.
  Se aclaró en el prompt (después del cambio no se volvió a probar ese caso).

| # | Conversación | Resultado | Tiempo | Tokens |
|---|---|---|---|---|
| 1 | Post Premium de aires, sin ofertas, no guardar; luego "guardá exactamente ese post" | Pieza revisada; guardada tal cual en el 2.º turno. Antes de la pista: 5 rechazos y aviso de límite | 168,3 s y 28,5 s | 31.260 y 4.906 |
| 2 | Categoría más vendida en 2025 + post sobre ella | Electro; a Marketing solo llega la categoría, no la cifra | 133,0 s | 25.730 |
| 3 | Empleado de mayor antigüedad; "¿y el de menor?" | ID 2871 (22,7 años); ID 1592 (0,1). Hay empate con 2642 y no lo menciona | 55,1 s y 96,2 s | 11.333 y 14.501 |
| 4 | Días de remoto + reintegro de internet | 3 días, días de equipo y regla de los primeros 3 meses; pasos del reintegro. Un "Ten" (tuteo) | 87,7 s | 12.341 |
| 5 | Capital de Japón | Rechazada | 12,2 s | 1.965 |

Limitaciones: la prueba 1 se corrió antes de la pista y del cambio en el prompt; no se repitió
para cuidar el cupo. Una pieza desde la etapa 2 tarda ~2 minutos (supervisor + 5 a 7 llamadas
de Marketing). Las pruebas locales (152) no reemplazan estas conversaciones reales.
Script: `tests/probar_orquestador_groq.py N`; respuestas, pasos, tiempos y tokens de cada
conversación en `tests/resultados_groq/prueba_N.json`.

### Consultas de prueba de la consigna, etapa 2 (2026-12-07) — PARA LA TABLA DEL INFORME

Corridas por el orquestador (`responder()` de `etapa2/agentes.py`, como la app), con
gpt-oss-120b, de a una pero seguidas: `python -m tests.probar_orquestador_groq 11` a `18`.
Las respuestas se contrastaron con cálculos directos sobre los CSV y con las tools de los
modelos llamadas sin LLM.

| # | Consulta | Resultado | Correcto | Tiempo | Supervisor / especialista | Tokens |
|---|---|---|---|---|---|---|
| 1 | Post Instagram Premium, aires | Pieza revisada (sin ofertas ni datos inventados) | Sí | 75,7 s | 17,4 s / 57,7 s | 17.900 |
| 2 | Remoto + reintegro de internet | 3 días, días de equipo, regla de los 3 primeros meses; $25.000, Mi Hornero → Gastos → Conectividad, antes del día 5 | Sí (manual 2.1) | 89,4 s | 31,6 s / 57,4 s | 12.581 |
| 3 | Área y centro con más renuncias | Atención al cliente 40 %; CD Córdoba 43,1 % | Sí | 99,1 s | 26,2 s / 72,5 s | 16.671 |
| 4 | Factores + sueldos 10 puntos | Sueldo vs. mercado, clima, meses sin aumento...; en riesgo 57 → 29 (28 dejan de estarlo) | Sí | 78,4 s | 32,4 s / 45,2 s | 13.593 |
| 5 | Categoría 2025 y región | Electro 179.728; AMBA 74.894 | Sí | 67,4 s | 17,1 s / 49,7 s | 11.360 |
| 6 | Cobre +20 % | Electro −17,5 %; Aires −1,4 %; avisa que 72 % queda fuera de rango | Sí | 68,7 s | 28,8 s / 39,3 s | 10.117 |
| 7 | Aires en Cuyo, semana que viene (MCP) | ~130 unidades, semana 14–20/12, clima de Mendoza por MCP | Sí (tras arreglo) | 14,2 s | 2,6 s / 11,3 s | 7.699 |
| 8 | Mundial 2022 | Rechazada: fuera de alcance, ofrece las 3 áreas | Sí (tras arreglo) | 1,4 s | 1,0 s / — | 2.054 |

Consultas propias (de la tabla anterior): **Supply → Marketing** ("¿qué categoría vendió más en
2025? Prepará un post sobre esa categoría": a Marketing solo le llega "Electro", nunca la cifra;
133 s) y **seguimiento en RRHH** ("¿y el de menor antigüedad?" usa la tarea anterior; 55 s y 96 s).

**De dónde sale la diferencia de tiempos:**
- Rechazo (1,4 s): una sola llamada al supervisor, ningún especialista.
- Pronóstico (14 s): 2 llamadas al supervisor + agente de Supply con una tool (MCP ~8 s).
- Consultas de datos y RRHH (67–99 s): agente del área con 1 o 2 tools, y el agente SQL adentro
  hace varias llamadas (esquema, consulta, respuesta).
- Pieza de Marketing (76 s; 133 s si antes pasa por Supply): estratega, redactor, revisor,
  verificador y a veces una segunda corrección: 5 a 7 llamadas al LLM.
- **Esperas por el límite de Groq:** al correrlas seguidas, las 2 llamadas del supervisor
  tardaron 17–32 s; en la consulta 7, corrida sola, 2,6 s. El plan gratis permite 8.000 tokens
  por minuto y la librería espera y reintenta (`max_retries=5`). Parte de cada tiempo es esa
  espera, no procesamiento.

**Arreglos hechos por esta prueba:**
- Consulta 7: el LLM escribió la categoría distinto que en `ventas.csv`, la tool lanzó
  `ValueError` y el ToolNode cortó al agente de Supply entero ("No pude completar la consulta").
  `normalizar()` en `etapa2/supply_chain/escenarios.py` acepta mayúsculas, tildes y singular;
  las tools `pronosticar_ventas_con_clima` y `simular_escenario_ventas` devuelven el error al LLM
  (con las opciones válidas) en vez de cortar.
- Consulta 8: respondía "no dispongo de información", que no es un rechazo. El prompt del
  supervisor ahora pide decir que está fuera de alcance y ofrecer las tres áreas.

Detalles menores no corregidos: en la 1 el supervisor antepone "Aquí tienes" (tuteo); en la 2
omite que el reintegro es para quienes tienen esquema híbrido.

### Interpretación del modelo de ventas con sentido por categoría (2026-12-07)

**Problema:** la consigna pide que las tools permitan interpretar "qué variables pesan y en qué
sentido", y Supply quiere "entender cuánto pesa cada factor". `interpretar_modelo_ventas` solo
devolvía la importancia de permutación global, que no da dirección y suma todas las categorías:
el cobre quedaba último (0,79) aunque +20 % de cobre baja Electro 17,5 %.

**Decisión:** la tool suma `sensibilidad_por_categoria`: el cambio % de las unidades predichas de
2026 si cada variable sube un desvío estándar histórico, con lo demás igual. Se calcula con la
misma simulación de `simular_escenario_ventas` (por código, no lo estima el LLM) y se guarda en
caché. El renderizador de Supply lo muestra por categoría con unidades.
**Alternativas descartadas:** coeficientes de una regresión lineal (el modelo elegido es
LightGBM, no tiene coeficientes); SHAP (otra dependencia y más tiempo, para el mismo dato de
sentido); dejar solo la importancia global (engaña sobre el cobre).

| Categoría | Temperatura +6,4 °C | Lluvia +17,9 mm | Cobre +653 USD/t |
|---|---|---|---|
| Aires acondicionados | +111,2 % | −0,1 % | −0,4 % |
| Calefacción | −46,6 % | +2,3 % | −0,3 % |
| Jardín | +23,2 % | −15,8 % | 0,0 % |
| Electro | +0,5 % | −0,5 % | −9,5 % |
| Cocina / Muebles | +1,4 % | ±0,9 % | 0,1 % |

### Pedidos de las áreas fuera de las 8 consultas (2026-12-07, por el orquestador)

| # | Consulta | Resultado | Tiempo | Tokens |
|---|---|---|---|---|
| 21 | ¿Qué factores explican las ventas y en qué sentido? | "Depende de la categoría" y el sentido de cada una, igual a la tabla de arriba; aclara que no es causalidad | 28,1 s | 9.127 |
| 22 | ¿Qué empleados están en riesgo de renunciar? | 57 (4 %), por área y centro, promedios en riesgo vs. resto y los de mayor probabilidad (1330, 87 %...): todo igual a la tool | 76,8 s | 11.099 |
| 23 | ¿Qué probabilidad de renunciar tiene el empleado 2871? | 9,5 % (umbral 60 %), con sus datos observados; aclara que no hay aporte individual por factor | 50,0 s | 9.139 |

En la 21, las dos primeras corridas cerraban con un "en resumen" del supervisor que mezclaba
efectos ("el calor frena calefacción y electrodomésticos", cuando a Electro lo mueve el cobre).
Se cambió: el renderizador de Supply empieza por "el sentido depende de la categoría" y lo
explica en palabras por categoría, y el prompt del supervisor le pide no agregar resúmenes que
generalicen. La tercera corrida salió correcta.
Respuestas en `tests/resultados_groq/prueba_21` a `23`.

### El supervisor reintenta ante `tool_use_failed` (2026-12-08) — PARA EL INFORME

**Problema:** en una prueba a mano con gpt-oss-120b (traza `88d65f62`), el primer pedido de un post
de Instagram para Premium no se armó. El supervisor intentó llamar a una herramienta, armó mal la
llamada y Groq la rechazó con un 400 `tool_use_failed` antes de delegar. El error llegó al `except`
general y el usuario recibió "No pude consultar al supervisor en este momento", a los 2,1 s.
Al repetir el mismo pedido, funcionó: el error es intermitente. Antes lo habíamos visto con el 20b.
Este caso muestra que el 120b también lo tiene.

**Causa:** los tres especialistas ya reintentaban ante este error: Marketing (`invocar` en
`etapa1/agentes.py`), RRHH (`etapa2/rrhh/tools.py`) y Supply (`_invocar`). El supervisor, que es el
que llama primero en cada turno, no reintentaba.

**Decisión:** `_invocar_supervisor` en `etapa2/agentes.py` repite la llamada hasta 3 veces en total
(`INTENTOS_SUPERVISOR`), solo si el error es `tool_use_failed`. Cada reintento queda en la traza como
evento `reintento` (agente `supervisor`, ronda, intento y error). Si falla las 3 veces, o si el error
es otro (por ejemplo un 429 de cupo), se corta como antes y la memoria de tareas se conserva.
El reintento no consume rondas de `MAX_RONDAS`. Tests: `tests/test_etapa2.py`
(`test_tool_use_failed_del_supervisor_se_reintenta` y `..._no_se_reintentan_de_mas`).

**Alternativas descartadas:** mostrarle el error al usuario para que repita la consulta (es lo que
pasaba, y obliga a reescribir el pedido por una falla del proveedor); aflojar el esquema de las
herramientas (el rechazo es la validación de Groq y el esquema ya acepta `null` donde hacía falta);
reintentar cualquier error (un 429 o un timeout reintentados solo gastan cupo, y la librería ya
espera ante el 429 con `max_retries=5`).

### La sección "SQL:" la arma el código, no el modelo (2026-12-08) — PARA EL INFORME

**Problema:** en la corrida de la auditoría (`tests/resultados_auditoria/base-supervisor-libre`,
casos E2.5 y P2.b), Supply resolvió bien con SQL ("Electro, 179.728 unidades") pero devolvió "No pude
verificar la consulta histórica con SQL". El prompt del agente SQL le pedía al modelo copiar sus
consultas después de una línea `SQL:`, y Supply y RRHH daban la respuesta por verificada solo si
encontraban ese texto exacto. El modelo escribió `**SQL**`, sin los dos puntos.

**Decisión:** `respuesta_con_sql(resultado)` en `etapa2/rrhh/sql_utils.py` (la usan
`consultar_empleados` y `consultar_ventas`). Saca la sección de SQL que haya escrito el modelo, en
cualquier formato, y agrega `SQL:` con las consultas que **se ejecutaron sin error** (las llamadas a
`sql_db_query`). Si no se ejecutó ninguna, no agrega nada y la respuesta sigue contando como no
verificada. Se sacó del prompt la instrucción de copiar el SQL.

**Por qué es mejor que aflojar el control:** la evidencia ahora es la consulta ejecutada y no la que
el modelo dice que usó, y el control sigue sin dar por buena una cifra sin consulta. Es el mismo
principio que los largos de las piezas: lo que se puede medir en código no se le pide al LLM.
**Alternativas descartadas:** aceptar más formatos en el control (`**SQL**`, `SQL usado`…): el modelo
puede inventar otro; reintentar el agente SQL: gasta cupo por un problema de formato.
Tests: `tests/test_supply_respuesta_local.py` (con la salida real que falló).
### Los legales de WhatsApp: el LLM lee la vigencia y el link, el código los verifica (2026-12-08) — PARA EL INFORME

**Problema:** en la auditoría (`base-supervisor-libre`, casos M3, M3.a, M3.b y M3c) las piezas de
WhatsApp salieron con `Válido hasta [DD/MM]` y `Bases y condiciones: [link]` aunque el usuario había
escrito "del 1 al 31 de diciembre de 2026" y "bases.com". La línea de legales la arma el código, pero
los dos huecos se llenaban con patrones: solo reconocían fechas `31/12` y links con ruta
(`hornero.com.ar/bases`). En M3c además quedó un "Válido ." suelto: el LLM escribió
"Válido [hasta DD/MM]." y, al borrar el marcador, la palabra quedaba sola.

**Decisión:** separar encontrar el dato de verificarlo.
- `extraer_datos_legales` (en `etapa1/agentes.py`): una llamada chica a `llm_sin_tools`, solo en
  WhatsApp con promoción, devuelve `{"vigencia", "link_bases"}` copiados letra por letra de los
  mensajes del usuario.
- El código (`dato_literal`) acepta cada valor solo si aparece tal cual en esos mensajes (sin
  distinguir mayúsculas, comillas ni espacios); el link además no puede ser un correo. Lo que no
  pasa se descarta y queda anotado en el paso "Legales" del detalle.
- La línea usa la vigencia como la escribió el usuario ("Válido del 1 al 31 de diciembre de 2026").
  Si el LLM no encontró nada o falló, se usan los patrones de antes.
- `pendientes_publicacion` acepta esa vigencia verificada (`vigencia_confirmada`): antes, aun con la
  línea bien armada, el guardado se negaba por "falta confirmar la vigencia".
- `_ORACION_LEGAL` también borra un "Válido" suelto al final de una oración.

**Por qué no más patrones:** cada patrón nuevo deja afuera otra forma de escribirlo ("todo
diciembre", "hasta fin de mes", "31-12"). Entender qué parte del mensaje es la vigencia es trabajo de
lenguaje; comprobar que el dato existe es trabajo de código. El LLM puede no encontrar un dato (queda
el marcador, como antes) pero no puede inventar uno.
**Alternativas descartadas:** agregar patrones de fechas en castellano y dominios sin ruta (siempre
incompleto); dejar que el LLM escriba los legales (puede inventar una fecha o un link, que es lo que la
línea fija evita); aceptar valores reformateados por el LLM ("1/12 al 31/12"): para saber que son
equivalentes el código tendría que entender fechas otra vez.
**Costo:** una llamada de ~400 tokens por pieza de WhatsApp con promoción.
**Límite conocido:** Email, Instagram y LinkedIn siguen exigiendo "Válido del DD/MM al DD/MM".
Tests: `tests/test_controles_etapa1.py` (con los mensajes reales de M3).

### Supply: la pregunta del usuario llega al agente SQL junto con la consulta reescrita (2026-12-08) — PARA EL INFORME

**Problema:** en la auditoría (`libre-v2-sin-defectos`, E2.5, "¿Qué categoría vendió más unidades en
2025 y en qué región?") el agente de Supply le pidió al agente SQL "unidades por categoría y por
región". El agente SQL respondió bien esa pregunta: una tabla de 36 filas. Pero la tabla no responde
la del usuario (hay que sumar por categoría), y como Supply muestra solo la salida de SQL (para no
inventar cifras), nadie la respondió: el supervisor tomó la celda más alta (AMBA-Electro, 74.894)
como total de Electro (179.728). La descripción de la tabla ya explicaba cómo resolver esta pregunta,
pero el agente SQL nunca la vio: la reescritura la reemplazó.

**Decisión:** `consultar_ventas` le manda al agente SQL la pregunta del usuario (los mensajes de la
tarea, tomados del contexto del supervisor con `pregunta_del_usuario`) además de la consulta que armó
el agente de Supply, con la instrucción de resolver la consulta y, si no alcanza, también la
pregunta del usuario. Viaja en un `ContextVar` (`PREGUNTA_ORIGINAL`), así la firma de la tool no
cambia y el modelo no puede omitirla. Las cifras siguen saliendo solo de consultas ejecutadas.

**Alternativas descartadas:** forzar que Supply pase siempre la pregunta textual (no podría dividir
una pregunta compuesta: ventas + clima o modelo); dejar que el agente de Supply escriba la
conclusión y verificar sus números contra la tabla (un total es una suma y no aparece en la tabla).
Es el mismo problema que el del supervisor: un modelo que reescribe un pedido puede cambiarle el
sentido; la pregunta original tiene que viajar junto a la reescritura, no ser reemplazada por ella.
Tests: `tests/test_supply_respuesta_local.py` (incluye que el contexto llega aunque la tool corra
dentro de un grafo de LangGraph).

### Pistas de corrección del supervisor y orden de guardar (2026-12-08) — PARA EL INFORME

Defectos encontrados al medir el supervisor libre (`especialistas-v1` → `libre-v4-pista`):
- La orden de guardar se exigía **dentro del pedido**: con "La vigencia es … 2026. Guardalo." el
  supervisor mandó la primera oración como pedido y no se guardó. Ahora la orden tiene que estar en el
  mensaje y pegada al pedido (dentro de él o conteniéndolo), así "guardá el mail" no autoriza el post.
- Tres rechazos no decían cómo corregir (traspaso de datos, guardado) y el modelo repetía la misma
  llamada; y la pista del rechazo de cita literal decía "para eso está depende_de", que lleva a usar
  `depende_de` para seguir una consulta de la misma área, algo que el control rechaza. Ahora la pista
  dice que para seguir una tarea se pasa su `tarea_id`.
Se corrigieron antes de comparar con el diseño nuevo, para que la comparación no castigue al diseño
actual por defectos que no son de su arquitectura. Tests: `tests/test_etapa2.py`.

## Supervisor de flujo fijo en lugar del supervisor libre (2026-12-08) — PARA EL INFORME

**Problema.** El supervisor libre (`etapa2/agentes.py`, `_responder`) es un LLM con 8 herramientas
en loop: hasta 6 rondas, con memoria de tareas, citas literales, `cambios`, `tarea_id` y
`depende_de`. Para que no inventara hicieron falta muchos controles por código, y aun con todos los
defectos corregidos (`libre-corregido`) las fallas que quedaban nacían en el supervisor, no en los
especialistas:
- Resumía la salida de Supply y borraba la ciudad, el clima y el supuesto del cobre (E2.7).
- Inventaba un formulario y un correo de contacto (M2.a).
- Agregaba frases a las piezas de Marketing (E2.1).
- Agotaba las rondas intentando corregir una pieza él mismo (M4).
- Tuteaba y filtraba jerga interna ("la referencia literal que pediste").

**Decisión.** El supervisor pasa a ser un flujo fijo (`etapa2/flujo.py`), donde el LLM interviene
en dos puntos acotados y el código hace el resto:

1. **Planificar (LLM, sin herramientas).** Una sola llamada devuelve un JSON con el tipo de mensaje
   (tareas, conversación, fecha, fuera de alcance o aclaración) y, por cada área, una pregunta
   completa para el especialista. Reemplaza las citas literales y los ids de tarea del diseño libre.
2. **Ejecutar (código).**
   - Llama a los especialistas en orden.
   - El guardado lo decide `pide_guardado` con el mensaje del usuario, nunca el LLM.
   - Entre Supply y Marketing pasa solo la categoría (`compartible`).
   - Marketing recibe los mensajes del usuario como datos confirmados. Si el pedido reformulado
     trae cifras que el usuario no escribió (`cifras_ajenas`), se usa el mensaje tal cual.
   - RRHH y Supply reciben el mensaje del usuario tal cual, junto con el pedido reformulado como
     ayuda (`con_pregunta_del_usuario`). Es el mismo criterio que Supply ya usaba con su agente
     SQL: la reescritura no reemplaza a la pregunta.
3. **Componer (código + LLM acotado).** Las salidas de los especialistas se muestran **tal cual**.
   El LLM solo escribe una frase de apertura y una de cierre, y `frase_segura` las descarta si traen
   cifras, contactos, tuteo, promesas de acciones o afirmaciones de guardado.

**Cómo se mantiene lo conversacional sin que invente.** El tono conversacional queda en tres
lugares, cada uno acotado:
- Las frases de apertura y cierre, filtradas por código.
- Las respuestas de tipo "conversación" (saludos, qué podés hacer, qué te pregunté): se rechazan si
  traen cifras o contactos que no estén en la conversación.
- El texto de los especialistas, que ya escriben en prosa.

Lo que no puede hacer el supervisor: escribir datos, piezas ni conclusiones propias.

**Cómo se midió.** Con la auditoría automática (`python -m tests.correr_auditoria`), más una
revisión manual de cada respuesta contra la salida del especialista. Registro completo en
`tests/resultados_auditoria/REGISTRO.md`.
- Primero se corrigieron los defectos del libre, para no castigarlo por errores que no eran de su
  arquitectura (ver las entradas anteriores).
- Para medir el sobreajuste, después se escribieron casos **reservados**: H1 a H4, y H5 a H8 tras el
  último arreglo. Se escribieron después de ajustar los diseños y sus cifras se calcularon con
  pandas antes de correrlos.

| Medición | Libre | Flujo |
|---|---|---|
| 22 consultas de la auditoría, revisión manual | 18/22 | 21/22 |
| Reservados H1 a H4 | 6/7 | 5/7 (antes del arreglo de los dos textos) |
| Reservados nuevos H5 a H8 | 6/7 | 6/7 (misma falla) |
| Tokens por turno (mismos casos) | base | entre 25 % y 37 % menos |
| Llamadas al LLM del supervisor por turno | de 1 a 6 rondas | 2, siempre |
| Tuteo o jerga interna en la respuesta | en 4 a 5 turnos por corrida | ninguno |

**Por qué preferimos el flujo (y por qué no es por acierto).** Con las consultas que se usaron para
ajustar, el flujo acertaba más. Con consultas nuevas los dos aciertan lo mismo, así que buena parte
de esa ventaja era ajuste a las pruebas. Lo elegimos por razones que se sostuvieron en todas las
mediciones:
- **Previsibilidad.** Cada turno es planificar, ejecutar y componer, con 2 llamadas al LLM del
  supervisor. No hay loops, límite de rondas ni reintentos por rechazos de los controles.
- **Fidelidad.** Lo que dicen los especialistas llega sin reescribir, así que las cifras, los
  supuestos y las advertencias (clima, cobre, extrapolación, "no causal") no se pierden.
- **Menos superficie para inventar.** El supervisor no puede escribir datos ni piezas. En el libre
  eso dependía de controles aplicados después de que el modelo escribiera.
- **Costo.** Entre 25 % y 37 % menos tokens, con un costo por turno estable.
- **Trazabilidad.** El plan es un JSON visible en el detalle de la app: se ve qué entendió el
  sistema y qué le pidió a cada área.

**Costos del flujo y alternativas descartadas.**
- El planificador decide todo en una sola llamada y no hay segunda vuelta. En una corrida agregó
  una tarea que nadie pidió (P2.b: otro post de Electro). En el libre, el modelo podía corregirse
  con las pistas de los controles.
- Las respuestas son menos "redactadas". Sin apertura ni cierre, la respuesta es solo el texto del
  especialista.
- Descartado: seguir agregando controles al libre. Cada falla del libre nueva pedía un control nuevo,
  y esas fallas eran de la arquitectura, porque el modelo puede reescribir lo que quiera.
- Descartado: un flujo sin LLM conversacional (solo salidas de especialistas). Pierde los saludos,
  "qué podés hacer" y los seguimientos implícitos ("¿y en Cuyo?").

**Limitaciones de los dos diseños.**
- **Un mensaje que mezcla algo de Hornero con algo fuera de alcance** ("Contame un chiste y decime
  qué región vendió menos Jardín", H4.a) no se rechaza en parte: los dos cuentan el chiste. En el
  flujo, al pasar el mensaje tal cual, el chiste lo escribe el especialista. Resolverlo pediría un
  campo más en el plan y una frase de rechazo fija. Lo dejamos como limitación de los modelos al
  decidir.
- **Una pieza de Marketing que necesita un dato de RRHH** (H7: post de LinkedIn con los días de
  remoto) queda con "[número de días]": ninguno de los dos consulta a RRHH primero. El flujo solo
  tiene el pase Supply → Marketing.

**El supervisor libre se conserva** para seguir comparando: `HORNERO_SUPERVISOR=libre` en el `.env`.
Cómo probarlo y qué quedó pendiente: `etapa2/SUPERVISOR_LIBRE.md`. Tests: `tests/test_flujo.py`
(flujo) y `tests/test_etapa2.py` (libre; `tests/conftest.py` lo fija para esos tests).
