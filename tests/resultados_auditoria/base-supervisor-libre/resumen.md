# Auditoría UI · corrida `base-supervisor-libre`

- Fecha: 2026-12-08 10:23 · modelo: openai/gpt-oss-120b · código: a797f33 + cambios sin commitear
- Turnos que pasan todos los chequeos: **16/22** · chequeos: 83/96
- Tiempo total: 218 s · tokens: 330.088

Los chequeos son automáticos. La columna 'revision_manual' de cada JSON dice qué evaluar a mano.

| Caso | Turno | Chequeos | s | Tokens | Rondas sup. | Terminación | Fallan |
|---|---|---|---|---|---|---|---|
| I0 | I0 | ✅ 3/3 | 1.7 | 4080 | 2 | respuesta_final |  |
| M1 | M1 | ✅ 5/5 | 11.5 | 14847 | 2 | respuesta_final |  |
| M2 | M2 | ✅ 4/4 | 13.2 | 17490 | 2 | respuesta_final |  |
| M2 | M2.a | ✅ 3/3 | 6.1 | 7232 | 2 | respuesta_final |  |
| M3 | M3 | ✅ 5/5 | 17.4 | 24910 | 4 | respuesta_final |  |
| M3 | M3.a | ❌ 4/5 | 14.5 | 24544 | 3 | respuesta_final | la pieza contiene 'bases.com' |
| M3 | M3.b | ❌ 2/5 | 20.0 | 30954 | 4 | respuesta_final | la pieza contiene '31'; la pieza contiene 'bases.com'; agrega 1 fila(s) al CSV de piezas (copia temporal) |
| M3c | M3c | ✅ 5/5 | 15.8 | 24757 | 4 | respuesta_final |  |
| M4 | M4 | ✅ 3/3 | 10.3 | 18553 | 2 | respuesta_final |  |
| E2.1 | E2.1 | ✅ 3/3 | 13.4 | 17734 | 2 | respuesta_final |  |
| E2.2 | E2.2 | ✅ 7/7 | 5.8 | 12576 | 2 | respuesta_final |  |
| E2.3 | E2.3 | ✅ 5/5 | 7.6 | 13664 | 2 | respuesta_final |  |
| E2.4 | E2.4 | ✅ 5/5 | 8.6 | 13848 | 2 | respuesta_final |  |
| E2.5 | E2.5 | ❌ 1/4 | 11.3 | 17133 | 4 | respuesta_final | contiene 'Electro'; contiene '179728'; contiene 'AMBA' |
| E2.6 | E2.6 | ✅ 6/6 | 8.4 | 10336 | 2 | respuesta_final |  |
| E2.7 | E2.7 | ❌ 3/5 | 8.4 | 7875 | 2 | respuesta_final | dice qué ciudad representa a Cuyo; declara el supuesto del cobre |
| E2.8 | E2.8 | ✅ 3/3 | 1.1 | 2110 | 1 | respuesta_final |  |
| S | S1 | ✅ 4/4 | 4.0 | 9682 | 2 | respuesta_final |  |
| S | S2 | ❌ 2/4 | 1.7 | 2666 | 1 | respuesta_final | llama a simular_escenario_ventas; contiene 'Electro' |
| P1 | P1 | ✅ 3/3 | 5.1 | 9546 | 2 | respuesta_final |  |
| P2 | P2.a | ✅ 5/5 | 19.9 | 29526 | 4 | respuesta_final |  |
| P2 | P2.b | ❌ 2/4 | 12.2 | 16025 | 3 | respuesta_final | contiene 'Electro'; contiene '143980' |
