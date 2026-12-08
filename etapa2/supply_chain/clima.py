"""Pronóstico semanal desde MCP y predicción de ventas condicionada al cobre observado."""

import asyncio
import json
import sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pandas as pd
from langchain_core.tools import tool
from langchain_mcp_adapters.client import MultiServerMCPClient

from common.config import RUTA_DATOS
from etapa2.supply_chain.escenarios import _historico, normalizar, predecir_ventas_semana


RUTA_CLIMA_CSV = RUTA_DATOS / "etapa2" / "pronostico_clima.csv"
CIUDADES = {
    "AMBA": "Buenos Aires", "Centro": "Cordoba", "Cuyo": "Mendoza",
    "Litoral": "Rosario", "NOA": "San Miguel de Tucuman", "Patagonia": "Neuquen",
}


def proxima_semana(hoy=None):
    """Lunes y domingo de la próxima semana calendario en Argentina."""
    hoy = hoy or datetime.now(ZoneInfo("America/Argentina/Buenos_Aires")).date()
    lunes = hoy + timedelta(days=7 - hoy.weekday())
    return lunes, lunes + timedelta(days=6)


def _extraer_json(texto):
    """El servidor antepone instrucciones al objeto JSON: ignorarlas por completo."""
    decoder = json.JSONDecoder()
    for pos, caracter in enumerate(texto):
        if caracter == "{":
            try:
                objeto, _ = decoder.raw_decode(texto[pos:])
            except json.JSONDecodeError:
                continue
            if isinstance(objeto, dict) and "weather_data" in objeto:
                return objeto
    raise ValueError("El MCP no devolvió datos meteorológicos JSON reconocibles")


async def _consultar_mcp(ciudad, inicio, fin):
    cliente = MultiServerMCPClient({"weather": {
        "command": sys.executable, "args": ["-m", "mcp_weather_server"],
        "transport": "stdio",
    }})
    herramientas = await cliente.get_tools()
    herramienta = next(t for t in herramientas if t.name == "get_weather_byDateTimeRange")
    respuesta = await herramienta.ainvoke({
        "city": ciudad, "start_date": inicio.isoformat(), "end_date": fin.isoformat(),
    })
    if isinstance(respuesta, list):
        texto = "\n".join(bloque.get("text", "") for bloque in respuesta if isinstance(bloque, dict))
    else:
        texto = str(respuesta)
    return _extraer_json(texto)


def clima_semanal_mcp(region, inicio, fin):
    region = normalizar(region, "region")
    if region not in CIUDADES:
        raise ValueError(f"Región desconocida: {region}")
    datos = asyncio.run(_consultar_mcp(CIUDADES[region], inicio, fin))
    horas = pd.DataFrame(datos["weather_data"])
    if horas.empty or not {"time", "temperature_c", "rain_mm"}.issubset(horas.columns):
        raise ValueError("El MCP no devolvió horas con temperatura y lluvia")
    fechas = pd.to_datetime(horas["time"])
    horas = horas.loc[(fechas.dt.date >= inicio) & (fechas.dt.date <= fin)].copy()
    horas["temperatura_c"] = pd.to_numeric(horas["temperature_c"], errors="raise")
    horas["lluvia"] = pd.to_numeric(horas["rain_mm"], errors="raise")
    if len(horas) < 140 or horas[["temperatura_c", "lluvia"]].isna().any().any():
        raise ValueError("El pronóstico MCP no cubre la semana completa")
    return {"temperatura_media_c": round(float(horas["temperatura_c"].mean()), 2),
            "lluvia_mm": round(float(horas["lluvia"].sum()), 2),
            "horas": len(horas), "fuente": "MCP mcp_weather_server / Open-Meteo",
            "ciudad": CIUDADES[region]}


def clima_semanal_csv(region, inicio, fin):
    """Solo sirve como demostración para las fechas exactas cubiertas por el archivo."""
    datos = pd.read_csv(RUTA_CLIMA_CSV, parse_dates=["fecha"])
    fechas = datos["fecha"].dt.date
    filas = datos.loc[(datos["region"] == region) & (fechas >= inicio) & (fechas <= fin)]
    if len(filas) != 7 or set(filas["fecha"].dt.date) != set(pd.date_range(inicio, fin).date):
        raise ValueError("El CSV no cubre esa semana; no se usará como pronóstico vigente")
    return {"temperatura_media_c": round(float(filas["temperatura_media_c"].mean()), 2),
            "lluvia_mm": round(float(filas["lluvia_mm"].sum()), 2),
            "dias": 7, "fuente": "CSV provisto (demostración fechada)",
            "ciudad": str(filas["ciudad"].iloc[0])}


def pronosticar_ventas(region: str, categoria: str, inicio=None,
                       fuente: str = "mcp") -> dict:
    """Pronostica una semana; sin fecha usa la próxima semana argentina."""
    if inicio is None:
        lunes, domingo = proxima_semana()
    else:
        lunes = pd.Timestamp(inicio).date()
        if lunes.weekday() != 0:
            raise ValueError("inicio debe ser lunes")
        domingo = lunes + timedelta(days=6)
    if fuente == "mcp":
        clima = clima_semanal_mcp(region, lunes, domingo)
    elif fuente == "csv":
        clima = clima_semanal_csv(region, lunes, domingo)
    else:
        raise ValueError("fuente debe ser 'mcp' o 'csv'")
    region = normalizar(region, "region")
    ventas = _historico()
    ultima = ventas.loc[ventas["semana"] == ventas["semana"].max()]
    precios = ultima["precio_cobre_usd_ton"].unique()
    if len(precios) != 1:
        raise ValueError("El último precio del cobre no es único entre regiones/categorías")
    precio = float(precios[0])
    resultado = predecir_ventas_semana.invoke({
        "semana": lunes.isoformat(), "region": region, "categoria": categoria,
        "temperatura_media_c": clima["temperatura_media_c"],
        "lluvia_mm": clima["lluvia_mm"], "precio_cobre_usd_ton": precio,
    })
    return {**resultado, "fin_semana": domingo.isoformat(), "clima": clima,
            "supuesto_cobre": {"precio_usd_ton": precio,
                               "fecha_ultimo_dato": ultima["semana"].max().date().isoformat(),
                               "criterio": "Último precio observado; no es pronóstico del cobre."},
            "advertencia": resultado["advertencia"] + " Clima de ciudad representativa de la región; "
                           "precio del cobre fijo al último valor observado."}


@tool
def pronosticar_ventas_con_clima(region: str, categoria: str, inicio: str | None = None,
                                 fuente: str = "mcp") -> dict:
    """Pronostica unidades semanales con clima MCP y último precio observado del cobre.
    Sin inicio usa la semana que viene (lunes-domingo, horario argentino).
    fuente='csv' solo para demostración de una semana EXACTAMENTE cubierta por el CSV."""
    # Un dato mal escrito vuelve al LLM como error para que corrija; si la excepción sube,
    # el ToolNode corta al agente entero y la consulta termina sin respuesta.
    try:
        return pronosticar_ventas(region, categoria, inicio, fuente)
    except ValueError as error:
        return {"error": str(error)}
