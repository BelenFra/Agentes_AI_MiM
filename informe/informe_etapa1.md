# Etapa 1: Marketing, generación de contenido con agentes secuenciales

## 1. Qué resuelve

Marketing hoy produce sus piezas a mano: alguien define qué comunicar, alguien lo escribe y otra
persona revisa que cumpla la guía de marca. Construimos un pipeline de **tres agentes en
secuencia** que replica ese recorrido a partir de un pedido en lenguaje natural, por ejemplo
"Proponé un mensaje de WhatsApp para clientes Nuevos con un 15% de descuento en Cocina y
guardalo". La salida es el texto de la pieza más una línea de imagen sugerida.

## 2. Arquitectura

![Diagrama de la etapa 1](diagrama_etapa1.svg)

El flujo es un `StateGraph` de LangGraph con tres nodos: **estratega → redactor → revisor**.
Los nodos se comunican a través de un estado compartido (pedido, brief, reglas, borrador, pieza
final y detalle de pasos), y **es el código el que decide qué parte del estado recibe cada
agente**. Una arista condicional corta el flujo después del estratega si el pedido no es de
marketing.

Entre los agentes hay pasos **determinísticos en código** (recuadros punteados): medir la pieza,
decidir si se guarda y guardarla. Usamos el LLM para lo que requiere criterio (estrategia,
redacción, corrección de tono) y el código para lo que tiene que cumplirse siempre (largos,
límites, escritura en el historial).

## 3. Agentes, tools y datos

| Agente | Qué hace | Tools | Qué recibe |
|---|---|---|---|
| **Estratega** | Decide **qué** comunicar: canal, segmento, objetivo, mensaje clave, datos pendientes y qué no repetir (el *brief*). | `leer_historial`, `buscar_en_guia` (RAG) | El pedido. |
| **Redactor** | Escribe la pieza respetando las reglas del canal. No cambia la estrategia. | Ninguna | Pedido, brief, fuentes recuperadas por el estratega y reglas fijas del canal. |
| **Revisor** | Controla la guía (largo, hashtags, emojis, voseo, palabras prohibidas, legales, datos inventados) y corrige. | Ninguna | Pedido, brief, fuentes, reglas, borrador y las **medidas exactas que tomó el código**. No recibe el historial completo. |
| **Agente de consultas** *(fuera del grafo)* | Responde dudas sobre la guía o el historial ("¿qué legales lleva un WhatsApp?"). No escribe piezas. | `buscar_en_guia`, `buscar_en_historial` | La pregunta y las fuentes que busca el código. |

**Datos y tools:**
- **`guia_de_marca.pdf` → RAG** (`common/rag.py`, compartido con la etapa 2): chunks de 500
  caracteres, embeddings, índice **FAISS guardado en disco** y búsqueda con k=3. El índice se arma
  la primera vez y después se lee del archivo.
- **`contenidos_aprobados.csv`**: tool de lectura `leer_historial(segmento)`, que devuelve las
  últimas piezas de ese segmento y las enviadas a "Todos", y tool de escritura
  `guardar_pieza(canal, segmento, titulo, texto)`, que agrega una fila con las mismas columnas.
- **`reglas_marca.py`**: las reglas fijas de cada canal (largos, hashtags, emojis, llamado a la
  acción, legales y palabras prohibidas), copiadas de las tablas de la guía.

Cada agente tiene un system prompt con **rol, alcance y tono** (español rioplatense, cercano,
sin exageraciones), y los tres comparten la misma instrucción explícita de **no inventar datos**:
precios, porcentajes, plazos, fechas, códigos, links, mails, teléfonos, garantías ni
características de producto. Si falta un dato, la pieza lleva un marcador como `[link]`.

## 4. Decisiones de diseño y alternativas descartadas

1. **Tres agentes con responsabilidades separadas** (definir, escribir, revisar), como el
   proceso manual. *Descartamos* un único agente, porque mezcla responsabilidades y la consigna
   pide tres. También *descartamos* que el revisor devuelva la pieza al redactor, porque suma
   llamadas al LLM con un cupo de Groq ajustado: el revisor corrige él mismo.

2. **Solo el estratega busca información.** Con los tres agentes buscando en la guía, una
   consulta hacía ~10 llamadas al LLM y tardaba entre 60 y 145 s. Con solo el estratega, ~5
   llamadas. Si el estratega no usa sus tools, el código las llama igual y agrega el resultado
   a las fuentes.

3. **Las reglas fijas de la guía van en código, no en el RAG.** Al extraer el texto del PDF, las
   tablas por canal se desordenan y el chunking puede partirlas. En una prueba, el revisor no
   detectó que faltaba el hashtag obligatorio #HorneroEnCasa porque la regla le llegó ilegible.
   El RAG queda para el texto corrido: tono por segmento, recuperación de clientes y ejemplos.
   *Alternativa descartada:* extraer las tablas con `pdfplumber`, por complejidad.
   *Costo:* si cambia la guía, hay que actualizar el archivo a mano.

4. **El código mide la pieza; el LLM no cuenta.** El LLM ve tokens, no letras: en una prueba,
   el revisor "recortó a 90 caracteres" un push borrando palabras sueltas y afirmó que no había
   emojis en una pieza que tenía uno. Ahora `controlar_pieza()` mide caracteres, palabras,
   emojis, hashtags y links, y le pasa las medidas al revisor como "CONTROL AUTOMÁTICO". Después
   de la corrección, el código vuelve a medir y, si todavía no cumple, el revisor tiene **una
   sola** corrección más, para cuidar el cupo de Groq.

5. **El código guarda la pieza, no un agente.** Cuando guardaba el revisor, el resultado no era
   confiable: guardó la misma pieza tres veces por reintentos, después dos versiones distintas,
   y con gpt-oss-120b escribió la llamada como texto y no guardó nada. Ahora, si el pedido dice
   "guardá" y la pieza pasa todos los controles, el código llama a `guardar_pieza`. Así, **ningún
   agente tiene permiso de escritura** (mínimo privilegio), y la tool además descarta textos ya
   guardados. *Alternativa descartada:* que el revisor tuviera la tool solo cuando se pide
   guardar, porque seguía dependiendo de que el LLM la usara bien.

6. **Controles de datos no confirmados.** Pese a la instrucción de no inventar, aparecieron
   links ("horter.no/culinaria", "bit.ly/SillonesPremium"), un mail de soporte, características
   ("inverter") y promociones que el pedido no traía ("cuotas sin interés"). El código detecta
   links, mails, porcentajes, fechas, promociones y exclusividades que no figuran en el pedido.
   Si encuentra alguno, el revisor tiene que corregirlo y la pieza no se guarda como aprobada.

7. **Razonamiento según el agente.** Usamos `reasoning_effort="medium"` para el estratega,
   porque usa tools: con `low`, gpt-oss-20b armaba mal el nombre de la tool en 2 de cada 3
   intentos (error 400 `tool_use_failed`). Para el redactor y el revisor usamos `low`: gastan
   menos tokens y responden más rápido. Además, `invocar()` reintenta ante ese error o ante una
   respuesta vacía.

8. **Carga diferida del modelo de embeddings.** Importar y cargar el modelo tardaba entre 13 y
   21 s, y la app no abría hasta terminar. Ahora se carga en segundo plano mientras la persona
   escribe, y la app abre en ~2,6 s.

## 5. Límites de alcance

- **Prompt:** el estratega responde "FUERA DE ALCANCE" si el pedido no es una pieza de marketing
  de Hornero, y la arista condicional termina el flujo con **una sola llamada** al LLM. Sin esto,
  "¿quién ganó el Mundial?" terminaba en un email inventado.
- **Datos:** el redactor y el revisor no tienen tools, y el revisor no ve el historial completo.
- **Escritura:** solo el código escribe en el CSV, solo si el pedido lo pide y la pieza cumple.
  Un pedido que dice "no lo guardes" no activa el guardado.
- **No inventar:** la instrucción está en los tres prompts y el código hace los controles del
  punto 4.6.

## 6. Resultados de las consultas de prueba

> **A completar:** volver a correr las 4 consultas con el código final, guardar las piezas en
> `contenidos_aprobados.csv` y completar la tabla. Los tiempos de abajo son de la versión del
> 2026-12-03, con gpt-oss-120b, y cambian con los ajustes posteriores.

| # | Consulta | Resultado | Tiempo |
|---|---|---|---|
| 1 | Post de Instagram, Premium, muebles de exterior | _a completar_ | 4,7 s* |
| 2 | Email para recuperar clientes con problemas de entrega | _a completar_ | 27,9 s* |
| 3 | WhatsApp, Nuevos, 15% en Cocina, **guardar** | _a completar_ | 118,3 s* |
| 4 | Push, Recurrentes, aires, sin repetir | _a completar_ | 68,3 s* |
| — | Fuera de alcance (Mundial) | Rechazado por el estratega | 5,7 s* |

\* Versión anterior. Las diferencias de tiempo salen de cuántas llamadas al LLM hace cada
consulta: la segunda corrección del revisor y el guardado suman pasos, y cuando se supera el
límite de 8.000 tokens por minuto de Groq, la librería espera y reintenta. El texto completo de
cada pieza va al anexo.

## 7. Limitaciones conocidas

- **Reglas copiadas a mano:** si la guía cambia, hay que actualizar `reglas_marca.py`.
- **El prompt no garantiza obediencia:** los datos inventados que el código no puede detectar
  con una regla (por ejemplo, un beneficio de producto descripto con palabras nuevas) siguen
  dependiendo del prompt.
- **Controles conservadores:** los controles por palabras pueden marcar como "no confirmada"
  una afirmación legítima, por ejemplo "tecnología" en un producto. En ese caso, la pieza sale
  con un aviso y no se guarda.
- **Si la segunda corrección tampoco cumple,** la pieza se muestra con la falla visible y no se
  guarda.
- **Cupo de Groq:** una consulta gasta entre 10.000 y 20.000 tokens, así que el plan gratis
  alcanza para ~10 a 15 consultas por día.
- **El redactor ahora ve las fuentes** (antecedentes del historial y fragmentos de la guía).
  Esto mejora la consistencia y evita repetir campañas, pero suma tokens por consulta.
