# Revisión manual · `especialistas-v1` (2026-12-08)

Corrida parcial para medir los dos arreglos de especialistas antes de rediseñar el supervisor.
Mismo diseño del supervisor que `base-supervisor-libre`. Casos: M3 (M3, M3.a, M3.b), M3c, E2.5, P2.

## Arreglos de especialistas: funcionan

| Turno | Base | Ahora |
|---|---|---|
| E2.5 | Cifra correcta pero "No pude verificar la consulta histórica con SQL" (el modelo escribió `**SQL**`) | ✅ Electro 179.728 y AMBA, sin aviso falso |
| M3.b | `Válido hasta [DD/MM]` aunque el usuario escribió "del 1 al 31 de diciembre de 2026" | `Válido del 1 al 31 de diciembre de 2026` (el paso "Legales" del detalle muestra la vigencia leída y verificada) |
| M3c | "Válido ." suelto antes de la línea de legales | ✅ una sola línea de legales |
| P2.a | — | ✅ igual que en la base |

## Lo que sigue fallando: todo es del supervisor

- **M3.a** (límite de 6 rondas): el supervisor manda `cambios` con citas que no son del mensaje
  (citó la pieza en vez del mensaje del usuario) y el control las rechaza; vuelve a probar hasta
  agotar las rondas. La pieza no cambia: sigue `{nombre}`, `[link]`.
- **M3.b** (límite de 6 rondas): como M3.a no se registró, "bases.com" nunca entró a la tarea. El
  supervisor intenta meter los datos de M3.a con citas mal copiadas ("el nombre es" en vez de
  "el nomre es"), se rechazan; la única delegación aceptada lleva solo la vigencia y
  `guardar: false`. Marketing hizo bien su parte: leyó la vigencia y dijo "link_bases: no figura"
  porque no estaba en los datos que recibió. No se guardó.
- **P2.b**: el supervisor reescribe "y lso del 2026?" como "¿Qué categoría vendió más unidades en
  2026?" (bien), pero el control de cita literal lo rechaza; termina pidiéndole al usuario "la
  pregunta exacta". Es el caso que resuelve el paso *reformular* del diseño nuevo.

## Conclusión

Los especialistas ya no son la causa de ningún fallo de estos casos. Los 3 turnos que fallan
dependen de que el supervisor pase el contexto con citas y `cambios`: es lo que reemplaza el
rediseño (reformular → enrutar → ejecutar → componer).
