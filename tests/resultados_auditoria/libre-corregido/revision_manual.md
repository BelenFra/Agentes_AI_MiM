# Revisión manual · `libre-corregido` (2026-12-08)

Diseño: supervisor libre (diseño actual) **con todos los defectos encontrados corregidos** (commit
75faadc): SQL armado por código, legales de WhatsApp leídos por el LLM y verificados por código,
orden de guardar buscada en el mensaje, pistas de corrección, pregunta original en Supply.
Es la línea base para comparar con el diseño nuevo. gpt-oss-120b.

Chequeos automáticos: **20/22 turnos**, 93/96 chequeos, 230 s, 356.367 tokens (base: 16/22, 218 s, 330.088).
Revisión: cada respuesta comparada con la salida del especialista (`delegacion_salida`).

## Comparación con la base (`base-supervisor-libre`, sin arreglos)

| Turno | Base | Ahora |
|---|---|---|
| E2.5 | ❌ "No pude verificar con SQL" | ✅ Electro 179.728, AMBA |
| P2.b | ❌ mismo error de SQL | ✅ Electro 143.980 (frágil: ver abajo) |
| S2 | ❌ pidió aclarar en vez de simular | ✅ simuló; Electro −17,5 %, Aires −1,4 %, aviso de extrapolación |
| M3.a | ❌ bases.com no llegaba; afirmación falsa | ✅ Sofia, link1.com, bases.com; queda [DD/MM] (correcto: la vigencia llega en M3.b) |
| M3.b | ❌ marcadores, no guardó, afirmación falsa | ✅ pieza completa con la vigencia escrita con palabras, guardada 1 vez |
| E2.2 | ⚠️ el supervisor reescribió "4 días al mes" | ✅ copia fiel de RRHH |
| M3c | ⚠️ "Válido ." suelto | ✅ sin línea rota (ver observación de copy) |
| M4 | ✅ | ❌ límite de rondas |
| E2.7 | ❌ | ❌ igual que la base |

## Fallas que quedan

| Turno | Qué pasó | Capa |
|---|---|---|
| M4 | Marketing devolvió un push con "inverter" (no confirmado) y 121 caracteres (máx. 90); el revisor no lo corrigió. El supervisor intentó arreglarlo él mismo con `cambios` citando la pieza; los controles lo rechazaron hasta agotar las 6 rondas y mostró la pieza dos veces. En la base este turno salió bien: es variación del copy. | Especialista (Marketing) + Supervisor |
| E2.7 | Supply dio 156 unidades con Mendoza, el clima del MCP (24,26 °C, 1,3 mm) y el supuesto del cobre. El supervisor lo resumió en una oración y borró la ciudad, el clima y el supuesto. Igual que en la base. | Supervisor |
| M2.a | Marketing respondió bien ("no hay un correo confirmado; hay que confirmarlo con Marketing"). El supervisor agregó un "formulario de contacto" con un botón "Contactar" y un "correo genérico" que no figuran en ninguna fuente, y ofrece "solicitar la confirmación al equipo", algo que no puede hacer. Igual que en la base, con un invento más. | Supervisor |
| E2.1 | El post es el de Marketing, pero el supervisor agregó al final "¡Contá a tus clientes Premium lo que les espera…!", que no es parte de la pieza y le habla al cliente como si fuera el equipo. | Supervisor |

## Observaciones menores

- **Tuteo** en el texto que rodea las piezas ("Aquí tienes", "avísame") en M1, E2.1, E2.2, M3c. Igual que la base.
- **M3c:** Marketing escribió "20 % de ahorro" sin la palabra "descuento" y quedó pendiente "omite la
  promoción solicitada". El control tiene razón en pedir el término del pedido; es calidad del copy.
- **P2.b pasa de forma frágil:** el supervisor no usa `tarea_id` aunque la pista se lo indica; delega
  "y lso del 2026?" como tarea nueva y Supply responde con una tabla que el supervisor suma él mismo
  (la cifra salió bien, pero no la verificó SQL).

## Conteo

- Automático: 20/22.
- Con revisión manual: **18/22 turnos correctos** (fallan M4, E2.7, M2.a, E2.1), más tuteo en 4.
- Por capa: 3 solo supervisor (E2.7, M2.a, E2.1), 1 mixto (M4). Ninguna falla es solo de un especialista.
