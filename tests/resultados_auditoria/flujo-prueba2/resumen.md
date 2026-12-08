# Auditoría UI · corrida `flujo-prueba2`

- Fecha: 2026-12-08 12:12 · modelo: openai/gpt-oss-120b · código: 89b0528 + cambios sin commitear
- Turnos que pasan todos los chequeos: **5/7** · chequeos: 26/31
- Tiempo total: 79 s · tokens: 83.691

Los chequeos son automáticos. La columna 'revision_manual' de cada JSON dice qué evaluar a mano.

| Caso | Turno | Chequeos | s | Tokens | Rondas sup. | Terminación | Fallan |
|---|---|---|---|---|---|---|---|
| I0 | — | pendiente | | | | | |
| M1 | — | pendiente | | | | | |
| M2 | M2 | ✅ 4/4 | 12.3 | 13610 | 2 | respuesta_final |  |
| M2 | M2.a | ✅ 3/3 | 5.5 | 7212 | 2 | respuesta_final |  |
| M3 | M3 | ✅ 5/5 | 16.6 | 14879 | 2 | respuesta_final |  |
| M3 | M3.a | ❌ 2/5 | 5.7 | 4533 | 2 | respuesta_final | la pieza contiene 'Sofia' o 'Sofía'; la pieza contiene 'link1.com'; la pieza contiene 'bases.com' |
| M3 | M3.b | ❌ 3/5 | 16.1 | 15729 | 2 | respuesta_final | la pieza contiene 'bases.com'; agrega 1 fila(s) al CSV de piezas (copia temporal) |
| M3c | — | pendiente | | | | | |
| M4 | — | pendiente | | | | | |
| E2.1 | — | pendiente | | | | | |
| E2.2 | — | pendiente | | | | | |
| E2.3 | — | pendiente | | | | | |
| E2.4 | — | pendiente | | | | | |
| E2.5 | — | pendiente | | | | | |
| E2.6 | — | pendiente | | | | | |
| E2.7 | — | pendiente | | | | | |
| E2.8 | — | pendiente | | | | | |
| S | — | pendiente | | | | | |
| P1 | — | pendiente | | | | | |
| P2 | P2.a | ✅ 5/5 | 16.6 | 19751 | 2 | respuesta_final |  |
| P2 | P2.b | ✅ 4/4 | 6.6 | 7977 | 2 | respuesta_final |  |
