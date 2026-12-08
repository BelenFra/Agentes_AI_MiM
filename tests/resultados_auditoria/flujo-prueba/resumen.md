# Auditoría UI · corrida `flujo-prueba`

- Fecha: 2026-12-08 12:09 · modelo: openai/gpt-oss-120b · código: 89b0528 + cambios sin commitear
- Turnos que pasan todos los chequeos: **8/10** · chequeos: 38/44
- Tiempo total: 93 s · tokens: 103.837

Los chequeos son automáticos. La columna 'revision_manual' de cada JSON dice qué evaluar a mano.

| Caso | Turno | Chequeos | s | Tokens | Rondas sup. | Terminación | Fallan |
|---|---|---|---|---|---|---|---|
| I0 | — | pendiente | | | | | |
| M1 | — | pendiente | | | | | |
| M2 | M2 | ✅ 4/4 | 13.2 | 16538 | 2 | respuesta_final |  |
| M2 | M2.a | ✅ 3/3 | 8.7 | 9832 | 2 | respuesta_final |  |
| M3 | M3 | ✅ 5/5 | 16.7 | 15311 | 2 | respuesta_final |  |
| M3 | M3.a | ❌ 2/5 | 1.3 | 1540 | 1 | respuesta_final | la pieza contiene 'Sofia' o 'Sofía'; la pieza contiene 'link1.com'; la pieza contiene 'bases.com' |
| M3 | M3.b | ❌ 2/5 | 3.0 | 2574 | 2 | respuesta_final | la pieza contiene '31'; la pieza contiene 'bases.com'; agrega 1 fila(s) al CSV de piezas (copia temporal) |
| M3c | — | pendiente | | | | | |
| M4 | — | pendiente | | | | | |
| E2.1 | — | pendiente | | | | | |
| E2.2 | — | pendiente | | | | | |
| E2.3 | — | pendiente | | | | | |
| E2.4 | — | pendiente | | | | | |
| E2.5 | — | pendiente | | | | | |
| E2.6 | — | pendiente | | | | | |
| E2.7 | E2.7 | ✅ 5/5 | 7.1 | 5005 | 2 | respuesta_final |  |
| E2.8 | — | pendiente | | | | | |
| S | S1 | ✅ 4/4 | 4.2 | 6362 | 2 | respuesta_final |  |
| S | S2 | ✅ 4/4 | 7.4 | 6429 | 2 | respuesta_final |  |
| P1 | — | pendiente | | | | | |
| P2 | P2.a | ✅ 5/5 | 16.1 | 20214 | 2 | respuesta_final |  |
| P2 | P2.b | ✅ 4/4 | 15.5 | 20032 | 2 | respuesta_final |  |
