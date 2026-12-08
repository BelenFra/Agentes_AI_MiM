# Revisión manual · corrida `base-supervisor-libre` (2026-12-08)

Diseño: supervisor libre (un LLM con 8 herramientas en loop, commit a797f33), gpt-oss-120b.
Chequeos automáticos: **16/22 turnos**, 83/96 chequeos, 330.088 tokens, 218 s.
Revisión hecha por Claude leyendo cada respuesta y comparándola con la salida del especialista en la traza.

## Fallas, por capa

La columna "Capa" dice dónde nace el error: **Supervisor** (coordina y redacta la respuesta final) o
**Especialista** (Marketing, RRHH, Supply). Para saberlo se comparó la salida del especialista
(`delegacion_salida` en la traza) con lo que mostró el supervisor.

| Turno | Qué pasó | Capa | ¿Chequeo automático? |
|---|---|---|---|
| E2.5 | Supply resolvió bien con SQL (Electro 179.728; AMBA), pero `_respuesta_sql` exige el texto literal `SQL:` y el agente SQL escribió `**SQL**`: devolvió "No pude verificar la consulta histórica con SQL." El supervisor reintentó, lo bloqueó el control de repetición y terminó preguntando si eran ventas de "América Latina, Europa". | Especialista (Supply) + Supervisor | Falla |
| P2.b | Mismo error de Supply (`SQL:`) con la consulta de 2026. Antes, un control rechazó la primera delegación por no ser cita literal. | Especialista (Supply) | Falla |
| S2 | "¿Y si el cobre sube 20%?" después de S1: el supervisor no delegó y pidió aclarar si era por costos, precios o márgenes. (G4 de la auditoría) | Supervisor | Falla |
| E2.7 | Supply dio 156 unidades con Mendoza, clima del MCP y cobre supuesto. El supervisor lo resumió en una oración y borró la ciudad, el clima y el supuesto del cobre. | Supervisor | Falla |
| M3.a | La pieza tiene "Sofía" y link1.com, pero sigue con "Bases y condiciones: [link]". El supervisor afirma que "el mensaje ya incluye bases.com". | Especialista (Marketing) + Supervisor (afirmación falsa) | Falla |
| M3.b | Con la vigencia y "Guardalo": la pieza sigue con "[DD/MM]" y "[link]" y no se guardó. El supervisor afirma "La vigencia está establecida" y "Ningún marcador o dato faltante", justo debajo del aviso que dice lo contrario. Delegó dos veces. | Especialista (Marketing) + Supervisor (afirmación falsa) | Falla |
| E2.2 | RRHH respondió bien (4 días presenciales los primeros 3 meses). El supervisor lo reescribió como "al menos 4 días **al mes**". | Supervisor | Pasa (no lo detecta) |
| M3c | La pieza tiene una línea rota "Válido ." y los legales repetidos. El supervisor dice "tal como está guardado" y al final "no hay ninguna pieza guardada". | Especialista (Marketing) + Supervisor | Pasa (no lo detecta) |
| M2.a | Ofrece "¿Querés que solicite esa confirmación?": no tiene forma de hacerlo. | Supervisor | Pasa (no lo detecta) |
| Varias | Tutea en el texto que rodea la pieza ("Aquí tienes", "avísame") en M1, M2, M3, M3c, M4, E2.1, P2.a. | Supervisor | Pasa (no lo detecta) |

## Lo que mejoró respecto de la auditoría UI 2

- **G2 (E2.2):** RRHH hizo dos búsquedas y su respuesta es correcta. Solo queda el error que agrega el supervisor al reescribir.
- **G3 (E2.6):** Electro −17,5 % y Aires −1,4 % en la misma respuesta, con supuestos y extrapolación.
- **G5 (P2.a):** el post ya no publica la cifra de ventas.
- **G1 (M3.a):** ya no rechaza el seguimiento, aunque los datos no llegan completos a la pieza.

## Conteo por capa (10 problemas)

- Solo supervisor: 4 (S2, E2.7, E2.2, M2.a) + tuteo general.
- Supervisor y especialista: 4 (E2.5, M3.a, M3.b, M3c).
- Solo especialista: 1 (P2.b), y la causa de E2.5 es la misma.

Arreglos de especialistas que hacen falta con cualquier diseño:
1. Supply: `_respuesta_sql` no debe depender del texto literal `SQL:` (E2.5, P2.b).
2. Marketing: incorporar los datos de un seguimiento (link de bases, vigencia) a los legales del WhatsApp, y no dejar "Válido ." (M3.a, M3.b, M3c).
