# Transformación de tareas 4-6: staging JSON, cruces y meteo
import json
import os
from math import asin, cos, radians, sin, sqrt

# Límites de Aruba: única fuente en transform/common.py
from transform.common import LAT_MAX, LAT_MIN, LON_MAX, LON_MIN

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STAGING_DIR = os.path.join(REPO, "data", "staging")
RADIO_CRUCE_M = 500
DATASETS = ["stations", "pois", "roads", "readings", "events"]


# Lee un fichero de staging; si falta, corta con el mensaje del contrato
def leer_staging(nombre):
    ruta = os.path.join(STAGING_DIR, nombre + ".json")
    if not os.path.exists(ruta):
        raise SystemExit("falta data/staging, ejecuta primero extract/ + transform")
    with open(ruta, encoding="utf-8") as archivo:
        return json.load(archivo)


# Carga el contrato data/staging/ o falla claro si no existe o está vacío
def cargar_staging():
    if not os.path.isdir(STAGING_DIR):
        raise SystemExit("falta data/staging, ejecuta primero extract/ + transform")
    staging = {nombre: leer_staging(nombre) for nombre in DATASETS}
    if not any(staging.values()):
        raise SystemExit("falta data/staging, ejecuta primero extract/ + transform")
    return staging


# Distancia en metros entre dos coordenadas (fórmula haversine)
def distancia_metros(lat1, lon1, lat2, lon2):
    radio = 6371000
    p1, p2 = radians(lat1), radians(lat2)
    dp, dl = radians(lat2 - lat1), radians(lon2 - lon1)
    a = sin(dp / 2) ** 2 + cos(p1) * cos(p2) * sin(dl / 2) ** 2
    return 2 * radio * asin(sqrt(a))


# Cruza una estación con todos los pois a menos de RADIO_CRUCE_M
def cruzar_estacion(estacion, pois):
    cruces = []
    for poi in pois:
        distancia = distancia_metros(estacion["latitude"], estacion["longitude"],
                                     poi["latitude"], poi["longitude"])
        if distancia < RADIO_CRUCE_M:
            cruces.append({"station_id": estacion["id"],
                           "station_name": estacion["name"],
                           "poi_id": poi["id"],
                           "poi_name": poi["name"],
                           "distance_m": round(distancia, 1)})
    return cruces


# Cruza stations con pois y calcula el porcentaje de estaciones cubiertas
def cruzar_stations_pois(stations, pois):
    cruces = []
    for station in stations:
        cruces += cruzar_estacion(station, pois)
    estaciones = {cruce["station_id"] for cruce in cruces}
    porcentaje = round(100 * len(estaciones) / len(stations), 2) if stations else 0.0
    print("   stations con poi <500 m: " + str(len(estaciones)) + "/" +
          str(len(stations)) + " (" + str(porcentaje) + "%)")
    return cruces, porcentaje


# Pide la meteo ERA5 a Open-Meteo y devuelve la respuesta horaria
def pedir_meteo(desde, hasta):
    try:
        import requests
        url = "https://archive-api.open-meteo.com/v1/archive"
        datos = {"latitude": 12.52, "longitude": -70.03,
                 "start_date": desde[:10], "end_date": hasta[:10],
                 "hourly": "temperature_2m,relative_humidity_2m,precipitation",
                 "timezone": "UTC"}
        respuesta = requests.get(url, params=datos, timeout=5)
        respuesta.raise_for_status()
        return respuesta.json()["hourly"]
    except Exception:
        return None


# Convierte la respuesta horaria de la API en un índice por hora
def indexar_meteo(hourly):
    index = {}
    for i in range(len(hourly["time"])):
        hora = hourly["time"][i][:13] + ":00:00Z"
        index[hora] = {"temp": hourly["temperature_2m"][i],
                       "humedad": hourly["relative_humidity_2m"][i],
                       "lluvia": hourly["precipitation"][i]}
    return index


# Media de los valores no nulos
def media(valores):
    validos = [valor for valor in valores if valor is not None]
    return sum(validos) / len(validos) if validos else None


# Pide ERA5 para el rango completo; si falla no hay plan B local
def index_meteo(readings):
    fechas = [reading["timestamp"] for reading in readings if reading["timestamp"]]
    if not fechas:
        return None, "ERA5_no_disponible"
    hourly = pedir_meteo(min(fechas), max(fechas))
    if hourly is None:
        return None, "ERA5_no_disponible"
    return indexar_meteo(hourly), "Open-Meteo ERA5"


# Añade la meteo de su hora a cada lectura (None si no hay índice)
def agregar_meteo(readings, index):
    salida = []
    cruzadas = 0
    for reading in readings:
        hora = reading["timestamp"][:13] + ":00:00Z"
        meteo = index.get(hora) if index else None
        fila = dict(reading)
        fila["meteo_temp_c"] = meteo["temp"] if meteo else None
        fila["meteo_humedad_pct"] = meteo["humedad"] if meteo else None
        fila["meteo_lluvia_mm"] = meteo["lluvia"] if meteo else None
        cruzadas += 1 if meteo else 0
        salida.append(fila)
    return salida, cruzadas


# Cruza readings con ERA5; sin red deja meteo_* en None y 0%
def cruzar_meteo(readings):
    if not readings:
        return [], 0.0, "sin datos"
    index, fuente = index_meteo(readings)
    salida, cruzadas = agregar_meteo(readings, index)
    porcentaje = round(100 * cruzadas / len(readings), 2)
    print("   readings con meteo: " + str(cruzadas) + "/" + str(len(readings)) +
          " (" + str(porcentaje) + "%) · fuente: " + fuente)
    return salida, porcentaje, fuente
