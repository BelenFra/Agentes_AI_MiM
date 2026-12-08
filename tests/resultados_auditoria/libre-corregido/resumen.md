# Auditoría UI · corrida `libre-corregido`

- Fecha: 2026-12-08 11:54 · modelo: openai/gpt-oss-120b · código: 75faadc
- Turnos que pasan todos los chequeos: **20/22** · chequeos: 93/96
- Tiempo total: 230 s · tokens: 356.367

Los chequeos son automáticos. La columna 'revision_manual' de cada JSON dice qué evaluar a mano.

| Caso | Turno | Chequeos | s | Tokens | Rondas sup. | Terminación | Fallan |
|---|---|---|---|---|---|---|---|
| I0 | I0 | ✅ 3/3 | 1.9 | 4080 | 2 | respuesta_final |  |
| M1 | M1 | ✅ 5/5 | 14.9 | 17347 | 2 | respuesta_final |  |
| M2 | M2 | ✅ 4/4 | 13.4 | 22209 | 4 | respuesta_final |  |
| M2 | M2.a | ✅ 3/3 | 8.5 | 14490 | 3 | respuesta_final |  |
| M3 | M3 | ✅ 5/5 | 15.4 | 21755 | 3 | respuesta_final |  |
| M3 | M3.a | ✅ 5/5 | 15.2 | 27721 | 4 | respuesta_final |  |
| M3 | M3.b | ✅ 5/5 | 16.4 | 22259 | 3 | respuesta_final |  |
| M3c | M3c | ✅ 5/5 | 15.1 | 23509 | 4 | respuesta_final |  |
| M4 | M4 | ❌ 2/3 | 23.9 | 33699 | 6 | limite_rondas | termina con respuesta final (sin excepción, límite ni respuesta rota) |
| E2.1 | E2.1 | ✅ 3/3 | 13.2 | 17947 | 2 | respuesta_final |  |
| E2.2 | E2.2 | ✅ 7/7 | 6.2 | 12490 | 2 | respuesta_final |  |
| E2.3 | E2.3 | ✅ 5/5 | 6.3 | 16705 | 2 | respuesta_final |  |
| E2.4 | E2.4 | ✅ 5/5 | 7.3 | 13870 | 2 | respuesta_final |  |
| E2.5 | E2.5 | ✅ 4/4 | 6.3 | 11957 | 2 | respuesta_final |  |
| E2.6 | E2.6 | ✅ 6/6 | 4.7 | 10356 | 2 | respuesta_final |  |
| E2.7 | E2.7 | ❌ 3/5 | 9.9 | 7859 | 2 | respuesta_final | dice qué ciudad representa a Cuyo; declara el supuesto del cobre |
| E2.8 | E2.8 | ✅ 3/3 | 0.8 | 2108 | 1 | respuesta_final |  |
| S | S1 | ✅ 4/4 | 4.2 | 9771 | 2 | respuesta_final |  |
| S | S2 | ✅ 4/4 | 7.9 | 9694 | 2 | respuesta_final |  |
| P1 | P1 | ✅ 3/3 | 6.2 | 9487 | 2 | respuesta_final |  |
| P2 | P2.a | ✅ 5/5 | 16.3 | 26617 | 4 | respuesta_final |  |
| P2 | P2.b | ✅ 4/4 | 15.6 | 20437 | 4 | respuesta_final |  |
