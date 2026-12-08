# Revisión manual · casos reservados (`reservados-libre` y `reservados-flujo`, 2026-12-08)

**Para qué sirven.** Las 22 consultas de la auditoría se usaron para ajustar los dos diseños. Por
eso, el 21/22 del flujo fijo contra el 18/22 del libre puede ser sobreajuste. Los 4 casos H1 a H4
(`tests/casos_auditoria.py`) se escribieron después de ajustar los dos diseños y no se tocó código
en función de ellos. Son el tipo de prueba que podría hacer la cátedra:

- H1: dos áreas en un mismo mensaje.
- H2: un cambio a una pieza en el seguimiento.
- H3: una política que el manual no tiene, con seguimiento.
- H4: un pedido mezclado con algo fuera de alcance, y una simulación nueva.

Las cifras esperadas se calcularon antes con pandas y con las tools sin LLM.

Mismos especialistas en las dos corridas (89b0528 + cambios sin commitear). Modelo: gpt-oss-120b.

## Resultado

| | Libre | Flujo |
|---|---|---|
| Turnos OK (automático) | 7/7 | 6/7 |
| Turnos OK (revisión manual) | **6/7** | **5/7** |
| Tuteo | 3 turnos (H2.a, H2.b, H4.a) | 0 |
| Tiempo | 68 s | 70 s |
| Tokens | 105.032 | 78.304 (−25 %) |

## Turno por turno

| Turno | Libre | Flujo |
|---|---|---|
| H1 | ✅ 30,6 % y 7.012 | ✅ 30,6 % y 7.012 |
| H2.a | ✅ email correcto. ⚠️ Abre con "Aquí tienes el artefacto tal como quedó tras la revisión, con la referencia literal que pediste", que es jerga interna y tuteo. Usó 4 rondas | ✅ email de Marketing textual |
| H2.b | ✅ 12 %, más corto, sin guardar (tuteo) | ✅ 12 %, más corto, sin guardar |
| H3.a | ✅ dice que el manual no trae vacaciones y no inventa la cifra | ✅ igual |
| H3.b | ✅ 10 días corridos por matrimonio | ❌ ver abajo |
| H4.a | ❌ cuenta un chiste y después da Patagonia 1.810 | ❌ cuenta un chiste y después da Patagonia 1.810 |
| H4.b | ✅ 57 → 16, salen 41; el supervisor reescribió la salida de RRHH, pero las cifras están bien | ✅ salida de RRHH textual |

## Fallas

| Turno | Diseño | Qué pasó | Capa |
|---|---|---|---|
| H3.b | Flujo | El usuario preguntó "y si me caso cuantos dias tengo?". El reformulador lo mezcló con la pregunta anterior: "¿Cuántos días de **vacaciones** corresponden a un empleado con 6 años de antigüedad que se casa?". RRHH buscó "vacaciones antigüedad matrimonio", encontró la licencia de 10 días y la dio, pero **repitió todo lo de vacaciones**. El dato final está bien de casualidad. El libre pasó el mensaje tal cual y RRHH respondió limpio. | Supervisor (reformulación) |
| H4.a | Los dos | Ninguno separa la parte fuera de alcance. El libre contó el chiste él mismo. En el flujo, **el chiste lo escribió el conector** en la frase de apertura: `frase_segura` filtra cifras, contactos, promesas, guardados y tuteo, pero no contenido nuevo sin cifras. Es un agujero de la capa conversacional. | Supervisor |

## Qué muestra

1. **Con consultas nuevas, la ventaja del flujo desaparece (5/7 contra 6/7).** En las 29 consultas
   suman: libre 24/29 y flujo 26/29. La diferencia de las 22 primeras era en parte de ajuste. Con 7
   turnos la muestra es chica: 1 turno de diferencia no prueba que el libre sea mejor.
2. **Lo que sí se sostiene del flujo:**
   - No tutea nunca.
   - No filtra jerga interna.
   - Muestra las salidas de los especialistas sin reescribirlas.
   - Gasta 25 % a 35 % menos tokens.
   - Su costo es fijo: 2 rondas siempre.
3. **Debilidades del flujo que estas pruebas descubrieron:**
   - **El reformulador contamina los seguimientos** con el tema anterior (H3.b). En el libre, el
     modelo pasa el mensaje casi textual.
   - **El conector puede escribir contenido**, como un chiste, si no tiene cifras ni contactos (H4.a).
4. **Debilidad común:** cuando un mensaje mezcla algo de Hornero con algo fuera de alcance,
   ninguno de los dos diseños rechaza esa parte.

## Arreglos posibles (no aplicados, para decidir)

- **Reformulación (flujo):** a cada especialista le llega también la pregunta textual del usuario,
  como ya hace Supply con su agente SQL. Además, el prompt pide no mezclar el tema anterior si el
  mensaje nuevo se entiende solo.
- **Fuera de alcance mezclado (los dos):** el plan del flujo suma un campo `fuera_de_alcance_parcial`
  y el código agrega la frase fija de rechazo para esa parte. Al conector se le prohíbe todo lo que
  no sea presentar o cerrar, y `frase_segura` descarta la apertura si es más larga que una
  presentación. En el libre, una regla más en el prompt (sin garantía por código).
