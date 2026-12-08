# Revisión manual · `libre-v2-sin-defectos` (2026-12-08)

Supervisor libre (diseño actual) con los dos defectos de la corrida `especialistas-v1` corregidos:
- La orden de guardar se busca en el mensaje del usuario, pegada al pedido (antes se exigía dentro
  del pedido: M3.b no guardaba aunque el usuario escribió "Guardalo.").
- Los rechazos de traspaso de datos y de guardado dicen cómo corregir (antes el modelo repetía la
  misma llamada rechazada).

Mismos casos: M3 (M3, M3.a, M3.b), M3c, E2.5, P2.

## Resultado: 5/7 turnos

| Turno | `especialistas-v1` | Ahora |
|---|---|---|
| M3 | ✅ | ✅ |
| M3.a | ❌ límite de rondas, pieza sin cambios | ✅ pieza con Sofia, link1.com y bases.com. Marketing escribió "sumá 15 %" sin la palabra "descuento" y quedó pendiente "omite la promoción" (calidad del copy, no del supervisor) |
| M3.b | ❌ límite de rondas, no guardó | ✅ "Válido del 1 al 31 de diciembre de 2026 … Bases y condiciones: bases.com", guardada una vez. Antes de lograrlo, 2 llamadas rechazadas (pedido reescrito; `depende_de` de la misma tarea) |
| M3c | ✅ | ✅ |
| E2.5 | ✅ | ❌ ver abajo |
| P2.a | ✅ | ✅ |
| P2.b | ❌ | ❌ ver abajo |

## Lo que falla

- **E2.5: especialista (Supply).** El agente de Supply le pidió al agente SQL "unidades por categoría
  y por región" y devolvió esa tabla tal cual (el código de Supply reemplaza su texto por la salida de
  SQL, para no inventar cifras). La tabla no responde la pregunta: el total de Electro (179.728) hay
  que sumarlo. El supervisor tomó la celda más alta (AMBA-Electro, 74.894) como total. En las dos
  corridas anteriores Supply hizo dos consultas que respondían directo. Afecta a las dos arquitecturas
  por igual.
- **P2.b: supervisor (arquitectura).** Esta vez no hubo rechazo: el supervisor delegó
  "y lso del 2026?" como tarea nueva, sin `tarea_id`, y Supply lo recibió sin la pregunta anterior.
  Ninguna función está mal: el modelo eligió no continuar la tarea. Es lo que resuelve *reformular*.

## Corrección del corredor

`filas_csv_nuevas` contaba líneas del CSV: una pieza con saltos de línea sumaba 3. Ahora cuenta filas
(`contar_filas`). En las 3 corridas se recalculó desde la traza (eventos `escritura_salida`); solo
cambió M3.b de esta corrida (3 → 1).
