"""Enrutamiento y delegación de la Etapa 2, sin compartir datos entre especialistas."""

import re
import unicodedata


def _normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto.casefold())
    return "".join(c for c in texto if not unicodedata.combining(c))


PATRONES = {
    "Marketing": re.compile(
        r"\b(post|instagram|email|e-mail|whatsapp|push|linkedin|campana|"
        r"pieza|contenido|redact|copy|publicaci|anunci|marketing)\w*\b"
    ),
    "RRHH": re.compile(
        r"\b(rrhh|emplead|renunci|sueldo|salario|remoto|hibrid|reintegro|"
        r"capacita|licencia|beneficio|politica|vacacion|horas extra|"
        r"trabajo|clima laboral|centro de distribucion)\w*\b"
    ),
    "Supply Chain": re.compile(
        r"\b(venta|vend|cobre|aires acondicionados|calefaccion|electro|"
        r"pronostico|temperatura|lluvia|clima|stock|"
        r"categoria|region|supply|logistica)\w*\b"
    ),
}


def decidir_area(pregunta: str) -> str | None:
    """Selecciona un especialista o rechaza lo ambiguo/fuera de alcance.

    Un canal de publicación junto a un producto (ej. post de aires) es Marketing;
    clima laboral es RRHH; una consulta de ventas con clima es Supply.
    """
    texto = _normalizar(pregunta)
    if (re.search(r"\b(?:contacto|contactar|mail|correo|escrib|comunic)\w*\b", texto)
            and re.search(r"\b(?:cliente|entrega|envio|pedido)\w*\b", texto)):
        # Dudas sobre cómo contactar a un cliente o darle respuesta por una entrega
        # son apoyo a comunicaciones, aun si no mencionan una pieza publicitaria.
        return "Marketing"
    halladas = {area for area, patron in PATRONES.items() if patron.search(texto)}
    if "Marketing" in halladas:
        if re.search(r"\b(post|instagram|email|e-mail|whatsapp|push|linkedin|"
                     r"pieza|redact|copy|publicaci|campana|marketing)\w*\b", texto):
            return "Marketing"
    if "RRHH" in halladas and "Supply Chain" in halladas:
        if "clima laboral" in texto and len(halladas) == 2:
            return "RRHH"
        return "Ambigua"
    if len(halladas) == 1:
        return next(iter(halladas))
    return "Ambigua" if halladas else None


def delegar(area: str, pregunta: str, *, modo: str | None = None,
            guardar: bool | None = None, datos_confirmados: str | None = None) -> dict:
    """Carga solo el especialista elegido; nunca le da datos de otras áreas."""
    if area == "Marketing":
        from etapa1.agentes import responder
        if modo is not None or guardar is not None or datos_confirmados is not None:
            return responder(pregunta, modo=modo, quiere_guardar=guardar,
                             datos_confirmados=datos_confirmados)
    elif area == "RRHH":
        from etapa2.rrhh.agentes import responder
    elif area == "Supply Chain":
        from etapa2.supply_chain.agentes import responder
    else:
        raise ValueError(f"Área desconocida: {area}")
    return responder(pregunta)
