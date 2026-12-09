# Capa legacy: lee la raw de Irene (data/raw/*.json.gz), sin API ni muestras
import gzip
import json
import os

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(BASE, "data", "raw")
SALIDA = os.path.join(BASE, "output")
DATASETS = ["stations", "pois", "roads", "readings", "events"]


# Saca las filas de una respuesta de la API (lista o {"items": ...})
def filas_de(datos):
    if isinstance(datos, list):
        return datos
    if isinstance(datos, dict):
        return datos.get("items", [])
    return []


# Quita el envoltorio {metadata, datos} de un fichero raw de Irene
def datos_de(contenido):
    if isinstance(contenido, dict) and "datos" in contenido:
        contenido = contenido["datos"]
    return filas_de(contenido)


# Lee una respuesta raw de Irene desde un .json.gz
def leer_gz(ruta):
    with gzip.open(ruta, "rt", encoding="utf-8") as archivo:
        return datos_de(json.load(archivo))


# Guarda datos en JSON con formato legible
def guardar_json(ruta, datos):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as archivo:
        json.dump(datos, archivo, ensure_ascii=False, indent=1)


# Junta las respuestas .json.gz de un dataset y quita ids repetidos
def leer_dataset(nombre):
    filas = []
    carpeta = os.path.join(RAW, nombre)
    for raiz, _, archivos in os.walk(carpeta):
        for archivo in sorted(archivos):
            if archivo.endswith(".json.gz"):
                filas += leer_gz(os.path.join(raiz, archivo))
    vistos = set()
    unicas = []
    for fila in filas:
        if fila.get("id") not in vistos:
            vistos.add(fila.get("id"))
            unicas.append(fila)
    return unicas


# Lee los cinco datasets de la raw de Irene o falla si no existe
def extraer_todo():
    if not os.path.isdir(RAW):
        raise SystemExit("falta data/raw, ejecuta primero extract/")
    datos = {}
    for nombre in DATASETS:
        datos[nombre] = leer_dataset(nombre)
    if not any(datos.values()):
        raise SystemExit("falta data/raw, ejecuta primero extract/")
    return datos
