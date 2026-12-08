# Auditoría UI · corrida `especialistas-v1`

- Fecha: 2026-12-08 11:21 · modelo: openai/gpt-oss-120b · código: a797f33 + cambios sin commitear
- Turnos que pasan todos los chequeos: **4/7** · chequeos: 24/33
- Tiempo total: 101 s · tokens: 171.627

Los chequeos son automáticos. La columna 'revision_manual' de cada JSON dice qué evaluar a mano.

| Caso | Turno | Chequeos | s | Tokens | Rondas sup. | Terminación | Fallan |
|---|---|---|---|---|---|---|---|
| I0 | — | pendiente | | | | | |
| M1 | — | pendiente | | | | | |
| M2 | — | pendiente | | | | | |
| M3 | M3 | ✅ 5/5 | 16.4 | 24281 | 4 | respuesta_final |  |
| M3 | M3.a | ❌ 1/5 | 9.2 | 21680 | 6 | limite_rondas | termina con respuesta final (sin excepción, límite ni respuesta rota); la pieza contiene 'Sofia' o 'Sofía'; la pieza contiene 'link1.com'; la pieza contiene 'bases.com' |
| M3 | M3.b | ❌ 2/5 | 27.1 | 39917 | 6 | limite_rondas | termina con respuesta final (sin excepción, límite ni respuesta rota); la pieza contiene 'bases.com'; agrega 1 fila(s) al CSV de piezas (copia temporal) |
| M3c | M3c | ✅ 5/5 | 13.0 | 23628 | 4 | respuesta_final |  |
| M4 | — | pendiente | | | | | |
| E2.1 | — | pendiente | | | | | |
| E2.2 | — | pendiente | | | | | |
| E2.3 | — | pendiente | | | | | |
| E2.4 | — | pendiente | | | | | |
| E2.5 | E2.5 | ✅ 4/4 | 8.9 | 14650 | 2 | respuesta_final |  |
| E2.6 | — | pendiente | | | | | |
| E2.7 | — | pendiente | | | | | |
| E2.8 | — | pendiente | | | | | |
| S | — | pendiente | | | | | |
| P1 | — | pendiente | | | | | |
| P2 | P2.a | ✅ 5/5 | 19.3 | 32469 | 5 | respuesta_final |  |
| P2 | P2.b | ❌ 2/4 | 7.3 | 15002 | 5 | respuesta_final | contiene 'Electro'; contiene '143980' |
