# Registro de corridas de la auditoría de UI

Cada corrida: `python -m tests.correr_auditoria ETIQUETA`. Detalle en la carpeta de cada etiqueta.

| Fecha | Etiqueta | Modelo | Código | Turnos OK | Chequeos OK | Tiempo (s) | Tokens | Notas |
|---|---|---|---|---|---|---|---|---|
| 2026-12-08 10:23 | base-supervisor-libre | openai/gpt-oss-120b | a797f33 + cambios sin commitear | 16/22 | 83/96 | 218 | 330088 | Línea base, diseño actual (supervisor libre). 10 problemas en la revisión manual: 8 nacen en el supervisor o pasan por él, 2 son de especialistas (Supply `SQL:`, legales de Marketing). Ver `revision_manual.md`. |
| 2026-12-08 11:21 | especialistas-v1 | openai/gpt-oss-120b | a797f33 + cambios sin commitear | 4/7 | 24/33 | 101 | 171627 | Solo los casos de los 2 arreglos de especialistas (SQL armado por código; legales leídos por el LLM y verificados por código). Funcionan: E2.5 pasa (antes "no pude verificar"), M3.b arma "Válido del 1 al 31 de diciembre de 2026", M3c sin "Válido ." suelto. Los 3 turnos que fallan son del supervisor: M3.a y M3.b agotan las 6 rondas por citas rechazadas (bases.com nunca llegó a la tarea), P2.b reescribe "y lso del 2026?" y el control de cita lo rechaza. Ver `revision_manual.md`. |
