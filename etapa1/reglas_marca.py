"""
reglas_marca.py: reglas fijas de la guía de marca (secciones 2 a 6 de guia_de_marca.pdf).

No son tools: son datos que el código le pasa al redactor y al revisor según el canal.
Por qué están en código y no en el RAG: en el PDF están en tablas y, al extraer el texto,
las columnas se mezclan (por ejemplo, "3 a 5, siempre hasta 3 ... incluye #HorneroEnCasa").
Como son pocas, no cambian y son las que más importan, las copiamos acá a mano.
El RAG (buscar_en_guia) queda para el resto de la guía: tono por segmento, recuperación de
detractores y ejemplos. Si cambia la guía, hay que actualizar este archivo.
"""
import re

REGLAS_POR_CANAL = {
    "Instagram": {"largo": "hasta 2.200 caracteres; ideal 150 a 300",
                  "hashtags": "de 3 a 5, siempre incluye #HorneroEnCasa",
                  "emojis": "hasta 3",
                  "llamado": '"Link en la bio" o "Encontralo en la app"'},
    "Email": {"largo": "asunto de hasta 50 caracteres; cuerpo de hasta 150 palabras",
              "hashtags": "no lleva",
              "emojis": "hasta 1, solo en el asunto",
              "llamado": "un único botón",
              "extra": 'empieza con el saludo personalizado "Hola, {nombre}:"'},
    "WhatsApp": {"largo": "hasta 300 caracteres",
                 "hashtags": "no lleva",
                 "emojis": "hasta 2",
                 "llamado": "un link corto; si hay promoción, es el de las bases y condiciones que "
                            "agrega el código: no sumes otro link ni un marcador de link, salvo que "
                            "el usuario haya dado uno para el llamado",
                 "extra": 'si hay promoción, los legales (vigencia, "No acumulable" y link a "Bases y '
                          'condiciones") los agrega el código en la última línea: no los escribas ni '
                          'los cambies, y dejá el resto del texto lo bastante corto para que entren'},
    "Push": {"largo": "título de hasta 40 caracteres y texto de hasta 90",
             "hashtags": "no lleva",
             "emojis": "hasta 1",
             "llamado": "abre la app"},
    "LinkedIn": {"largo": "hasta 1.300 caracteres",
                 "hashtags": "2 o 3",
                 "emojis": "ninguno",
                 "llamado": "opcional"},
}

REGLAS_GENERALES = """- Voseo rioplatense ("comprá", "elegí", "tenés"); nunca tuteo ("tú", "ti") ni "usted".
- Frases cortas, de menos de 25 palabras. Un solo mensaje principal y un solo llamado a la acción.
- Nunca más de 3 emojis por pieza, ni mayúsculas sostenidas.
- Palabras prohibidas: "el más barato del mercado", "precios imbatibles", "el mejor precio garantizado",
  "barato" (usar "a precio justo" o "accesible"), "gratis" (usar "sin cargo" con legales),
  "100% garantizado", "sin riesgo", diminutivos ("cositas", "precito"), competidores por su nombre.
- Nunca un plazo de entrega concreto ("llega mañana", "entrega en 24 horas", "envío inmediato").
- Legales SOLO si hay promoción:
  · Descuento: "Válido del DD/MM al DD/MM o hasta agotar stock. No acumulable con otras promociones."
  · Cuotas: "Cuotas sin interés con tarjetas de bancos seleccionados. CFTEA 0%."
  · Envío sin cargo: "Envío sin cargo en compras superiores a $X. Consultá zonas.\""""


# Los mismos límites de REGLAS_POR_CANAL, pero como números, para que el código los pueda medir.
# Por qué medir en código: el LLM no cuenta caracteres (ve tokens, no letras). En una prueba, el
# revisor recortó un push "a 90 caracteres" borrando palabras sueltas y la frase quedó rota, y
# afirmó "ningún emoji" en una pieza que tenía uno.
# None = ese límite no aplica al canal.
LIMITES_POR_CANAL = {
    #             caracteres, hashtags (mín, máx), emojis máx
    "Instagram": {"caracteres": 2200, "hashtags": (3, 5), "emojis": 3},
    "Email":     {"asunto": 50, "palabras_cuerpo": 150, "hashtags": (0, 0), "emojis": 1},
    "WhatsApp":  {"caracteres": 300, "hashtags": (0, 0), "emojis": 2},
    "Push":      {"titulo": 40, "texto": 90, "hashtags": (0, 0), "emojis": 1},
    "LinkedIn":  {"caracteres": 1300, "hashtags": (2, 3), "emojis": 0},
}

# Un emoji = un símbolo de los rangos Unicode de emojis, con sus modificadores (tono de piel,
# selector de variación) y las combinaciones unidas con "‍" (por ejemplo, una familia).
_SIMBOLO = r"[\U0001F000-\U0001FAFF☀-➿⌀-⏿⬀-⯿]"
_MODIFICADORES = r"[️\U0001F3FB-\U0001F3FF]*"
EMOJI = re.compile(f"{_SIMBOLO}{_MODIFICADORES}(?:‍{_SIMBOLO}{_MODIFICADORES})*")
HASHTAG = re.compile(r"#\w+")
# Links, dominios y mails escritos en la pieza (http://..., www..., bit.ly/..., hornero.com, x@y.com).
# Ningún pedido trae links ni mails, así que si aparecen son inventados: tienen que ir como
# marcador ([link], [mail de contacto]), que completa el equipo antes de publicar.
# Dominios con más de un punto ("hornero.com.ar/cocina") van enteros: antes se cortaban en
# "hornero.com", que estaba en "hornero.com.ar/bases" del usuario, y un link copiado del historial
# pasaba como confirmado (consulta 3 del 2026-12-08).
DIRECCION = re.compile(r"https?://\S+|www\.\S+|[\w.-]+@[\w-]+(?:\.[\w-]+)+|"
                       r"\b[\w-]+(?:\.[\w-]+)*\.(?:com|ar|ly|net|org|io)\b(?:/[^\s.,;:)]*)?",
                       re.IGNORECASE)


# Teléfonos: un "+" opcional y al menos 8 dígitos, con espacios, guiones, puntos o paréntesis en el
# medio (+54 9 11 1234 5678, 0800-222-3333, (011) 4444-5555). Ningún pedido de la consigna trae
# teléfonos: si aparece uno, es inventado. No toma precios ($25.000) ni fechas (31/12).
TELEFONO = re.compile(r"(?<![\w$.,/])\+?\(?\d(?:[\s().-]{0,2}\d){7,}")


def _solo_digitos(texto: str) -> str:
    return re.sub(r"\D", "", texto)


def telefonos_no_confirmados(pieza: str, confirmados: str) -> list[str]:
    """Teléfonos de la pieza que no figuran (con los mismos dígitos) en el texto confirmado."""
    conocidos = {_solo_digitos(t) for t in TELEFONO.findall(confirmados)}
    return [t.strip() for t in TELEFONO.findall(pieza) if _solo_digitos(t) not in conocidos]


def _largo(texto: str) -> int:
    # Caracteres como los ve una persona: cada emoji cuenta como 1 (en Python, "🌬️" mide 2).
    return len(EMOJI.sub("x", texto.strip()))


def _campo(pieza: str, etiqueta: str) -> str:
    # Devuelve lo que sigue a "Etiqueta:" en la misma línea (acepta **negrita** de markdown).
    encontrado = re.search(rf"^\W*{etiqueta}\W*:\**\s*(.*)$", pieza, re.IGNORECASE | re.MULTILINE)
    return encontrado.group(1).strip(" *") if encontrado else ""


def sin_imagen_sugerida(pieza: str) -> str:
    # La línea "Imagen sugerida: ..." es una ayuda para el equipo: no se publica, no se mide ni se guarda.
    return "\n".join(linea.rstrip() for linea in pieza.strip().splitlines()
                     if not re.match(r"^\W*imagen sugerida", linea, re.IGNORECASE)).strip()


def linea_de_imagen(pieza: str) -> str:
    """La línea "Imagen sugerida: ..." de la pieza, sin adornos de markdown; vacío si no tiene."""
    for linea in pieza.strip().splitlines():
        if re.match(r"^\W*imagen sugerida", linea, re.IGNORECASE):
            texto = re.sub(r"^\W*imagen sugerida\W*:?\**\s*", "", linea.strip(), flags=re.IGNORECASE)
            texto = texto.strip(" *_[]")  # "[imagen de un ambiente ...]" (consulta 4 del 2026-12-08)
            return f"Imagen sugerida: {texto}" if texto else ""
    return ""


def controlar_pieza(pieza: str, canal: str, pedido: str = "") -> tuple[list[str], list[str]]:
    """Mide la pieza con las reglas del canal. No usa el LLM.
    Devuelve (medidas, problemas): todas las medidas, para mostrarlas, y solo lo que no cumple."""
    limites = LIMITES_POR_CANAL.get(canal)
    if limites is None:
        return [], []
    pieza = sin_imagen_sugerida(pieza)
    medidas, problemas = [], []

    def medir(nombre, valor, maximo, unidad):
        medidas.append(f"{nombre}: {valor} {unidad} (máximo {maximo})")
        if valor > maximo:
            problemas.append(f"{nombre} tiene {valor} {unidad} y el máximo es {maximo}: sobran "
                             f"{valor - maximo}. Reescribí la frase completa para que quede más corta "
                             "(no borres palabras sueltas ni dejes frases cortadas).")

    if canal == "Push":
        if not _campo(pieza, "t[ií]tulo") or not _campo(pieza, "texto"):
            problemas.append("El push requiere Título y Texto completos.")
        medir("El título", _largo(_campo(pieza, "t[ií]tulo")), limites["titulo"], "caracteres")
        medir("El texto", _largo(_campo(pieza, "texto")), limites["texto"], "caracteres")
    elif canal == "Email":
        asunto = _campo(pieza, "asunto")
        if not asunto:
            problemas.append("El email requiere un asunto completo.")
        cuerpo = re.sub(r"^.*asunto\W*:.*$", "", pieza, count=1, flags=re.IGNORECASE | re.MULTILINE)
        medir("El asunto", _largo(asunto), limites["asunto"], "caracteres")
        medir("El cuerpo", len(cuerpo.split()), limites["palabras_cuerpo"], "palabras")
        if EMOJI.search(cuerpo):
            problemas.append("El cuerpo del email tiene emojis: solo puede haber uno, en el asunto.")
        if "Hola, {nombre}:" not in cuerpo:
            problemas.append('El cuerpo tiene que empezar con el saludo "Hola, {nombre}:".')
    else:
        medir("La pieza", _largo(pieza), limites["caracteres"], "caracteres")

    emojis = EMOJI.findall(pieza)
    medidas.append(f"Emojis: {len(emojis)} {' '.join(emojis)} (máximo {limites['emojis']})")
    if len(emojis) > limites["emojis"]:
        problemas.append(f"Hay {len(emojis)} emojis ({' '.join(emojis)}) y el máximo es "
                         f"{limites['emojis']}: sacá los que sobran.")

    hashtags = HASHTAG.findall(pieza)
    minimo, maximo = limites["hashtags"]
    medidas.append(f"Hashtags: {len(hashtags)} {' '.join(hashtags)} (entre {minimo} y {maximo})")
    if not minimo <= len(hashtags) <= maximo:
        problemas.append(f"Hay {len(hashtags)} hashtags y tienen que ser entre {minimo} y {maximo}."
                         if maximo else f"Este canal no lleva hashtags: sacá {' '.join(hashtags)}.")
    if canal == "Instagram" and "#HorneroEnCasa" not in hashtags:
        problemas.append("Falta el hashtag obligatorio #HorneroEnCasa.")

    direcciones = DIRECCION.findall(pieza)
    no_confirmadas = [direccion for direccion in direcciones if direccion not in pedido]
    medidas.append(f"Links o mails escritos: {len(direcciones)}; "
                   f"no confirmados: {len(no_confirmadas)} {' '.join(no_confirmadas)}")
    if no_confirmadas:
        problemas.append(f"La pieza tiene links o mails no confirmados "
                         f"({' '.join(no_confirmadas)}): usá solo direcciones provistas "
                         "en el pedido o dejá un marcador para completar.")
    # El modelo escribió "Horhornero" y la pieza se guardó (consulta 3 del 2026-12-08). Se buscan
    # palabras parecidas a la marca, fuera de links y hashtags (#HorneroEnCasa está bien).
    texto_suelto = HASHTAG.sub(" ", DIRECCION.sub(" ", pieza))
    mal_escrita = sorted({palabra for palabra in re.findall(r"\w*[oe]rner\w*|\bh\w?rn\w?ro\w*", texto_suelto,
                                                             re.IGNORECASE)
                          if palabra.casefold() != "hornero"})
    if mal_escrita:
        problemas.append(f"La marca está mal escrita ({', '.join(mal_escrita)}): se escribe \"Hornero\".")
    telefonos = telefonos_no_confirmados(pieza, pedido)
    medidas.append(f"Teléfonos no confirmados: {len(telefonos)} {' / '.join(telefonos)}")
    if telefonos:
        problemas.append(f"La pieza tiene teléfonos que el pedido no trae ({' / '.join(telefonos)}): "
                         "reemplazalos por el marcador [teléfono].")
    return medidas, problemas


def reglas_de_marca(canal: str) -> str:
    """Devuelve las reglas fijas de la guía para un canal más las reglas generales.
    No es una tool: la llama el código para pasarle las reglas al redactor y al revisor."""
    reglas = REGLAS_POR_CANAL.get(canal)
    if reglas is None:
        return "REGLAS GENERALES:\n" + REGLAS_GENERALES
    del_canal = "\n".join(f"- {clave.capitalize()}: {valor}" for clave, valor in reglas.items())
    return f"REGLAS DE {canal.upper()}:\n{del_canal}\n\nREGLAS GENERALES:\n{REGLAS_GENERALES}"
