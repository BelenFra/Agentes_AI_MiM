# Revisión manual · `flujo-v2` y `reservados2-libre` (2026-12-08)

**Qué cambió en el flujo.** RRHH y Supply ahora reciben **el mensaje del usuario tal cual** junto
con el pedido reformulado, marcado como ayuda (`con_pregunta_del_usuario` en `etapa2/flujo.py`).
Además, el prompt de reformulación pide no arrastrar el tema anterior. Marketing no cambió.

**Qué se corrió.**
- `flujo-v2`: los casos reservados H1 a H4 (ya vistos, porque el arreglo salió de ahí) y H5 a H8
  (nuevos, escritos después del arreglo). También P2 y S, cuyos seguimientos dependen de la
  reformulación.
- `reservados2-libre`: H5 a H8 con el supervisor libre, sin cambios de código.

Las cifras esperadas se calcularon antes con pandas. Modelo: gpt-oss-120b.

## Casos nuevos (H5 a H8): libre contra flujo

| Turno | Qué prueba | Libre | Flujo |
|---|---|---|---|
| H5.a | Presupuesto de capacitación | ✅ $600.000, más de 6 meses | ✅ |
| H5.b | "¿y para un posgrado?" (implícito) | ✅ 50 %, 18 meses (repite lo de H5.a) | ✅ 50 %, 18 meses |
| H6.a | Cocina en AMBA 2024 | ✅ 58.887 | ✅ 58.887 |
| H6.b | "¿Y en Cuyo?" (implícito) | ✅ 14.081 (4 rondas: le rechazaron 2 delegaciones) | ✅ 14.081 |
| H7 | Post de LinkedIn con los días de remoto | ❌ no consulta a RRHH: deja "[número de días]". Abre con "Aquí tienes el artefacto tal como quedó registrado" (tuteo, jerga, y sugiere que se guardó) y el control lo tiene que aclarar | ❌ no consulta a RRHH: deja "[número de días]" |
| H8.a | Mejor semana de aires 2025 | ✅ 13/01, 2.124 | ✅ 13/01, 2.124 |
| H8.b | "¿y cuántos empleados tiene el CD Córdoba?" (cambio de área) | ✅ 290 | ✅ 290 |

Los dos diseños dan 290 sin aclarar que incluye a quienes renunciaron (165 activos). La pregunta
es ambigua y la respuesta es la de la base; se anota, pero no cuenta como falla.

**H5 a H8: libre 6/7, flujo 6/7.** La falla es la misma en los dos (H7). Tokens: libre 96.938,
flujo 60.767 (−37 %).

## Casos que dependen de la reformulación (flujo con el arreglo)

| Turno | flujo-v1 / reservados-flujo | flujo-v2 |
|---|---|---|
| H3.b | ❌ respondió sobre vacaciones | ✅ El reformulador **volvió a** escribir "días de vacaciones… que se casa". RRHH vio el mensaje tal cual y respondió primero la licencia por matrimonio (10 días corridos); después agregó un párrafo correcto sobre vacaciones que sobra. El arreglo funcionó como red de seguridad por código, no porque el reformulador mejorara. |
| H1 | ✅ | ✅ RRHH recibió la pregunta entera, con la parte de ventas, y respondió solo la suya |
| H5.b, H6.b, S2 | — / ✅ | ✅ los seguimientos implícitos siguen funcionando |
| P2.b | ✅ | ❌ El reformulador agregó **una tarea de Marketing que nadie pidió** (otro post de Electro) y le pidió a Supply un desglose por región. Va contra la regla "pedí solo lo que el usuario pide en ESTE mensaje". No viene del arreglo: esa parte del plan no cambió; es variación del LLM que planifica. |
| H4.a | ❌ el chiste lo escribía el conector | ❌ Ahora el chiste lo escribe **Supply**, porque ve el mensaje tal cual. El plan lo excluyó bien. Es un efecto secundario del arreglo: el mensaje literal le muestra al especialista también la parte fuera de alcance. Queda como limitación documentada. |
| H2.b | ✅ | ❌ Marketing dejó "10%" en el asunto ("Reactiva Jardín 10%") con el cuerpo en 12 %. Es del especialista: Marketing no cambió y en reservados-flujo salió bien. |

## Conteo

- `flujo-v2`: 17/18 automático, **14/18 con revisión manual**. Fallan:
  - H7 (falta el pase de RRHH a Marketing).
  - H4.a (fuera de alcance mezclado, limitación).
  - P2.b (el planificador agregó una tarea).
  - H2.b (Marketing).
- Casos reservados nuevos (H5 a H8): **empate 6/7**, con la misma falla en los dos.
- Todo lo reservado (H1 a H8, 15 turnos), atribuyendo cada falla a su capa:

  | Capa | Libre | Flujo |
  |---|---|---|
  | Supervisor | 2: H4.a, H7 | 2: H4.a, H7 |
  | Especialista | 0 | 1: H2.b, Marketing |

## Qué concluyo

1. **En consultas que no se usaron para ajustar, los dos diseños aciertan lo mismo.** La ventaja del
   flujo en las 22 originales era en buena parte ajuste.
2. **Lo que el flujo sí mantiene en todo lo medido:**
   - Voseo siempre y nada de jerga interna.
   - Las salidas de los especialistas sin reescribir.
   - 2 llamadas al LLM fijas por turno (el libre usó hasta 4 rondas en estos casos).
   - Entre 25 % y 37 % menos tokens.
3. **Lo que no resuelve ninguno de los dos:**
   - Un mensaje que mezcla algo de Hornero con algo fuera de alcance.
   - Una pieza que necesita un dato de RRHH (H7). El flujo solo tiene el pase Supply → Marketing
     (`usa_categoria_de_supply`), y el libre podría delegar a RRHH primero, pero no lo hizo.
4. **El riesgo propio del flujo** es el planificador: en una sola llamada decide todo. Cuando se
   equivoca, como en P2.b con una tarea de más, no hay segunda vuelta que lo corrija. El arreglo
   de los dos textos protege lo que reciben RRHH y Supply, pero no la lista de tareas.
