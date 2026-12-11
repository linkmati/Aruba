# Transformación de tareas 4-6: staging JSON, POIs OSM y meteo ERA5
import json
import os
from datetime import date, datetime, timedelta, timezone
from math import asin, cos, radians, sin, sqrt

# Límites de Aruba: única fuente en transform/common.py
from transform.common import LAT_MAX, LAT_MIN, LON_MAX, LON_MIN

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STAGING_DIR = os.path.join(REPO, "data", "staging")
EXTERNAL_DIR = os.path.join(REPO, "data", "external")
RUTA_OSM = os.path.join(EXTERNAL_DIR, "osm_pois.json")
RAW_DIR = os.path.join(REPO, "data", "raw")
OSM_RAW_DIR = os.path.join(RAW_DIR, "osm")
ERA5_RAW_DIR = os.path.join(RAW_DIR, "era5")
RADIO_CRUCE_M = 500
DATASETS = ["stations", "pois", "roads", "readings", "events"]
URLS_OVERPASS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
]


# Filas guardadas en JSONL: se recorren reabriendo el fichero, sin cargarlo entero
class FilasJSONL:
    def __init__(self, ruta):
        self.ruta = ruta
        self._total = None

    def __iter__(self):
        with open(self.ruta, encoding="utf-8") as archivo:
            for linea in archivo:
                if linea.strip():
                    yield json.loads(linea)

    def __len__(self):
        if self._total is None:
            self._total = sum(1 for _ in self)
        return self._total

    def __bool__(self):
        return len(self) > 0


# Lee un fichero de staging; si falta, corta con el mensaje del contrato
def leer_staging(nombre):
    ruta_jsonl = os.path.join(STAGING_DIR, nombre + ".jsonl")
    if os.path.exists(ruta_jsonl):
        return FilasJSONL(ruta_jsonl)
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


# Texto corto del error, aunque la excepción venga sin mensaje
def texto_error(error):
    return str(error) or type(error).__name__


# Sello UTC para nombrar cada descarga sin pisar las anteriores
def sello_utc():
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


# Guarda la respuesta cruda de Overpass en data/raw/osm
def guardar_osm_raw(elementos):
    os.makedirs(OSM_RAW_DIR, exist_ok=True)
    ruta = os.path.join(OSM_RAW_DIR, "pois_" + sello_utc() + ".json")
    with open(ruta, "w", encoding="utf-8") as archivo:
        json.dump(elementos, archivo, ensure_ascii=False)
    return ruta


# Guarda la respuesta cruda del mes ERA5 en data/raw/era5/YYYY-MM.json
def guardar_era5_raw(desde, respuesta):
    os.makedirs(ERA5_RAW_DIR, exist_ok=True)
    ruta = os.path.join(ERA5_RAW_DIR, desde[:7] + ".json")
    with open(ruta, "w", encoding="utf-8") as archivo:
        json.dump(respuesta, archivo, ensure_ascii=False)
    return ruta


# Pide a un espejo Overpass con dos intentos y margen para espejos lentos
def pedir_overpass(url, consulta):
    import requests
    ultimo = None
    for _ in range(2):
        try:
            respuesta = requests.post(url, data={"data": consulta}, timeout=40)
            respuesta.raise_for_status()
            return respuesta.json()
        except Exception as error:
            ultimo = error
    raise ultimo


# Consulta Overpass en varios espejos hasta que uno devuelva elementos
def descargar_pois_osm(errores=None):
    consulta = ("[out:json][timeout:20];node[\"amenity\"]"
                "(" + str(LAT_MIN) + "," + str(LON_MIN) + ","
                + str(LAT_MAX) + "," + str(LON_MAX) + ");out;")
    for url in URLS_OVERPASS:
        try:
            cuerpo = pedir_overpass(url, consulta)
            if cuerpo.get("error"):
                if errores is not None:
                    errores.append({"fuente": url, "error": cuerpo["error"]})
                continue
            elementos = cuerpo.get("elements", [])
            if elementos:
                return elementos
        except Exception as error:
            if errores is not None:
                errores.append({"fuente": url, "error": texto_error(error)})
    return None


# Pasa los nodos Overpass al contrato de pois y guarda raw y copia externa
def normalizar_pois_osm(elementos):
    pois = []
    for elemento in elementos:
        etiquetas = elemento.get("tags", {})
        if elemento.get("lat") is None or elemento.get("lon") is None:
            continue
        pois.append({"id": "osm-" + str(elemento["id"]),
                     "name": etiquetas.get("name", "POI " + str(elemento["id"])),
                     "type": etiquetas.get("amenity", "amenity"),
                     "latitude": elemento["lat"], "longitude": elemento["lon"],
                     "capacity": None})
    guardar_osm_raw(elementos)
    os.makedirs(EXTERNAL_DIR, exist_ok=True)
    with open(RUTA_OSM, "w", encoding="utf-8") as archivo:
        json.dump(pois, archivo, ensure_ascii=False, indent=1)
    return pois


# Fusiona los POIs externos en staging sin duplicar ids (los OSM mandan)
def fusionar_pois(staging_pois, pois):
    fusion = {poi["id"]: poi for poi in staging_pois}
    fusion.update({poi["id"]: poi for poi in pois})
    return list(fusion.values())


# Reutiliza la última descarga OSM real normalizada si Overpass no responde
def leer_osm_cache():
    if not os.path.exists(RUTA_OSM):
        return None
    try:
        with open(RUTA_OSM, encoding="utf-8") as archivo:
            pois = json.load(archivo)
    except (ValueError, OSError):
        return None
    return pois or None


# Usa POIs reales de Overpass (o su caché real) antes que la muestra local
def cargar_pois(staging_pois, offline=False):
    if offline:
        print("   POIs fuente: muestra_local (offline, sin Overpass)")
        return staging_pois, "muestra_local", None
    errores = []
    elementos = descargar_pois_osm(errores)
    if elementos:
        pois = normalizar_pois_osm(elementos)
        print("   POIs fuente: OpenStreetMap Overpass (" + str(len(pois)) + ")")
        return pois, "OpenStreetMap Overpass", None
    error = errores[0]["error"] if errores else "Overpass no devolvio elementos"
    pois = leer_osm_cache()
    if pois:
        print("   POIs fuente: OpenStreetMap Overpass en caché (" +
              str(len(pois)) + ") · " + error)
        return pois, "OpenStreetMap Overpass", error
    print("   POIs fuente: muestra_local (pois.json), NO OpenStreetMap · " + error)
    return staging_pois, "muestra_local", error


# Parte [desde, hasta] en tramos de un mes natural
def tramos_mensuales(desde, hasta):
    inicio = date.fromisoformat(desde[:10]).replace(day=1)
    fin = date.fromisoformat(hasta[:10])
    tramos = []
    while inicio <= fin:
        siguiente = (inicio.replace(day=28) + timedelta(days=4)).replace(day=1)
        tramos.append((inicio.isoformat(),
                       min(siguiente - timedelta(days=1), fin).isoformat()))
        inicio = siguiente
    return tramos


# Pide un tramo ERA5 a Open-Meteo y guarda la respuesta cruda del mes
def pedir_meteo(desde, hasta, errores=None):
    try:
        import requests
        url = "https://archive-api.open-meteo.com/v1/archive"
        datos = {"latitude": 12.52, "longitude": -70.03,
                 "start_date": desde[:10], "end_date": hasta[:10],
                 "hourly": "temperature_2m,relative_humidity_2m,precipitation",
                 "timezone": "UTC"}
        respuesta = requests.get(url, params=datos, timeout=15)
        respuesta.raise_for_status()
        crudo = respuesta.json()
        guardar_era5_raw(desde, crudo)
        return crudo["hourly"]
    except Exception as error:
        if errores is not None:
            errores.append({"tramo": desde[:10] + ".." + hasta[:10],
                            "error": texto_error(error)})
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


# Pide ERA5 por meses; si falla todo, no hay meteo externa
def index_meteo(readings):
    minimo, maximo = None, None
    for reading in readings:
        fecha = reading.get("timestamp")
        if not fecha:
            continue
        if minimo is None or fecha < minimo:
            minimo = fecha
        if maximo is None or fecha > maximo:
            maximo = fecha
    if minimo is None:
        return None, "ERA5_no_disponible", [], []
    index, completos, total = {}, 0, 0
    meses_fallidos, errores = [], []
    for desde, hasta in tramos_mensuales(minimo, maximo):
        total += 1
        hourly = pedir_meteo(desde, hasta, errores)
        if hourly:
            index.update(indexar_meteo(hourly))
            completos += 1
        else:
            meses_fallidos.append(desde[:7])
    if not index:
        return None, "ERA5_no_disponible", meses_fallidos, errores
    fuente = "Open-Meteo ERA5" if completos == total else "Open-Meteo ERA5 (parcial)"
    return index, fuente, meses_fallidos, errores


# Añade la meteo de su hora a cada lectura, una fila cada vez (generador)
def agregar_meteo(readings, index):
    for reading in readings:
        hora = reading["timestamp"][:13] + ":00:00Z"
        meteo = index.get(hora) if index else None
        fila = dict(reading)
        fila["meteo_temp_c"] = meteo["temp"] if meteo else None
        fila["meteo_humedad_pct"] = meteo["humedad"] if meteo else None
        fila["meteo_lluvia_mm"] = meteo["lluvia"] if meteo else None
        yield fila


# Cruza readings con ERA5; sin red deja meteo_* en None y 0%
def cruzar_meteo(readings, offline=False):
    if not readings:
        return iter(()), 0.0, "sin datos", [], []
    if offline:
        fuente = "ERA5_no_disponible (offline)"
        print("   readings con meteo: 0/" + str(len(readings)) +
              " (0.0%) · fuente: " + fuente)
        return agregar_meteo(readings, None), 0.0, fuente, [], []
    index, fuente, meses_fallidos, errores = index_meteo(readings)
    total, cruzadas = 0, 0
    for reading in readings:
        total += 1
        if index:
            hora = reading["timestamp"][:13] + ":00:00Z"
            cruzadas += 1 if hora in index else 0
    porcentaje = round(100 * cruzadas / total, 2) if total else 0.0
    print("   readings con meteo: " + str(cruzadas) + "/" + str(total) +
          " (" + str(porcentaje) + "%) · fuente: " + fuente)
    return agregar_meteo(readings, index), porcentaje, fuente, meses_fallidos, errores
