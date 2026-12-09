import gzip
import json
from pathlib import Path

import pandas as pd

RAW = Path("data/raw")

LAT_MIN, LAT_MAX = 12.2, 12.7
LON_MIN, LON_MAX = -70.2, -69.8



def leer_raw(dataset, ejecucion=None):
    """Lee los .json.gz que guarda extract/raw.py y devuelve un DataFrame."""
    carpeta = RAW / dataset

    # Si no se indica ejecución, se coge la más reciente
    if ejecucion is None:
        ejecucion = sorted(p.name for p in carpeta.iterdir())[-1]

    filas = []
    for fichero in sorted((carpeta / ejecucion).glob("*.json.gz")):
        with gzip.open(fichero, "rt", encoding="utf-8") as f:
            contenido = json.load(f)

        datos = contenido["datos"]
        # Catálogos: {"items": [...]}; readings/events: lista; /events/{id}: un objeto
        if isinstance(datos, dict) and "items" in datos:
            datos = datos["items"]
        elif isinstance(datos, dict):
            datos = [datos]

        # Trazabilidad: de qué ejecución viene cada fila
        for d in datos:
            d["_ejecucion"] = contenido["metadata"]["ejecucion"]
            d["_extraido_en"] = contenido["metadata"]["extraido_en"]
        filas += datos

    return pd.DataFrame(filas)


def a_utc(df, columna):
    """Convierte una columna ISO-8601 a fecha UTC y añade la hora local de Aruba
    (UTC-4, sin horario de verano)."""
    df[columna] = pd.to_datetime(df[columna], utc=True, errors="coerce")
    df[columna + "_aruba"] = df[columna].dt.tz_convert("America/Aruba")
    return df


def fuera_de_aruba(df, col_lat="latitude", col_lon="longitude"):
    """True en las filas con coordenadas fuera de Aruba o vacías."""
    lat = pd.to_numeric(df[col_lat], errors="coerce")
    lon = pd.to_numeric(df[col_lon], errors="coerce")
    dentro = lat.between(LAT_MIN, LAT_MAX) & lon.between(LON_MIN, LON_MAX)
    return ~dentro


def separar(df, mascara_invalida, regla_id, motivo):
    """Separa las filas que no pasan una regla.
    Devuelve (filas_validas, filas_en_cuarentena)."""
    malos = df[mascara_invalida].copy()
    malos["regla_id"] = regla_id
    malos["motivo"] = motivo
    return df[~mascara_invalida], malos


def a_wkt(geometria, orden):
    """Convierte una lista de pares de coordenadas a texto WKT (lon lat).
    orden = "latlon" (roads) o "lonlat" (events)."""
    if not isinstance(geometria, list) or len(geometria) == 0:
        return None
    if orden == "latlon":
        geometria = [[p[1], p[0]] for p in geometria]   # se dan la vuelta
    puntos = ", ".join(f"{p[0]} {p[1]}" for p in geometria)
    if len(geometria) == 1:
        return f"POINT({puntos})"
    return f"LINESTRING({puntos})"

