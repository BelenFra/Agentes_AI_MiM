# Auditoría UI · corrida `libre-v2-sin-defectos`

- Fecha: 2026-12-08 11:33 · modelo: openai/gpt-oss-120b · código: af7a8f9 + cambios sin commitear
- Turnos que pasan todos los chequeos: **5/7** · chequeos: 30/33
- Tiempo total: 113 s · tokens: 172.259

Los chequeos son automáticos. La columna 'revision_manual' de cada JSON dice qué evaluar a mano.

| Caso | Turno | Chequeos | s | Tokens | Rondas sup. | Terminación | Fallan |
|---|---|---|---|---|---|---|---|
| I0 | — | pendiente | | | | | |
| M1 | — | pendiente | | | | | |
| M2 | — | pendiente | | | | | |
| M3 | M3 | ✅ 5/5 | 16.7 | 21451 | 3 | respuesta_final |  |
| M3 | M3.a | ✅ 5/5 | 20.1 | 35045 | 6 | respuesta_final |  |
| M3 | M3.b | ✅ 5/5 | 18.7 | 33771 | 6 | respuesta_final |  |
| M3c | M3c | ✅ 5/5 | 16.6 | 21261 | 3 | respuesta_final |  |
| M4 | — | pendiente | | | | | |
| E2.1 | — | pendiente | | | | | |
| E2.2 | — | pendiente | | | | | |
| E2.3 | — | pendiente | | | | | |
| E2.4 | — | pendiente | | | | | |
| E2.5 | E2.5 | ❌ 3/4 | 10.7 | 12768 | 2 | respuesta_final | contiene '179728' |
| E2.6 | — | pendiente | | | | | |
| E2.7 | — | pendiente | | | | | |
| E2.8 | — | pendiente | | | | | |
| S | — | pendiente | | | | | |
| P1 | — | pendiente | | | | | |
| P2 | P2.a | ✅ 5/5 | 19.4 | 28860 | 4 | respuesta_final |  |
| P2 | P2.b | ❌ 2/4 | 11.1 | 19103 | 6 | respuesta_final | contiene 'Electro'; contiene '143980' |
