# Capa de extracción (raw): lee las muestras locales como si fuera la API
import json
import os

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MUESTRAS = os.path.join(os.path.dirname(BASE), "ADocs")
SALIDA = os.path.join(BASE, "output")
RAW = os.path.join(SALIDA, "raw")
ESTADO = os.path.join(SALIDA, "estado.json")

ARCHIVOS = {
    "stations": "muestras_stations.json",
    "pois": "muestras_pois.json",
    "roads": "muestras_roads.json",
    "readings": "muestras_readings.json",
    "events": "muestras_events.json",
}
CATALOGOS = ["stations", "pois", "roads"]


# Lee un JSON y devuelve siempre una lista de filas
def leer_json(ruta):
    if not os.path.exists(ruta):
        return []
    with open(ruta, encoding="utf-8") as archivo:
        datos = json.load(archivo)
    if isinstance(datos, dict):
        return datos.get("items", [])
    return datos


# Guarda datos en JSON con formato legible
def guardar_json(ruta, datos):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as archivo:
        json.dump(datos, archivo, ensure_ascii=False, indent=1)


# Lee la marca de agua guardada, o empieza vacía
def leer_estado():
    if os.path.exists(ESTADO):
        with open(ESTADO, encoding="utf-8") as archivo:
            return json.load(archivo)
    return {"last_timestamp": None}


# Devuelve la fecha de una lectura o de un evento
def fecha_de(fila):
    return fila.get("timestamp") or fila.get("started_at") or ""


# Quita filas repetidas por id manteniendo el orden
def sin_duplicados(filas):
    vistos = set()
    limpias = []
    for fila in filas:
        if fila.get("id") not in vistos:
            vistos.add(fila.get("id"))
            limpias.append(fila)
    return limpias


# Lee una muestra, se queda con lo nuevo y la guarda en raw
def extraer_dataset(nombre, estado):
    # Aquí iría la llamada real a la API (necesita VPN)
    muestra = leer_json(os.path.join(MUESTRAS, ARCHIVOS[nombre]))
    ruta = os.path.join(RAW, nombre + ".json")
    anteriores = leer_json(ruta)
    if nombre in CATALOGOS:
        nuevas = muestra
        filas = muestra
    else:
        marca = estado.get(nombre, estado.get("last_timestamp"))
        nuevas = []
        for fila in muestra:
            if not marca or fecha_de(fila) > marca:
                nuevas.append(fila)
        filas = anteriores + nuevas
    filas = sin_duplicados(filas)
    guardar_json(ruta, filas)
    return filas, len(nuevas)


# Extrae los cinco datasets y calcula sus marcas de agua
def extraer_todo():
    estado = leer_estado()
    datos = {}
    nuevas = {}
    limites = {}
    for nombre in ARCHIVOS:
        filas, cantidad = extraer_dataset(nombre, estado)
        datos[nombre] = filas
        nuevas[nombre] = cantidad
        if nombre not in CATALOGOS and filas:
            limites[nombre] = max(fecha_de(f) for f in filas)
    return datos, nuevas, limites


# Guarda la marca de agua para la próxima ejecución incremental
def guardar_estado(limites):
    estado = leer_estado()
    estado.update(limites)
    fechas = []
    for fecha in limites.values():
        if fecha:
            fechas.append(fecha)
    fechas.append(estado.get("last_timestamp") or "")
    estado["last_timestamp"] = max(fechas)
    guardar_json(ESTADO, estado)
