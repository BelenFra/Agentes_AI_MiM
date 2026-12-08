# Supervisor libre: la otra opción, para seguir probando

Desde el 2026-12-08 el supervisor de la etapa 2 por defecto es el **flujo fijo**
(`etapa2/flujo.py`). El diseño anterior, el **supervisor libre** (un LLM con 8 herramientas en
loop, `_responder` en `etapa2/agentes.py`), sigue en el código, con todos sus defectos conocidos
corregidos y medido con la misma auditoría. Por qué elegimos el flujo: `DECISIONES.md`, entrada
"Supervisor de flujo fijo en lugar del supervisor libre".

## Cómo activarlo

En el `.env` de la raíz:

```
HORNERO_SUPERVISOR=libre
```

Se lee en cada turno: no hace falta reiniciar la app, pero conviene abrir un chat nuevo, porque
la memoria de los dos diseños es distinta. Sin la variable, o con cualquier otro valor, se usa el
flujo. En el detalle de la app, el evento `inicio` de la traza dice qué diseño respondió
(`diseno_supervisor`).

## Qué se le corrigió antes de compararlo

Cada arreglo tiene su entrada en `DECISIONES.md`, fechada el 2026-12-08:

- La orden de guardar se busca en el mensaje del usuario y tiene que estar pegada al pedido.
- Los rechazos de los controles dicen cómo corregir: usar `tarea_id` para seguir una tarea de la
  misma área y `depende_de` solo para pasar datos entre áreas.
- Reintenta ante el error 400 `tool_use_failed` de Groq.
- Arreglos en los especialistas, que valen para los dos diseños: la sección "SQL:" la arma el
  código; los legales de WhatsApp los lee el LLM y los verifica el código; Supply le pasa la
  pregunta original a su agente SQL.

## Cómo le fue

Detalle en `tests/resultados_auditoria/REGISTRO.md` y en la `revision_manual.md` de cada corrida.

| Corrida | Libre | Flujo |
|---|---|---|
| 22 consultas de la auditoría (`libre-corregido` / `flujo-v1`), revisión manual | 18/22 | 21/22 |
| Reservados H1 a H4 (`reservados-libre` / `reservados-flujo`) | 6/7 | 5/7 |
| Reservados H5 a H8 (`reservados2-libre` / `flujo-v2`) | 6/7 | 6/7 |

Fallas propias del libre:
- Resume o reescribe lo que dicen los especialistas y pierde datos: E2.7 borró Mendoza, el clima y
  el supuesto del cobre.
- Inventa contactos o acciones que no puede hacer (M2.a).
- Agrega frases a las piezas (E2.1).
- Puede agotar las rondas intentando arreglar una pieza él mismo (M4).
- Tutea y filtra jerga interna ("Aquí tienes el artefacto…", "la referencia literal que pediste").
- A veces gasta rondas en delegaciones que los controles rechazan (H6.b, 4 rondas).

Lo que hace mejor que el flujo:
- Puede corregirse dentro del turno, con las pistas de los controles.
- Pasa los seguimientos casi textuales. En H3.b el reformulador del flujo mezcló "y si me caso" con
  la pregunta anterior, sobre vacaciones.

## Cómo seguir probándolo

- **Auditoría** (avisar antes: una corrida completa del libre, 36 turnos, gasta unos 550k tokens):

  ```
  $env:HORNERO_SUPERVISOR = "libre"
  python -m tests.correr_auditoria MI-ETIQUETA            # todos los casos
  python -m tests.correr_auditoria MI-ETIQUETA H5 H6      # solo algunos
  ```

  Cada corrida deja una línea en `REGISTRO.md`. La revisión manual se escribe a mano, en
  `tests/resultados_auditoria/MI-ETIQUETA/revision_manual.md`.
- **Tests sin Groq:** `pytest tests/test_etapa2.py`. `tests/conftest.py` fija el libre para todos
  los tests, porque esos tests simulan sus piezas internas.
- **Ideas que quedaron sin probar en el libre:**
  - Mostrar las salidas de los especialistas tal cual, como hace el flujo, y que el LLM solo
    escriba alrededor. Eso ataca E2.7, E2.1 y M4.
  - Un filtro de tuteo sobre la respuesta final, como `frase_segura` en el flujo.
- **Pendientes de los dos diseños:**
  - Un mensaje con una parte fuera de alcance (H4.a).
  - Una pieza que necesita un dato de RRHH (H7).
