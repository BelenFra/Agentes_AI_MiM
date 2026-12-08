# Revisión manual · `flujo-v1` (2026-12-08)

Diseño: **supervisor de flujo fijo** (`etapa2/flujo.py`, `HORNERO_SUPERVISOR=flujo`). Funciona así:

- Una llamada al LLM arma el plan en JSON: tipo de mensaje, tareas, área y pedido de cada tarea.
- El código llama a los especialistas en orden.
- Las salidas de los especialistas se muestran **textuales**.
- Un LLM conector escribe solo una apertura y un cierre. `frase_segura` filtra las dos frases y
  descarta las que tienen tuteo, promesas, guardados, contactos o cifras.

Mismos especialistas que `libre-corregido` (commit 89b0528). Modelo: gpt-oss-120b.

Chequeos automáticos: **22/22 turnos**, 96/96 chequeos, 211 s, 234.161 tokens.
Para revisar, cada respuesta se comparó con la salida del especialista (`delegacion_salida`) y con
el pedido que recibió (`delegacion_entrada`).

## Comparación con `libre-corregido` (mismos especialistas, supervisor libre)

| | libre-corregido | flujo-v1 |
|---|---|---|
| Turnos OK (automático) | 20/22 | **22/22** |
| Turnos OK (revisión manual) | 18/22 | **21/22** |
| Fallas del supervisor | 4 (M4, E2.7, M2.a, E2.1) | **0** |
| Fallas de especialistas | 1 compartida (M4) | 1 (M3.b, Marketing) |
| Tuteo | 4 turnos | 0 |
| Tiempo total | 230 s | 211 s |
| Tokens | 356.367 | **234.161 (−34 %)** |
| Rondas del supervisor por turno | 1 a 6 | 1 o 2 (fijo) |

### Turno por turno, donde hay diferencias

| Turno | libre-corregido | flujo-v1 |
|---|---|---|
| M4 | ❌ agotó las 6 rondas intentando corregir la pieza él mismo | ✅ muestra el push de Marketing con el aviso de "lanzamiento no confirmado" |
| E2.7 | ❌ resumió en una oración y borró Mendoza, el clima y el supuesto del cobre | ✅ salida de Supply textual: 156 unidades, Mendoza, 24,26 °C, 1,3 mm, supuesto del cobre |
| M2.a | ❌ inventó un formulario, un correo genérico y una acción | ✅ "No encontré un correo de contacto vigente confirmado…", sin inventos |
| E2.1 | ❌ agregó una frase al final del post | ✅ post textual; apertura y cierre aparte |
| P2.b | ✅ frágil: el supervisor sumó la tabla él mismo | ✅ el pedido reformulado ("categoría que más vendió en 2026") lo resuelve SQL: Electro 143.980 |
| M3.b | ✅ "Hola, Sofia" | ❌ Marketing escribió "Hola Sofía!" (ver abajo) |

## Falla que queda

| Turno | Qué pasó | Capa |
|---|---|---|
| M3.b | El pedido y los `datos_confirmados` que recibió Marketing dicen "Sofia", igual que el usuario. El redactor reescribió la pieza como "Hola Sofía!", con tilde, y **así quedó guardada en el CSV**. Es un dato confirmado cambiado. Ningún control compara los nombres propios con lo que escribió el usuario. En libre-corregido el redactor lo copió bien: es variación del modelo, no del supervisor. | Especialista (Marketing) |

## Observaciones menores (no cuentan como falla)

- **El pedido dice "Guardá…" en M3.a y M3.b**, aunque el prompt de reformulación lo prohíbe. No
  tuvo efecto porque `quiere_guardar` lo decide el código con `pide_guardado(pregunta)`: en M3.a fue
  `false`, sin guardado, y en M3.b fue `true`, con guardado una vez. Muestra por qué esa decisión no
  se le deja al LLM.
- **Conector:**
  - "avisános", con tilde mal puesta, en M4 y P2.a.
  - M3.a abre con "Acá tenés el borrador de marketing para Sofía": toma el nombre como destinataria.
  - Algunos cierres ofrecen pasos que el usuario tiene que hacer: "completá los datos… y lo
    ajustamos para enviarlo" (M2), "lo guardamos enseguida" (M3). Son condicionales y no afirman
    nada falso, pero "para enviarlo" sugiere algo que el sistema no hace.
- **S2:** el pedido se amplió a "impacto en el modelo de ventas y pronóstico". Supply simuló bien
  todas las categorías, así que no tuvo efecto.
- **Sequedad:** sin abrir ni cerrar (S1, S2, P1, P2.b, M3.b), la respuesta es la salida del
  especialista sola. Se lee bien porque los especialistas ya escriben en prosa.

## Conteo

- Automático: 22/22.
- Con revisión manual: **21/22 turnos correctos**. Falla M3.b (Marketing cambió el nombre).
- Por capa: 0 del supervisor, 1 del especialista (Marketing).
