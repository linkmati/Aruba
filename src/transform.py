# Capa de transformación (staging) e integración externa simple
from datetime import datetime, timezone
from math import asin, cos, radians, sin, sqrt

RADIO_CRUCE_M = 500

OBLIGATORIOS = {
    "stations": ["id", "name", "latitude", "longitude"],
    "pois": ["id", "name", "type", "latitude", "longitude"],
    "roads": ["id", "name", "start_lat", "start_lon", "end_lat", "end_lon"],
    "readings": ["id", "station_id", "timestamp", "temperature_c", "humidity_pct"],
    "events": ["id", "type", "severity", "started_at", "latitude", "longitude"],
}

RANGOS = {
    "stations": {"latitude": (12.0, 12.8), "longitude": (-70.2, -69.7), "elevation_m": (-10, 1000)},
    "pois": {"latitude": (12.0, 12.8), "longitude": (-70.2, -69.7)},
    "roads": {"start_lat": (12.0, 12.8), "end_lat": (12.0, 12.8),
              "start_lon": (-70.2, -69.7), "end_lon": (-70.2, -69.7),
              "lanes": (0, 20), "speed_limit_kmh": (0, 200), "length_m": (0, 100000)},
    "readings": {"temperature_c": (-10, 50), "humidity_pct": (0, 100),
                 "wind_speed_kmh": (0, 250), "wind_direction_deg": (0, 360),
                 "pressure_hpa": (850, 1100), "precipitation_mm": (0, 500),
                 "visibility_km": (0, 50), "uv_index": (0, 15)},
    "events": {"latitude": (12.0, 12.8), "longitude": (-70.2, -69.7), "radius_m": (0, 100000)},
}


# Convierte un valor a texto limpio, o None si está vacío
def texto(valor):
    return str(valor).strip() if valor is not None else None


# Convierte un valor a float, o None si no se puede
def a_numero(valor):
    try:
        return float(valor)
    except (TypeError, ValueError):
        return None


# Convierte una fecha ISO a texto UTC, o None si no es válida
def a_utc(fecha):
    if not fecha:
        return None
    try:
        momento = datetime.fromisoformat(str(fecha).replace("Z", "+00:00"))
    except ValueError:
        return None
    if momento.tzinfo is None:
        momento = momento.replace(tzinfo=timezone.utc)
    return momento.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# Tipa una estación
def limpiar_estacion(fila):
    return {"id": texto(fila.get("id")), "name": texto(fila.get("name")),
            "code": texto(fila.get("code")), "latitude": a_numero(fila.get("latitude")),
            "longitude": a_numero(fila.get("longitude")),
            "elevation_m": a_numero(fila.get("elevation_m")),
            "district": texto(fila.get("district")),
            "is_active": bool(fila.get("is_active", True))}


# Tipa un punto de interés (POI)
def limpiar_punto(fila):
    return {"id": texto(fila.get("id")), "name": texto(fila.get("name")),
            "type": texto(fila.get("type")), "latitude": a_numero(fila.get("latitude")),
            "longitude": a_numero(fila.get("longitude")),
            "capacity": a_numero(fila.get("capacity"))}


# Tipa una carretera
def limpiar_carretera(fila):
    return {"id": texto(fila.get("id")), "name": texto(fila.get("name")),
            "road_type": texto(fila.get("road_type")),
            "start_lat": a_numero(fila.get("start_lat")),
            "start_lon": a_numero(fila.get("start_lon")),
            "end_lat": a_numero(fila.get("end_lat")),
            "end_lon": a_numero(fila.get("end_lon")),
            "lanes": a_numero(fila.get("lanes")),
            "speed_limit_kmh": a_numero(fila.get("speed_limit_kmh")),
            "length_m": a_numero(fila.get("length_m"))}


# Tipa una lectura y pasa su fecha a UTC
def limpiar_lectura(fila):
    return {"id": texto(fila.get("id")), "station_id": texto(fila.get("station_id")),
            "timestamp": a_utc(fila.get("timestamp")),
            "temperature_c": a_numero(fila.get("temperature_c")),
            "humidity_pct": a_numero(fila.get("humidity_pct")),
            "wind_speed_kmh": a_numero(fila.get("wind_speed_kmh")),
            "wind_direction_deg": a_numero(fila.get("wind_direction_deg")),
            "pressure_hpa": a_numero(fila.get("pressure_hpa")),
            "precipitation_mm": a_numero(fila.get("precipitation_mm")),
            "visibility_km": a_numero(fila.get("visibility_km")),
            "uv_index": a_numero(fila.get("uv_index"))}


# Tipa un evento y pasa sus fechas a UTC
def limpiar_evento(fila):
    return {"id": texto(fila.get("id")), "type": texto(fila.get("type")),
            "severity": texto(fila.get("severity")), "title": texto(fila.get("title")),
            "latitude": a_numero(fila.get("latitude")),
            "longitude": a_numero(fila.get("longitude")),
            "radius_m": a_numero(fila.get("radius_m")),
            "road_id": texto(fila.get("road_id")),
            "started_at": a_utc(fila.get("started_at")),
            "resolved_at": a_utc(fila.get("resolved_at"))}


LIMPIADORES = {"stations": limpiar_estacion, "pois": limpiar_punto, "roads": limpiar_carretera,
               "readings": limpiar_lectura, "events": limpiar_evento}


# Devuelve un motivo de cuarentena, o None si la fila es válida
def revisar(nombre, fila):
    for campo in OBLIGATORIOS[nombre]:
        if fila.get(campo) in (None, ""):
            return "nulo: " + campo
    for campo, (minimo, maximo) in RANGOS.get(nombre, {}).items():
        valor = fila.get(campo)
        if valor is not None and not (minimo <= valor <= maximo):
            return "fuera de rango: " + campo + "=" + str(valor)
    return None


# Limpia un dataset y separa filas buenas de cuarentena
def transformar(nombre, filas):
    buenas = []
    cuarentena = []
    vistos = set()
    for original in filas:
        fila = LIMPIADORES[nombre](original)
        motivo = revisar(nombre, fila)
        if fila["id"] in vistos:
            motivo = "duplicado por id"
        if motivo:
            cuarentena.append({"dataset": nombre, "id": fila["id"],
                               "motivo": motivo, "fila": original})
        else:
            vistos.add(fila["id"])
            buenas.append(fila)
    return buenas, cuarentena


# Transforma los cinco datasets y devuelve staging y cuarentena
def transformar_todo(raw):
    staging = {}
    cuarentena = []
    for nombre, filas in raw.items():
        buenas, malas = transformar(nombre, filas)
        staging[nombre] = buenas
        cuarentena += malas
        print("   " + nombre + ": " + str(len(buenas)) + " válidas, " +
              str(len(malas)) + " en cuarentena")
    return staging, cuarentena


# Distancia en metros entre dos coordenadas (fórmula haversine)
def distancia_metros(lat1, lon1, lat2, lon2):
    radio = 6371000
    p1, p2 = radians(lat1), radians(lat2)
    dp, dl = radians(lat2 - lat1), radians(lon2 - lon1)
    a = sin(dp / 2) ** 2 + cos(p1) * cos(p2) * sin(dl / 2) ** 2
    return 2 * radio * asin(sqrt(a))


# Cruza una estación con todos los pois cercanos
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


# Cruza stations con pois a menos de 500 m y calcula el porcentaje
def cruzar_stations_pois(stations, pois):
    cruces = []
    for station in stations:
        cruces += cruzar_estacion(station, pois)
    estaciones = set()
    for cruce in cruces:
        estaciones.add(cruce["station_id"])
    if stations:
        porcentaje = round(100 * len(estaciones) / len(stations), 2)
    else:
        porcentaje = 0.0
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
    validos = []
    for valor in valores:
        if valor is not None:
            validos.append(valor)
    if validos:
        return sum(validos) / len(validos)
    return None


# Plan B sin red: media local de meteo por hora
def meteo_local(readings):
    grupos = {}
    for reading in readings:
        hora = reading["timestamp"][:13] + ":00:00Z"
        grupo = grupos.setdefault(hora, {"temp": [], "humedad": [], "lluvia": []})
        grupo["temp"].append(reading["temperature_c"])
        grupo["humedad"].append(reading["humidity_pct"])
        grupo["lluvia"].append(reading["precipitation_mm"])
    index = {}
    for hora, grupo in grupos.items():
        index[hora] = {"temp": media(grupo["temp"]),
                       "humedad": media(grupo["humedad"]),
                       "lluvia": media(grupo["lluvia"])}
    return index


# Pide la meteo de las fechas y usa la media local si la API falla
def index_meteo(readings):
    desde = readings[0]["timestamp"]
    hasta = readings[0]["timestamp"]
    for reading in readings:
        if reading["timestamp"] < desde:
            desde = reading["timestamp"]
        if reading["timestamp"] > hasta:
            hasta = reading["timestamp"]
    hourly = pedir_meteo(desde, hasta)
    if hourly is None:
        return meteo_local(readings), "media local"
    return indexar_meteo(hourly), "Open-Meteo ERA5"


# Añade la meteo de su hora a cada lectura
def agregar_meteo(readings, index):
    salida = []
    cruzadas = 0
    for reading in readings:
        hora = reading["timestamp"][:13] + ":00:00Z"
        meteo = index.get(hora)
        fila = dict(reading)
        fila["meteo_temp_c"] = meteo["temp"] if meteo else None
        fila["meteo_humedad_pct"] = meteo["humedad"] if meteo else None
        fila["meteo_lluvia_mm"] = meteo["lluvia"] if meteo else None
        if meteo:
            cruzadas += 1
        salida.append(fila)
    return salida, cruzadas


# Cruza cada lectura con la meteo de su hora y calcula el porcentaje
def cruzar_meteo(readings):
    if not readings:
        return [], 0.0, "sin datos"
    index, fuente = index_meteo(readings)
    salida, cruzadas = agregar_meteo(readings, index)
    porcentaje = round(100 * cruzadas / len(readings), 2)
    print("   readings con meteo: " + str(cruzadas) + "/" + str(len(readings)) +
          " (" + str(porcentaje) + "%) · fuente: " + fuente)
    return salida, porcentaje, fuente
