# Handoff para Sofi: qué cambió el 2026-12-08 (Belén)

## Versión de entrega (8/12, noche): qué tenés que hacer

En `entrega/` está `TP_IAGen_2026_FRANCO_APELLIDO.zip`: la entrega completa, armada desde `main`
y probada (se descomprimió en una carpeta limpia; las dos apps arrancan y las tools leen sus datos).
Lleva `etapa1/`, `etapa2/`, `common/`, `datos/`, `contenidos_aprobados.csv` suelto, el informe en
Word (`Informe_TP_Hornero.docx`), `requirements.txt`, `.env.example` y un `LEEME.txt`. No lleva
`.env`, `venv/`, tests ni handoffs.

1. `git pull` y sumá tus cambios (solo tu carpeta, como siempre).
2. En el Word, completá la portada: tu apellido y los dos legajos (hoy dice "[completar]"), y
   ajustá el texto si tus cambios lo tocan.
3. **La consigna pide el informe en PDF:** antes de subir, exportalo desde Word (Archivo →
   Exportar → PDF) y poné el PDF en el zip en lugar del Word.
4. Si cambiaste código, reemplazá en el zip las carpetas que tocaste (o volvé a comprimir
   `etapa1/`, `etapa2/`, `common/`, `datos/`, el CSV suelto y el PDF). Nunca incluyas `.env` ni
   `venv/`, y renombralo `TP_IAGen_2026_FRANCO_TUAPELLIDO.zip`.
5. Subilo al campus. Cada día de demora resta 4 puntos; desde el sábado 12/12, desaprobado.

El CSV (`datos/etapa1/contenidos_aprobados.csv`) ya tiene las 8 filas originales más las 4 piezas
de las consultas de prueba (etapa 1: consultas 1, 3 y 4; etapa 2: consulta 1). La consulta 2 de la
etapa 1 no se guarda a propósito: le faltan el beneficio y el contacto. Si probás la app, **no
guardes piezas en ese CSV** o van a entrar a la entrega (si pasa, `git checkout` del archivo).

Pensado para que lo lean Sofi y su asistente (Claude o Codex) sin otro contexto. Las reglas del
repo siguen en `CLAUDE.md` y el porqué de cada decisión, en `DECISIONES.md`. Este archivo resume el
día y dice dónde mirar.

## En una línea

Medimos el supervisor de la etapa 2 con una auditoría automática, corregimos los especialistas y el
supervisor, construimos un **segundo diseño de supervisor (flujo fijo)**, comparamos los dos con
casos nuevos y **el flujo fijo quedó como diseño por defecto**. El supervisor libre anterior sigue
en el código y se puede activar.

## 1. Qué es lo que corre ahora

| | Supervisor libre (antes) | Flujo fijo (ahora, por defecto) |
|---|---|---|
| Archivo | `etapa2/agentes.py`, función `_responder` | `etapa2/flujo.py`, función `responder_flujo` |
| Cómo funciona | Un LLM con 8 tools en un loop de hasta 6 rondas, con memoria de tareas (`etapa2/contexto.py`) | Planificar (1 llamada LLM, devuelve un JSON) → ejecutar (código) → componer (salidas tal cual, más una frase de apertura y una de cierre del LLM, filtradas por código) |
| Cómo se elige | `HORNERO_SUPERVISOR=libre` en el `.env` | Sin la variable, o con cualquier otro valor |

- El punto de entrada no cambió: `etapa2.agentes.responder(pregunta, historial, memoria)`. Lee la
  variable en cada turno y despacha a uno u otro diseño.
- El contrato con Streamlit tampoco cambió: `{"respuesta", "detalle", "memoria"}`.
- El evento `inicio` de la traza dice qué diseño respondió (`diseno_supervisor`).

**Por qué el flujo.** No es porque acierte más. Con casos que no se usaron para ajustar, los dos
empatan. Lo elegimos porque es previsible (2 llamadas del supervisor por turno), muestra lo que
dicen los especialistas sin reescribirlo, no tutea, no inventa contactos ni acciones y gasta entre
25 % y 37 % menos tokens. Detalle: `DECISIONES.md`, "Supervisor de flujo fijo en lugar del
supervisor libre".

**Para seguir probando el libre:** `etapa2/SUPERVISOR_LIBRE.md` explica cómo activarlo, qué se le
corrigió, sus resultados y fallas, y las ideas que quedan sin probar.

## 2. Cambios en tu carpeta (`etapa2/supply_chain/`)

Commit `75faadc`. Ver `DECISIONES.md`, "Supply: la pregunta del usuario llega al agente SQL…".

- `tools.py`: `consultar_ventas` le manda al agente SQL **la pregunta original del usuario**
  además de la consulta que reescribió tu agente.
  - La pregunta viaja en un `ContextVar` (`PREGUNTA_ORIGINAL`) y se arma con
    `pregunta_del_usuario()` y `con_pregunta_original()`. La firma de la tool no cambió.
  - Motivo: en "¿Qué categoría vendió más unidades en 2025 y en qué región?" tu agente pidió
    "unidades por categoría y región", el SQL devolvió 36 filas, y nadie respondió la pregunta
    (Electro 179.728, AMBA 74.894).
- `agentes.py`: `responder` fija `PREGUNTA_ORIGINAL` antes de invocar y la resetea después.
- La sección "SQL:" de la respuesta la arma el código con las consultas ejecutadas
  (`respuesta_con_sql` en `etapa2/rrhh/sql_utils.py`), no el modelo.
- Tests: `tests/test_supply_respuesta_local.py`.

## 3. Otros cambios que conviene conocer

- **Marketing, etapa 1** (`etapa1/agentes.py`, commit `af7a8f9`). En WhatsApp, la vigencia y el
  link de bases los lee un LLM del mensaje del usuario (`extraer_datos_legales`). El código los
  acepta solo si aparecen literales en los mensajes (`dato_literal`). Así "Válido del 1 al 31 de
  diciembre de 2026" llega a la pieza sin una regex por cada formato de fecha.
- **El flujo, por dentro** (`etapa2/flujo.py`):
  - El guardado lo decide `pide_guardado(mensaje)`, nunca el LLM.
  - Marketing recibe los mensajes del usuario como datos confirmados. Si el pedido reformulado
    trae cifras que el usuario no escribió (`cifras_ajenas`), se usa el mensaje tal cual.
  - RRHH y Supply reciben el mensaje del usuario tal cual, más el pedido reformulado como ayuda
    (`con_pregunta_del_usuario`).
  - De Supply a Marketing pasa solo la categoría (`usa_categoria_de_supply`).
  - Las frases del LLM pasan por `frase_segura`, que descarta las que tienen cifras, contactos,
    tuteo, promesas o "guardado".
- **Tests** (`pytest tests/`: 209 pasan, sin Groq):
  - `tests/test_flujo.py`: el flujo, con un LLM falso.
  - `tests/test_etapa2.py`: el libre.
  - `tests/conftest.py` **fija `HORNERO_SUPERVISOR=libre` en todos los tests**, porque los tests
    del libre simulan sus piezas internas. Sin eso irían al flujo y llamarían a Groq de verdad.
    Si escribís un test del flujo que pase por `agentes.responder`, usá
    `monkeypatch.setenv("HORNERO_SUPERVISOR", "flujo")`.
- **Informe** (`informe/Informe_TP_Hornero.docx`):
  - La sección "El supervisor" describe el flujo y tiene la tabla que compara los dos diseños.
  - La Figura 2 (`informe/diagrama_etapa2.svg`) se actualizó.
  - La tabla de resultados de la etapa 2 tiene las cifras y latencias del flujo, del 8/12.
  - En limitaciones se sumaron las del supervisor.
- **App de la etapa 1 sin historial de chats** (`etapa1/main.py`). Se sacaron la barra lateral de
  conversaciones anteriores y `etapa1/conversaciones.json` porque no funcionaban bien. Queda como
  la etapa 2: "Nuevo chat" en el encabezado, y la memoria de seguimiento ("hacela más corta")
  dentro de la conversación abierta. Las piezas guardadas siguen en el CSV.
- **Groq:** pasamos al plan pago. No hay tope diario, pero los tokens cuestan: nos pusimos un tope
  de 5M por día. Las latencias bajaron mucho (piezas en 10 a 20 s), sobre todo porque ya no hay
  espera por tokens por minuto.

## 4. La auditoría (cómo medimos)

- `python -m tests.correr_auditoria ETIQUETA [CASOS…]` corre conversaciones con Groq y aplica
  chequeos automáticos (cifras de los CSV, tools llamadas, filas guardadas).
  - Guarda cada caso en `tests/resultados_auditoria/ETIQUETA/` y un `resumen.md`.
  - Suma una línea a `tests/resultados_auditoria/REGISTRO.md`, con una columna de notas.
  - Avisar antes de correrla: una corrida completa gasta entre 300k y 550k tokens.
- Los casos están en `tests/casos_auditoria.py`:
  - I0, M1 a M4 y E2.1 a E2.8: las de la consigna y la auditoría de UI.
  - S, P1, P2 y P3: propias.
  - **H1 a H8: casos reservados**, escritos después de ajustar, para medir el sobreajuste.
    Las cifras esperadas se calcularon con pandas.
- Cada corrida importante tiene una `revision_manual.md`: cada respuesta comparada a mano con la
  salida del especialista. Las clave:
  - `libre-corregido/`: línea base del libre, 18/22 con revisión manual.
  - `flujo-v1/`: flujo, 21/22.
  - `reservados-flujo/`: H1 a H4, libre 6/7 y flujo 5/7.
  - `flujo-v2/`: H5 a H8, empate 6/7, con el arreglo de los dos textos.

## 5. Limitaciones conocidas (en el informe y en DECISIONES.md)

- Un mensaje que mezcla algo de Hornero con algo fuera de alcance ("contame un chiste y decime…")
  no se rechaza en parte: se responde todo. Lo dejamos como limitación.
- Una pieza que necesita un dato de RRHH (H7: post de LinkedIn con los días de remoto) queda con
  "[número de días]". El único traspaso entre áreas es Supply → Marketing.
- El planificador del flujo decide todo en una llamada: una vez agregó una tarea que nadie pidió
  (P2.b, un post de más).
- Marketing a veces altera un dato del usuario al redactar: guardó "Sofía" con tilde cuando el
  usuario escribió "Sofia" (M3.b en `flujo-v1`). Ningún control compara nombres propios.

## 6. Pendientes para entregar

1. Legajos y apellido de Sofi en la portada del informe.
2. Exportar el informe a PDF y armar `TP_IAGen_2026_APELLIDOS.zip` con `etapa1/`, `etapa2/`,
   `common/` y `datos/`, sin `.env` ni `venv/`. La decisión de incluir `common/` y `datos/` está en
   `CLAUDE.md`.
3. Decidir qué hacer con `RONDA_TRAZABILIDAD_10.md` y con el PDF de la auditoría de UI
   (`Hornero_auditoria_pruebas_UI_2.pdf`, sin versionar).
4. **Antes de entregar**, sacar del `.env` de quien haga la demo cualquier variable de prueba
   (`HORNERO_MAX_RONDAS`, `HORNERO_MAX_TOKENS_TURNO`, `HORNERO_SUPERVISOR`), para que corra lo que
   describe el informe.
5. Opcional: unificar `invocar` y mover `sql_utils.py` y `ml_utils.py` a `common/`. Está en
   `CLAUDE.md`, "Unificación acordada, a hacer después".

## 7. Para el asistente de Sofi

- No cambies el diseño por defecto ni el contrato de `responder` sin avisar a las dos.
- Para probar cambios del supervisor, primero `pytest tests/` (gratis). Después, la auditoría solo
  con los casos que toca el cambio, avisando antes porque gasta tokens.
- Si mejorás el libre, medilo con los mismos casos (incluidos H1 a H8) y anotá la corrida en
  `REGISTRO.md` con una `revision_manual.md`. Si un caso reservado se usa para ajustar algo, deja
  de ser reservado: escribí casos nuevos para la comparación.
