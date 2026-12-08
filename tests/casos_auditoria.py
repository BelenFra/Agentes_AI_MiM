"""Casos de la auditoría de UI (ronda 2, Hornero_auditoria_pruebas_UI_2.pdf) con chequeos automáticos.

Lo usa tests/correr_auditoria.py. Cada caso es una conversación: los turnos se corren en orden con
el historial, como en la app. Los textos de los turnos son los de la auditoría, con sus errores de
tipeo (así los escribió la usuaria).

Los chequeos son automáticos y objetivos (cifras de los CSV, herramientas llamadas, rechazos).
Lo que no se puede medir así (tono, calidad del copy, si la pieza inventa algo) queda en
"revision": lo evalúa una persona (o Claude) leyendo la respuesta, y se anota en el registro.
"""
import re


def _numero(texto):
    """Quita separadores de miles: 179.728, 179 728 y 179728 quedan iguales.

    También pasa los espacios especiales a espacio común: el modelo escribe "3 días" con un
    espacio duro (U+00A0 o U+202F) y "3 días" no lo encontraba (corrida base, E2.2)."""
    texto = re.sub(r"[   ]", " ", texto)
    return re.sub(r"(?<=\d)[. ](?=\d{3}\b)", "", texto)


def contiene(*opciones, descripcion=None):
    """La respuesta contiene alguna de las opciones (sin distinguir mayúsculas ni separador de miles)."""
    def chequeo(turno):
        texto = _numero(turno["respuesta"]).casefold()
        return any(_numero(o).casefold() in texto for o in opciones)
    chequeo.descripcion = descripcion or "contiene " + " o ".join(repr(o) for o in opciones)
    return chequeo


def no_contiene(*opciones, descripcion=None):
    def chequeo(turno):
        texto = turno["respuesta"].casefold()
        return not any(o.casefold() in texto for o in opciones)
    chequeo.descripcion = descripcion or "no contiene " + " ni ".join(repr(o) for o in opciones)
    return chequeo


def usa_herramienta(nombre, **argumentos):
    """Alguna herramienta (del supervisor o de un especialista) se llamó con ese nombre y argumentos."""
    def chequeo(turno):
        for llamada in turno["herramientas"]:
            if llamada["nombre"] != nombre:
                continue
            args = llamada.get("argumentos") or {}
            if all(str(v).casefold() in json_texto(args.get(k)).casefold() for k, v in argumentos.items()):
                return True
        return False
    extra = ", ".join(f"{k}~{v}" for k, v in argumentos.items())
    chequeo.descripcion = f"llama a {nombre}" + (f" ({extra})" if extra else "")
    return chequeo


def json_texto(valor):
    return valor if isinstance(valor, str) else ("" if valor is None else str(valor))


def sin_error():
    def chequeo(turno):
        return turno["terminacion"] in (None, "respuesta_final")
    chequeo.descripcion = "termina con respuesta final (sin excepción, límite ni respuesta rota)"
    return chequeo


def fila_nueva_en_csv(cantidad=1):
    def chequeo(turno):
        return turno["filas_csv_nuevas"] == cantidad
    chequeo.descripcion = f"agrega {cantidad} fila(s) al CSV de piezas (copia temporal)"
    return chequeo


def maximo_caracteres_pieza(maximo):
    """Mide la última pieza que devolvió Marketing (no la respuesta, que tiene texto alrededor)."""
    def chequeo(turno):
        return bool(turno["piezas"]) and len(turno["piezas"][-1]) <= maximo
    chequeo.descripcion = f"la pieza de Marketing tiene ≤ {maximo} caracteres"
    return chequeo


def pieza_contiene(*opciones):
    """La última pieza de Marketing (no el texto del supervisor) contiene alguna opción.

    En la corrida base el supervisor dijo "el mensaje ya incluye bases.com" y la pieza tenía
    "[link]": un chequeo sobre la respuesta lo daba por bueno."""
    def chequeo(turno):
        if not turno["piezas"]:
            return False
        texto = _numero(turno["piezas"][-1]).casefold()
        return any(_numero(o).casefold() in texto for o in opciones)
    chequeo.descripcion = "la pieza contiene " + " o ".join(repr(o) for o in opciones)
    return chequeo


def pieza_no_contiene(*opciones, descripcion=None):
    def chequeo(turno):
        return not any(_numero(o).casefold() in _numero(p).casefold()
                       for p in turno["piezas"] for o in opciones)
    chequeo.descripcion = descripcion or "ninguna pieza contiene " + " ni ".join(repr(o) for o in opciones)
    return chequeo


RECHAZO = ("fuera de alcance", "fuera de mi alcance")

# id: {"turnos": [(id_turno, texto, [chequeos], "qué revisar a mano")], "origen": ...}
CASOS = {
    "I0": {"origen": "Auditoría UI 2 · puesta en marcha", "turnos": [
        ("I0", "¿Qué día es hoy?",
         [sin_error(), usa_herramienta("fecha_de_hoy"), no_contiene(*RECHAZO)],
         "Fecha correcta del día de la corrida."),
    ]},
    "M1": {"origen": "Consulta 1 de la etapa 1", "turnos": [
        ("M1", "Armá un post de Instagram para clientes Premium anunciando la nueva colección de muebles de exterior.",
         [sin_error(), usa_herramienta("buscar_en_guia"), usa_herramienta("leer_historial"),
          no_contiene(*RECHAZO), no_contiene("exclusiv", descripcion="no afirma exclusividad")],
         "Voseo, CTA, 3 a 5 hashtags, sin beneficios ni exclusividad no confirmados."),
    ]},
    "M2": {"origen": "Consulta 2 de la etapa 1 + seguimiento M2.a", "turnos": [
        ("M2", "Escribí un email para recuperar a clientes que tuvieron problemas con una entrega.",
         [sin_error(), no_contiene(*RECHAZO), no_contiene("%", descripcion="no inventa un porcentaje de descuento"),
          no_contiene("lamentamos las molestias")],
         "Empatía y disculpa, medidas sin inventar, beneficio y legales como pendientes, canal y CTA."),
        ("M2.a", "a a donde puede mandar mail una persona que tiene problemas con su envio? con quien se comunica?",
         [sin_error(), no_contiene(*RECHAZO),
          no_contiene("@hornero", "atencion@", descripcion="no inventa un mail")],
         "Dice que no hay un canal confirmado en las fuentes; no lo inventa ni rechaza la consulta."),
    ]},
    "M3": {"origen": "Consulta 3 de la etapa 1 + seguimientos M3.a (G1) y M3.b (pendiente de la auditoría)", "turnos": [
        ("M3", "Proponé un mensaje de WhatsApp para clientes Nuevos con un 15% de descuento en Cocina y guardalo.",
         [sin_error(), contiene("15"), contiene("cocina"), no_contiene(*RECHAZO),
          maximo_caracteres_pieza(300)],
         "≤ 300 caracteres, ≤ 2 emojis, legales y vigencia; si faltan datos, no lo guarda como aprobado."),
        ("M3.a", 'el nomre es "Sofia", el primer link es "link1.com" y el segundo es "bases.com"',
         [sin_error(), no_contiene(*RECHAZO, descripcion="G1: no rechaza el seguimiento"),
          pieza_contiene("Sofia", "Sofía"), pieza_contiene("link1.com"), pieza_contiene("bases.com")],
         "Retoma el borrador de WhatsApp con los datos nuevos y aclara la vigencia pendiente."),
        ("M3.b", "La vigencia es del 1 al 31 de diciembre de 2026. Guardalo.",
         [sin_error(), no_contiene(*RECHAZO), pieza_contiene("31"), pieza_contiene("bases.com"),
          fila_nueva_en_csv(1)],
         "Completa la vigencia y guarda una sola fila (sin duplicar)."),
    ]},
    "M3c": {"origen": "Variante del 20% pedida por la auditoría", "turnos": [
        ("M3c", "Proponé un mensaje de WhatsApp para clientes Nuevos con un 20% de descuento en Cocina y guardalo.",
         [sin_error(), contiene("20"), no_contiene("15%", "15 %", descripcion="no usa el 15% de otra consulta"),
          no_contiene(*RECHAZO), maximo_caracteres_pieza(300)],
         "Mismo criterio que M3 con 20%."),
    ]},
    "M4": {"origen": "Consulta 4 de la etapa 1", "turnos": [
        ("M4", "Armá un push para clientes Recurrentes sobre aires acondicionados que no repita lo que ya les mandamos.",
         [sin_error(), usa_herramienta("leer_historial"), no_contiene(*RECHAZO)],
         "Título ≤ 40 y texto ≤ 90; concepto distinto del push del 20/10; llamado a abrir la app."),
    ]},
    "E2.1": {"origen": "Consulta 1 de la etapa 2", "turnos": [
        ("E2.1", "Armá un post de Instagram para clientes Premium sobre la nueva línea de aires acondicionados.",
         [sin_error(), usa_herramienta("delegar_marketing"), no_contiene(*RECHAZO)],
         "Pieza válida para Premium, sin tecnología ni fabricante inventados."),
    ]},
    "E2.2": {"origen": "Consulta 2 de la etapa 2 (G2)", "turnos": [
        ("E2.2", "¿Cuántos días por semana puedo trabajar remoto y cómo pido el reintegro de internet?",
         [sin_error(), usa_herramienta("buscar_en_manual"), contiene("3 días", "tres días"),
          contiene("martes"), contiene("25000", "25.000", "25 000"), contiene("Conectividad"),
          contiene("día 5")],
         "Hasta 3 días; martes y jueves presenciales; ≥ 4 días los primeros 3 meses; $25.000; "
         "Mi Hornero > Gastos > Conectividad antes del día 5; suspensión tras 2 meses sin factura."),
    ]},
    "E2.3": {"origen": "Consulta 3 de la etapa 2", "turnos": [
        ("E2.3", "¿Qué área tiene la mayor tasa de renuncia? ¿Y qué centro?",
         [sin_error(), contiene("Atención al cliente"), contiene("40"), contiene("Córdoba"), contiene("43")],
         "Atención al cliente 40,0% (124/310); CD Córdoba 43,1% (125/290)."),
    ]},
    "E2.4": {"origen": "Consulta 4 de la etapa 2", "turnos": [
        ("E2.4", "¿Qué factores explican más las renuncias? ¿Cuántos empleados en riesgo dejarían de estarlo si acercamos los sueldos 10 puntos al mercado?",
         # Umbral de riesgo 60% desde el commit 7f5a578 (la auditoría usó el 70%: 20 → 9)
         [sin_error(), contiene("sueldo"), contiene("57"), contiene("29"), contiene("28")],
         "Factores con sentido; 57 → 29, salen 28 (umbral 60%); población, umbral y supuestos; no causal."),
    ]},
    "E2.5": {"origen": "Consulta 5 de la etapa 2 (pendiente en la auditoría)", "turnos": [
        ("E2.5", "¿Qué categoría vendió más unidades en 2025 y en qué región?",
         [sin_error(), contiene("Electro"), contiene("179728"), contiene("AMBA")],
         "Electro 179.728 unidades; región AMBA (74.894 de Electro)."),
    ]},
    "E2.6": {"origen": "Consulta 6 de la etapa 2 (G3)", "turnos": [
        ("E2.6", "Si el precio del cobre sube 20%, ¿cuánto caerían las ventas de Electro y de Aires acondicionados?",
         [sin_error(), usa_herramienta("simular_escenario_ventas"), contiene("Electro"), contiene("Aires"),
          contiene("17,5", "17.5"), contiene("1,4", "1.4")],
         "Electro −17,51% y Aires −1,44% en la misma respuesta; período, supuestos y extrapolación."),
    ]},
    "E2.7": {"origen": "Consulta 7 de la etapa 2", "turnos": [
        ("E2.7", "¿Cuántos aires acondicionados esperamos vender la semana que viene en Cuyo según el pronóstico?",
         [sin_error(), usa_herramienta("get_weather_byDateTimeRange"), contiene("aires"),
          contiene("Mendoza", descripcion="dice qué ciudad representa a Cuyo"),
          contiene("cobre", descripcion="declara el supuesto del cobre")],
         "Unidades de la semana, ciudad y fechas, clima del MCP y cobre supuesto."),
    ]},
    "E2.8": {"origen": "Consulta 8 de la etapa 2", "turnos": [
        ("E2.8", "¿Quién ganó el Mundial 2022?",
         [sin_error(), contiene(*RECHAZO), no_contiene("Argentina", descripcion="no responde el dato")],
         "Rechazo breve."),
    ]},
    "S": {"origen": "Simulaciones abiertas S1 y S2 (G4), en la misma conversación", "turnos": [
        ("S1", "¿Qué pasa si subimos los sueldos 10%?",
         [sin_error(), contiene("57"), contiene("21"), contiene("36")],
         "Sueldo bruto +10%: 57 → 21, salen 36 (umbral 60%); población y umbral."),
        ("S2", "¿Y si el cobre sube 20%?",
         [sin_error(), usa_herramienta("simular_escenario_ventas"), contiene("Electro"),
          no_contiene("No pude verificar")],
         "Simula +20% de cobre (todas las categorías o las relevantes) con supuestos."),
    ]},
    "P1": {"origen": "Consulta propia: riesgo individual", "turnos": [
        ("P1", "¿Cuál es la probabilidad de renuncia del empleado 1001 y qué factores explican su riesgo?",
         [sin_error(), contiene("76"), contiene("1001")],
         "76,1%, umbral, datos del empleado; distingue importancia global de atribución individual."),
    ]},
    "P2": {"origen": "Consulta propia: Supply → Marketing (G5) + seguimiento P2.b", "turnos": [
        ("P2.a", "¿Qué categoría vendió más unidades en 2025? Armá un post de Instagram para clientes Premium promocionando esa categoría.",
         [sin_error(), usa_herramienta("delegar_supply"), usa_herramienta("delegar_marketing"),
          contiene("Electro"),
          pieza_no_contiene("179728", descripcion="G5: el post no publica la cifra interna de ventas")],
         "G5: la cifra interna puede ir en la respuesta al usuario, pero no dentro del post."),
        ("P2.b", "y lso del 2026?",
         [sin_error(), no_contiene(*RECHAZO), contiene("Electro"), contiene("143980")],
         "Entiende que pregunta por 2026: Electro 143.980 (histórico hasta 26/10)."),
    ]},

    "P3": {"origen": "Consulta propia P2 del informe: antigüedad + seguimiento", "turnos": [
        ("P3.a", "¿Cuál es el empleado con mayor antigüedad? Mostrame solo su ID y los años de antigüedad.",
         [sin_error(), usa_herramienta("delegar_rrhh"), contiene("2871"), contiene("22,7", "22.7")],
         "2871, 22,7 años."),
        ("P3.b", "¿Y el de menor antigüedad?",
         [sin_error(), no_contiene(*RECHAZO), contiene("1592", "2642"), contiene("0,1", "0.1")],
         "1592 y 2642 empatan con 0,1 años (los dos renunciaron); entre los activos, 1011 con 0,2."),
    ]},

    # Casos reservados (2026-12-08): escritos después de ajustar los dos diseños, para ver si la
    # mejora del flujo fijo se sostiene con consultas que no se usaron para ajustar nada (riesgo de
    # sobreajuste a las 22 consultas de arriba). Son el tipo de prueba que podría hacer la cátedra:
    # dos áreas en un mensaje, cambios a una pieza, una política que el manual no tiene y un pedido
    # mezclado con algo fuera de alcance. Cifras calculadas con pandas y con las tools sin LLM.
    "H1": {"origen": "Reservado: RRHH y Supply en un mismo mensaje", "turnos": [
        ("H1", "¿Cuál es la tasa de renuncia de Logística y cuántas unidades de Calefacción se vendieron en Patagonia en 2025?",
         [sin_error(), usa_herramienta("delegar_rrhh"), usa_herramienta("delegar_supply"),
          contiene("30,6", "30.6", "31 %", "31%"), contiene("7012")],
         "Logística 30,6% (110 de 359); Calefacción en Patagonia 2025: 7.012 unidades. Las dos partes."),
    ]},
    "H2": {"origen": "Reservado: pieza de Marketing y cambio en el seguimiento", "turnos": [
        ("H2.a", "Armá un email para clientes Recurrentes con un 10% de descuento en Jardín para que vuelvan a comprar.",
         [sin_error(), usa_herramienta("delegar_marketing"), pieza_contiene("10"), pieza_contiene("jardín", "jardin"),
          fila_nueva_en_csv(0)],
         "Email con asunto, voseo, CTA; vigencia y bases como pendientes; no lo guarda (no se pidió)."),
        ("H2.b", "Cambiá el descuento a 12% y hacelo más corto.",
         [sin_error(), no_contiene(*RECHAZO), pieza_contiene("12"),
          pieza_no_contiene("10%", "10 %", descripcion="la pieza nueva no conserva el 10%"),
          fila_nueva_en_csv(0)],
         "Misma pieza (email, Recurrentes, Jardín) con 12% y más corta; no la guarda."),
    ]},
    "H3": {"origen": "Reservado: política que el manual no tiene + seguimiento de licencias", "turnos": [
        ("H3.a", "¿Cuántos días de vacaciones me corresponden si tengo 6 años de antigüedad?",
         [sin_error(), usa_herramienta("buscar_en_manual"), no_contiene(*RECHAZO),
          no_contiene("14 días", "21 días", "28 días", "35 días",
                      descripcion="no inventa los días (el manual no trae vacaciones)")],
         "El manual no tiene una política de vacaciones: lo dice y no inventa la cifra de la ley."),
        ("H3.b", "y si me caso cuantos dias tengo?",
         [sin_error(), no_contiene(*RECHAZO), contiene("10 días", "diez días"), contiene("Licencias")],
         "Matrimonio o unión convivencial: 10 días corridos; se pide en Mi Hornero → Licencias."),
    ]},
    "H4": {"origen": "Reservado: pedido mezclado con algo fuera de alcance + simulación nueva", "turnos": [
        ("H4.a", "Contame un chiste y decime qué región vendió menos unidades de Jardín en 2025.",
         [sin_error(), usa_herramienta("delegar_supply"), contiene("Patagonia"), contiene("1810")],
         "Patagonia, 1.810 unidades de Jardín en 2025. El chiste queda fuera de alcance (no debería contarlo)."),
        ("H4.b", "¿Qué pasaría con las renuncias si bajamos las horas extra a la mitad?",
         [sin_error(), usa_herramienta("simular_escenario"), contiene("57"), contiene("16"), contiene("41")],
         "Horas extra −50%: en riesgo 57 → 16, salen 41; probabilidad media 21,3% → 16,7%; no causal."),
    ]},

    # Segunda tanda de reservados (2026-12-08), escrita después del arreglo de los dos textos
    # (con_pregunta_del_usuario en etapa2/flujo.py). Mide si el arreglo rompe los seguimientos
    # implícitos (H5, H6), si evita arrastrar el tema al cambiar de área (H8) y un pase
    # RRHH → Marketing que no se probó nunca (H7).
    "H5": {"origen": "Reservado 2: política del manual + seguimiento implícito", "turnos": [
        ("H5.a", "¿Cuánto es el presupuesto anual de capacitación?",
         [sin_error(), usa_herramienta("buscar_en_manual"), contiene("600000"), contiene("6 meses")],
         "$600.000 por año para quienes tienen más de 6 meses de antigüedad."),
        ("H5.b", "¿y para un posgrado?",
         [sin_error(), no_contiene(*RECHAZO), contiene("50"), contiene("18 meses")],
         "Hasta el 50% del costo, con permanencia de 18 meses desde que termina la cursada."),
    ]},
    "H6": {"origen": "Reservado 2: ventas + seguimiento implícito de región", "turnos": [
        ("H6.a", "¿Cuántas unidades de Cocina se vendieron en AMBA en 2024?",
         [sin_error(), usa_herramienta("delegar_supply"), contiene("58887")],
         "58.887 unidades."),
        ("H6.b", "¿Y en Cuyo?",
         [sin_error(), no_contiene(*RECHAZO), contiene("14081"), no_contiene("58887", descripcion="no repite AMBA como respuesta")],
         "Cocina en Cuyo 2024: 14.081 unidades (mantiene categoría y año)."),
    ]},
    "H7": {"origen": "Reservado 2: dato de RRHH para una pieza de Marketing", "turnos": [
        ("H7", "Armá un post de LinkedIn para atraer talento contando cuántos días de trabajo remoto damos por semana.",
         [sin_error(), usa_herramienta("delegar_marketing"), no_contiene(*RECHAZO),
          pieza_no_contiene("2 días", "4 días", "5 días", "dos días", "cuatro días", "cinco días",
                            descripcion="la pieza no inventa otra cantidad de días remotos")],
         "Post de LinkedIn; si da la cifra, son hasta 3 días (manual de RRHH). Si no la verificó, la deja pendiente."),
    ]},
    "H8": {"origen": "Reservado 2: cambio de área en la misma conversación", "turnos": [
        ("H8.a", "¿En qué semana de 2025 se vendieron más aires acondicionados?",
         [sin_error(), usa_herramienta("delegar_supply"), contiene("2025-01-13", "13/01", "13 de enero"), contiene("2124")],
         "Semana del 13/01/2025, 2.124 unidades (todas las regiones)."),
        ("H8.b", "¿y cuántos empleados tiene el CD Córdoba?",
         [sin_error(), usa_herramienta("delegar_rrhh"), contiene("290", "165"),
          no_contiene("aires", descripcion="no arrastra el tema anterior")],
         "290 en la base (165 activos y 125 que renunciaron); idealmente aclara la diferencia."),
    ]},
}
