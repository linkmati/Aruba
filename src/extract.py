# Capa legacy fina: delega en extract/ y transform/, aquí no se copia nada
import json
import os

from extract.raw import RAW

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SALIDA = os.path.join(REPO, "output")
DATASETS = ["stations", "pois", "roads", "readings", "events"]


# Delega la lectura en transform.common.leer_raw (unwrap {metadata, datos} incluido)
def leer_dataset(nombre):
    from transform.common import leer_raw      # wrapper mínimo, pandas solo aquí
    datos = leer_raw(nombre)
    if hasattr(datos, "to_dict"):
        return datos.to_dict("records")
    # readings se lee por lotes para no cargarlo entero
    return [fila for lote in datos for fila in lote.to_dict("records")]


# Lee los cinco datasets de la raw de Irene o falla claro si no existe
def extraer_todo():
    if not RAW.is_dir():
        raise SystemExit("falta data/raw, ejecuta primero extract/")
    return {nombre: leer_dataset(nombre) for nombre in DATASETS}


# Guarda datos en JSON legible bajo output/ (lo usa la carga)
def guardar_json(ruta, datos):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as archivo:
        json.dump(datos, archivo, ensure_ascii=False, indent=1)
