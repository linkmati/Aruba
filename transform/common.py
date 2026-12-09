import gzip
import json
from pathlib import Path

import pandas as pd

RAW = Path("data/raw")


def leer_raw(dataset, ejecucion=None):
    """Lee los .json.gz que guarda extract/raw.py y devuelve un DataFrame."""
    carpeta = RAW / dataset

    # Si no se indica ejecución, se coge la más reciente
    # (los nombres empiezan por la fecha, así que ordenados alfabéticamente sirve)
    if ejecucion is None:
        ejecucion = sorted(p.name for p in carpeta.iterdir())[-1]

    filas = []
    for fichero in sorted((carpeta / ejecucion).glob("*.json.gz")):
        with gzip.open(fichero, "rt", encoding="utf-8") as f:
            contenido = json.load(f)

        datos = contenido["datos"]
        # Los catálogos vienen como {"items": [...]}, readings/events como lista,
        # y /events/{id} como un único objeto
        if isinstance(datos, dict) and "items" in datos:
            datos = datos["items"]
        elif isinstance(datos, dict):
            datos = [datos]

        # Guardamos de qué ejecución viene cada fila (trazabilidad)
        for d in datos:
            d["_ejecucion"] = contenido["metadata"]["ejecucion"]
            d["_extraido_en"] = contenido["metadata"]["extraido_en"]
        filas += datos

    return pd.DataFrame(filas)
    