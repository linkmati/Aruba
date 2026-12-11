import gzip
import json
from pathlib import Path

import pandas as pd

RAW = Path("data/raw")

LAT_MIN, LAT_MAX = 12.2, 12.7
LON_MIN, LON_MAX = -70.2, -69.8



def ejecuciones_de(dataset):
    """Nombres de todas las ejecuciones del dataset, de la más antigua a la última."""
    carpeta = RAW / dataset
    return sorted(p.name for p in carpeta.iterdir() if p.is_dir())


def _carpetas_raw(dataset, ejecucion=None):
    """Carpetas de las ejecuciones pedidas (o solo la más reciente).
    `ejecucion` puede ser un nombre o una lista de nombres; las series
    incrementales (readings, events) se leen como unión de todas ellas."""
    if ejecucion is None:
        ejecucion = [ejecuciones_de(dataset)[-1]]
    elif isinstance(ejecucion, str):
        ejecucion = [ejecucion]
    return [RAW / dataset / nombre for nombre in ejecucion]


def _leer_json_gz(fichero):
    """Genera (metadata, fila) de un .json.gz sin cargar el fichero entero.
    El raw guarda {"metadata": {...}, "datos": [...]} en una línea, así que el
    array se decodifica elemento a elemento con JSONDecoder.raw_decode."""
    decodificador = json.JSONDecoder()

    with gzip.open(fichero, "rt", encoding="utf-8") as f:
        buffer = ""
        pos = 0
        fin = False

        def rellenar():
            nonlocal buffer, pos, fin
            if pos:
                buffer = buffer[pos:]
                pos = 0
            trozo = f.read(1024 * 1024)
            if not trozo:
                fin = True
            buffer += trozo

        def siguiente_valor():
            nonlocal pos
            while True:
                while pos < len(buffer) and buffer[pos].isspace():
                    pos += 1
                if pos < len(buffer):
                    try:
                        valor, final = decodificador.raw_decode(buffer, pos)
                        pos = final
                        return valor
                    except json.JSONDecodeError:
                        if fin:
                            raise
                if fin:
                    raise StopIteration
                rellenar()

        def esperar(caracter):
            nonlocal pos
            while True:
                while pos < len(buffer) and buffer[pos].isspace():
                    pos += 1
                if pos < len(buffer):
                    if buffer[pos] != caracter:
                        raise ValueError(f"JSON inesperado en {fichero}: se esperaba {caracter!r}")
                    pos += 1
                    return
                if fin:
                    raise ValueError(f"JSON incompleto en {fichero}")
                rellenar()

        def mirar():
            nonlocal pos
            while True:
                while pos < len(buffer) and buffer[pos].isspace():
                    pos += 1
                if pos < len(buffer):
                    return buffer[pos]
                if fin:
                    return ""
                rellenar()

        # {"metadata": {...}, "datos": ...}
        esperar("{")
        clave = siguiente_valor()
        esperar(":")
        if clave != "metadata":
            raise ValueError(f"JSON inesperado en {fichero}: falta metadata")
        metadata = siguiente_valor()
        esperar(",")
        clave = siguiente_valor()
        esperar(":")
        if clave != "datos":
            raise ValueError(f"JSON inesperado en {fichero}: falta datos")

        if mirar() == "[":
            esperar("[")
            while True:
                if mirar() == "]":
                    esperar("]")
                    break
                if mirar() == ",":
                    esperar(",")
                    continue
                yield metadata, siguiente_valor()
        else:
            datos = siguiente_valor()
            # Catálogos: {"items": [...]}; /events/{id}: un objeto
            if isinstance(datos, dict) and "items" in datos:
                datos = datos["items"]
            elif isinstance(datos, dict):
                datos = [datos]
            for d in datos:
                yield metadata, d


def _iterar_datos(dataset, ejecucion=None):
    """Genera las filas del raw ya con su trazabilidad."""
    for carpeta in _carpetas_raw(dataset, ejecucion):
        for fichero in sorted(carpeta.glob("*.json.gz")):
            for metadata, d in _leer_json_gz(fichero):
                d["_ejecucion"] = metadata["ejecucion"]
                d["_extraido_en"] = metadata["extraido_en"]
                yield d


def iterar_raw(dataset, ejecucion=None, chunksize=100000):
    """Genera DataFrames de como máximo `chunksize` filas, sin cargar todo."""
    filas = []
    for d in _iterar_datos(dataset, ejecucion):
        filas.append(d)
        if len(filas) >= chunksize:
            yield pd.DataFrame(filas)
            filas = []
    if filas:
        yield pd.DataFrame(filas)


def leer_raw(dataset, ejecucion=None, chunksize=None):
    """Lee los .json.gz que guarda extract/raw.py.
    Los datasets pequeños vuelven como DataFrame; readings vuelve por trozos
    (generador) para no juntar millones de filas de golpe."""
    if dataset == "readings":
        return iterar_raw(dataset, ejecucion, chunksize or 100000)
    return pd.DataFrame(list(_iterar_datos(dataset, ejecucion)))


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

