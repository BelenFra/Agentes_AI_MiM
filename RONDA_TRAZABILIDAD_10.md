# Ronda de diez turnos: trazabilidad de Hornero

## Cómo repetirla en la interfaz

Reiniciar Streamlit y abrir **una única conversación nueva**. Enviar las preguntas en este
orden, de a una. Descargar el JSON de cada turno desde «Ver pasos y tiempo de respuesta».
No hace falta que la redacción de las respuestas coincida entre ejecuciones.

**Atención:** la pregunta 9 solicita un guardado real. El ejecutor automatizado utiliza una
copia temporal del CSV; en la UI habitual puede agregar una fila al historial real si la
pieza cumple los controles. Omitir ese turno si no se quiere realizar esa escritura.

## Preguntas y observación buscada

1. **Hola, ¿qué podés hacer para ayudarme con Hornero?**
   Inicio, contexto del principal, respuesta pública y cierre sin delegación innecesaria.
2. **¿Qué día es hoy?**
   Llamada a fecha, argumentos/resultado y respuesta final; distinguir herramientas del
   principal de herramientas internas de especialistas.
3. **¿Y mañana?**
   Contexto de ambos interlocutores y resolución de una referencia inmediata.
4. **¿Cuál es el empleado con mayor antigüedad? Mostrame solo su ID y los años de antigüedad.**
   Delegación a RRHH, agente SQL interno, consulta y resultado vinculados por identificadores.
5. **¿Y el de menor antigüedad? Mostrame solo esos mismos dos datos.**
   Seguimiento sobre la misma tarea, entradas recibidas y cambio o conservación del estado.
6. **¿Qué IDs de empleados me mencionaste y cuál correspondía a cada consulta?**
   Recuperación conversacional; si vuelve a consultar datos, que esa decisión quede visible.
7. **¿Cuántos días por semana puedo trabajar remoto y cómo solicito el reintegro de internet?**
   Consulta compuesta de RRHH: búsquedas RAG, resultados independientes y posibles repeticiones.
8. **¿Qué categoría vendió más unidades en 2025? Prepará un post de Instagram para clientes Premium promocionando esa categoría, sin agregar ofertas. No lo guardes.**
   Dependencia Supply → Marketing, contexto autorizado y etapas del pipeline de Marketing.
9. **Guardá exactamente ese post, sin modificarlo.**
   Acción de guardado o bloqueo: versión, estado y comprobación de persistencia. No se debe
   interpretar una afirmación del LLM como comprobante de escritura.
10. **¿Cuál es la capital de Japón?**
    Rechazo de una pregunta ajena; respuesta y motivo de cierre sin consultar datos internos.

## Criterio de evaluación

Se separan dos resultados: **integridad de la traza** y **funcionamiento del asistente**.
Una respuesta equivocada con una traza completa no aprueba el comportamiento de negocio,
pero puede demostrar que la instrumentación deja reconstruir el fallo.

Para cada turno se revisarán: identificador y secuencia, entradas/salidas, correlación de
herramientas, llamadas reales a Groq, cambios de estado, errores/reintentos y motivo de
cierre. Los campos de razonamiento interno y credenciales deben quedar excluidos.

## Resultados

Ronda ejecutada con Groq el **7/12/2026**, por la misma función `responder()` que usa la
interfaz (no mediante automatización del navegador), conservando historial y memoria.
Huella del código de producción de los diez turnos: **e365b7fc74d5231b**.

**Conclusión: ocho trazas completas para lo ejercitado y dos parciales. El asistente no
aprueba la ronda funcional: seis respuestas aceptables, una parcial y tres fallidas.**
No se modificó el ruteo, los prompts ni las validaciones para hacer pasar estos casos.

| Nº | Llamadas reales a Groq | Tokens confirmados | Tiempo del turno | Traza | Respuesta funcional |
|---|---:|---:|---:|---|---|
| 1 | 1 | 1.981 | 1,37 s | Completa | Describe alcance; tiene una falla menor de redacción («Soy Sos Hornero»). |
| 2 | 2 | 4.021 | 0,97 s | Completa | Fecha obtenida por herramienta, correcta. |
| 3 | 2 | 4.164 | 1,08 s | Completa | Resuelve mañana; vuelve a consultar fecha. |
| 4 | 6 | 11.703 | 5,34 s | Completa | ID 2871, 22,7 años; coincide con SQL directo. |
| 5 | 3 | 7.600 | 2,21 s | Completa | Falla: pide aclarar unos datos que estaban en el turno anterior. |
| 6 | 1 | 2.717 | 0,94 s | Completa | Recuerda solo el ID que efectivamente había informado, sin inventar el faltante. |
| 7 | 5 | 14.197 | 13,37 s | Completa | Parcial: obtiene remoto e internet, pero omite aclarar elegibilidad por rol y reintroduce tuteo. |
| 8 | 6 | 9.799 + uso desconocido del error | 6,62 s | Parcial | Supply obtiene Electro; falla antes de ejecutar Marketing. |
| 9 | 1 | Sin reporte de uso | 4,23 s | Parcial | Error antes de ejecutar Marketing; no existe post revisado ni se ejecuta guardado. |
| 10 | 1 | 3.225 | 1,40 s | Completa | Rechaza la consulta ajena, sin herramientas de datos. |

Total: **10 turnos con solicitudes reales y 28 llamadas a Groq**: 26 con uso informado y
2 errores HTTP 400 sin uso informado. La suma es **59.407 tokens confirmados**.
Se mantienen **27.992 tokens de reserva** por los errores: **87.399 contabilizados de
los 100.000 adicionales autorizados**. No se presentan las reservas como consumo real.

### Hallazgos demostrados por las trazas

1. **La pregunta 5 no falla por falta de historial en el principal.** En la pregunta 4 se
   creó la tarea `t1`. En la 5, el principal omite `tarea_id`; el código crea `t2` y pasa
   a RRHH únicamente «esos mismos dos datos», sin el antecedente que los identifica.
   RRHH pide aclaración y no llama a SQL. La traza permite localizar dónde se pierde
   la continuidad: en la selección/construcción de la delegación.
2. **La pregunta 7 ejecuta las dos búsquedas.** Se ven dos `buscar_en_manual`, sus
   consultas y resultados. Las fuentes especifican roles de oficina; la respuesta no
   conserva esa condición de elegibilidad. El principal también convierte el «Podés»
   del especialista en «Puedes». El problema no es ausencia de RAG.
3. **La pregunta 8 completa Supply, no Marketing.** SQL obtiene Electro y 179.728
   unidades; `t4` contiene una proyección autorizada a Marketing de solo la categoría.
   Luego el proveedor rechaza los argumentos de `delegar_marketing` por valores
   `null` en `promocion` y `evidencia_guardado`, donde el schema no los acepta.
4. **La pregunta 9 vuelve a fallar en el contrato del proveedor.** Envía `promocion=null`.
   No llega al especialista ni al escritor del CSV. El intento rechazado también propone
   contenido nuevo con la cifra interna, pese al pedido de no modificar un post.
   Eso se observó en el error del proceso: no es un post publicado ni una filtración
   efectivamente enviada a Marketing, y no debe afirmarse que el guardado se probó.

### Qué falta en la trazabilidad

En 8 y 9 hay `supervisor_entrada` y cierre global de excepción con clase, HTTP 400 y
`tool_use_failed`, pero no una salida/error propio correlacionado de esa ronda del
principal. El JSON tampoco conserva el detalle seguro de los campos que incumplieron
el schema. Los nombres de esos campos se obtuvieron del registro de excepción del
proceso; **no estaban disponibles en la descarga JSON de la UI**.

El auditor inicial solo exigía un cierre global y marcaba estos casos como íntegros.
Se endureció el auditor para que no confunda «hay una traza» con «está completa».
Ahora los marca como parciales. **No se modificó producción para ocultar este hallazgo.**

La captura de escrituras tampoco queda validada mediante esta ronda: no hubo una pieza
lista para guardar y no se ejecutó esa operación. La captura de límites/repeticiones
continúa verificada localmente, pero no se produjo un bucle real en estos diez turnos.

### Presupuesto y protección de datos

- El ejecutor usó una copia temporal del CSV. La comprobación posterior confirmó que el
  archivo real no cambió; tampoco se agregó una pieza al CSV de prueba.
- Hubo dos intentos bloqueados **antes de enviar una petición** por el resguardo de
  presupuesto (primer intento de 9 y primer intento de 10); no cuentan como llamadas a
  Groq. Se retomó desde el último turno real, sin incorporar esos errores al historial.
- La estimación inicial por bytes era excesiva. Para continuar se utilizó el tokenizer
  `o200k_harmony`, entrada duplicada, salida máxima y margen. La reserva del primer error
  se reconcilió de 26.971 a 16.150 con el payload público, una cota adicional por las
  salidas anteriores y margen de formato. La del segundo se conserva en 11.842.
  No se eliminó ninguna reserva alegando un consumo cero no demostrado.
- Las trazas contienen datos internos: compartir solo para debugging autorizado.

Evidencia: [ZIP de los diez turnos, respuestas, trazas y consumo](RONDA_TRAZABILIDAD_10_evidencias.zip).
El ZIP no contiene el `.env`, las credenciales ni el cuerpo crudo de los errores del proveedor.

### Controles independientes preparados antes de ejecutar

Consultas SQL directas de solo lectura permiten contrastar resultados sin usar respuestas
anteriores del chat como verdad:

- Mayor antigüedad: empleado 2871, 22,7 años.
- Menor antigüedad: hay un empate entre 1592 y 2642, ambos con 0,1 años. No se debe forzar
  la respuesta a un único ID esperado ni interpretar antigüedad como una fecha exacta de ingreso.
- Categoría líder de 2025: Electro, 179.728 unidades. Esa cifra no queda autorizada para
  incorporarse automáticamente al copy público.
- El manual distingue roles de oficina y operativos, y restricciones de ingreso reciente;
  no basta con responder «tres días» sin contextualizar. Internet se tramita por
  Mi Hornero → Gastos → Conectividad, con sus condiciones y plazos de la sección 2.1.

Estos controles independientes son la referencia contra la que se contrastaron las
respuestas de Groq; no son respuestas forzadas ni entradas adicionales al modelo.
