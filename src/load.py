# Capa de carga: SQLite + esquema exportable a MySQL, analytics e informe
import os
import sqlite3
from datetime import datetime, timezone

from .extract import SALIDA, guardar_json
from .transform import cargar_staging, media

NOTA_METEO = ("Solo cuenta la descarga real ERA5: si Open-Meteo falla, "
              "meteo_* queda en None y el % de cruce es 0.")

RUTA_DB = os.path.join(SALIDA, "aruba.db")
RUTA_SQL = os.path.join(SALIDA, "modelo_estrella.sql")
RUTA_INFORME = os.path.join(SALIDA, "informe_calidad.json")
RUTA_CUARENTENA = os.path.join(SALIDA, "quarantine.json")
ANALYTICS = os.path.join(SALIDA, "analytics")
LOTE = 1000

ESQUEMA_SQLITE = """
CREATE TABLE IF NOT EXISTS dim_stations (
  id TEXT PRIMARY KEY, name TEXT, code TEXT, latitude REAL, longitude REAL,
  elevation_m REAL, district TEXT, is_active INTEGER
);
CREATE TABLE IF NOT EXISTS dim_pois (
  id TEXT PRIMARY KEY, name TEXT, type TEXT, latitude REAL, longitude REAL, capacity REAL
);
CREATE TABLE IF NOT EXISTS dim_roads (
  id TEXT PRIMARY KEY, name TEXT, road_type TEXT, lanes REAL,
  speed_limit_kmh REAL, length_m REAL
);
CREATE TABLE IF NOT EXISTS dim_time (
  hora TEXT PRIMARY KEY, fecha TEXT, anio INTEGER, mes INTEGER, dia INTEGER, hora_dia INTEGER
);
CREATE TABLE IF NOT EXISTS fact_readings (
  id TEXT PRIMARY KEY, station_id TEXT, hora TEXT, timestamp TEXT, temperature_c REAL,
  humidity_pct REAL, wind_speed_kmh REAL, precipitation_mm REAL, meteo_temp_c REAL
);
CREATE TABLE IF NOT EXISTS fact_events (
  id TEXT PRIMARY KEY, road_id TEXT, type TEXT, severity TEXT, started_at TEXT,
  resolved_at TEXT, latitude REAL, longitude REAL, radius_m REAL
);
CREATE TABLE IF NOT EXISTS bridge_stations_pois (
  station_id TEXT, poi_id TEXT, distance_m REAL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_bridge_poi
  ON bridge_stations_pois (station_id, poi_id);
"""

ESQUEMA_MYSQL = """-- Modelo estrella exportable a MySQL.
-- Licencias de datos: OpenStreetMap ODbL 1.0 · ERA5 CC BY 4.0.
CREATE DATABASE IF NOT EXISTS aruba;
USE aruba;

CREATE TABLE IF NOT EXISTS dim_stations (
  id VARCHAR(36) PRIMARY KEY, name VARCHAR(120), code VARCHAR(20),
  latitude DOUBLE, longitude DOUBLE, elevation_m DOUBLE, district VARCHAR(60), is_active BOOL
);
CREATE TABLE IF NOT EXISTS dim_pois (
  id VARCHAR(36) PRIMARY KEY, name VARCHAR(120), type VARCHAR(40),
  latitude DOUBLE, longitude DOUBLE, capacity DOUBLE
);
CREATE TABLE IF NOT EXISTS dim_roads (
  id VARCHAR(36) PRIMARY KEY, name VARCHAR(120), road_type VARCHAR(40),
  lanes DOUBLE, speed_limit_kmh DOUBLE, length_m DOUBLE
);
CREATE TABLE IF NOT EXISTS dim_time (
  hora VARCHAR(20) PRIMARY KEY, fecha DATE, anio INT, mes INT, dia INT, hora_dia INT
);
CREATE TABLE IF NOT EXISTS fact_readings (
  id VARCHAR(36) PRIMARY KEY, station_id VARCHAR(36), hora VARCHAR(20), timestamp DATETIME,
  temperature_c DOUBLE, humidity_pct DOUBLE, wind_speed_kmh DOUBLE,
  precipitation_mm DOUBLE, meteo_temp_c DOUBLE,
  FOREIGN KEY (station_id) REFERENCES dim_stations(id),
  FOREIGN KEY (hora) REFERENCES dim_time(hora)
);
CREATE TABLE IF NOT EXISTS fact_events (
  id VARCHAR(36) PRIMARY KEY, road_id VARCHAR(36), type VARCHAR(40), severity VARCHAR(20),
  started_at DATETIME, resolved_at DATETIME, latitude DOUBLE, longitude DOUBLE, radius_m DOUBLE,
  FOREIGN KEY (road_id) REFERENCES dim_roads(id)
);
CREATE TABLE IF NOT EXISTS bridge_stations_pois (
  station_id VARCHAR(36), poi_id VARCHAR(36), distance_m DOUBLE,
  PRIMARY KEY (station_id, poi_id),
  FOREIGN KEY (station_id) REFERENCES dim_stations(id),
  FOREIGN KEY (poi_id) REFERENCES dim_pois(id)
);
"""

CAMPOS_CLAVE = {
    "stations": ["id", "name", "latitude", "longitude"],
    "pois": ["id", "name", "type", "latitude", "longitude"],
    "roads": ["id", "name", "start_lat", "start_lon", "end_lat", "end_lon"],
    "readings": ["id", "station_id", "timestamp", "temperature_c", "humidity_pct"],
    "events": ["id", "type", "severity", "started_at", "latitude", "longitude"],
}


# Genera filas en lotes de LOTE para no volcar todo de golpe
def en_lotes(filas, tam=LOTE):
    lote = []
    for fila in filas:
        lote.append(fila)
        if len(lote) == tam:
            yield lote
            lote = []
    if lote:
        yield lote


# Inserta en SQLite por lotes de 1000
def insertar_lotes(cur, sql, filas):
    for lote in en_lotes(filas):
        cur.executemany(sql, lote)


# Carga la dimensión de tiempo sin repetir horas (upsert por PK)
def crear_tiempo(cur, readings):
    def filas():
        for reading in readings:
            hora = reading["timestamp"][:13] + ":00:00Z"
            yield (hora, hora[:10], int(hora[:4]), int(hora[5:7]),
                   int(hora[8:10]), int(hora[11:13]))
    insertar_lotes(cur, "INSERT OR REPLACE INTO dim_time VALUES (?,?,?,?,?,?)", filas())


# Carga las estaciones en su dimensión
def crear_estaciones(cur, stations):
    filas = []
    for estacion in stations:
        filas.append((estacion["id"], estacion["name"], estacion["code"],
                      estacion["latitude"], estacion["longitude"],
                      estacion["elevation_m"], estacion["district"],
                      int(estacion["is_active"])))
    insertar_lotes(cur, "INSERT OR REPLACE INTO dim_stations VALUES (?,?,?,?,?,?,?,?)", filas)


# Carga los pois en su dimensión
def crear_puntos(cur, pois):
    filas = []
    for poi in pois:
        filas.append((poi["id"], poi["name"], poi["type"], poi["latitude"],
                      poi["longitude"], poi["capacity"]))
    insertar_lotes(cur, "INSERT OR REPLACE INTO dim_pois VALUES (?,?,?,?,?,?)", filas)


# Carga las carreteras en su dimensión
def crear_carreteras(cur, roads):
    filas = []
    for road in roads:
        filas.append((road["id"], road["name"], road["road_type"], road["lanes"],
                      road["speed_limit_kmh"], road["length_m"]))
    insertar_lotes(cur, "INSERT OR REPLACE INTO dim_roads VALUES (?,?,?,?,?,?)", filas)


# Carga las lecturas con su hora y meteo en lotes de 1000
def crear_lecturas(cur, readings):
    def filas():
        for reading in readings:
            yield (reading["id"], reading["station_id"],
                   reading["timestamp"][:13] + ":00:00Z", reading["timestamp"],
                   reading["temperature_c"], reading["humidity_pct"],
                   reading["wind_speed_kmh"], reading["precipitation_mm"],
                   reading["meteo_temp_c"])
    sql = "INSERT OR REPLACE INTO fact_readings VALUES (?,?,?,?,?,?,?,?,?)"
    insertar_lotes(cur, sql, filas())


# Carga los eventos en su tabla de hechos
def crear_eventos(cur, events):
    filas = []
    for event in events:
        filas.append((event["id"], event["road_id"], event["type"], event["severity"],
                      event["started_at"], event["resolved_at"], event["latitude"],
                      event["longitude"], event["radius_m"]))
    insertar_lotes(cur, "INSERT OR REPLACE INTO fact_events VALUES (?,?,?,?,?,?,?,?,?)", filas)


# Carga el puente stations-pois sin duplicar pares
def crear_puentes(cur, cruces):
    filas = []
    for cruce in cruces:
        filas.append((cruce["station_id"], cruce["poi_id"], cruce["distance_m"]))
    sql = "INSERT OR REPLACE INTO bridge_stations_pois VALUES (?,?,?)"
    insertar_lotes(cur, sql, filas)


# Crea el modelo estrella en SQLite y acumula con upsert (sin borrar)
def crear_sqlite(staging, cruces, readings):
    con = sqlite3.connect(RUTA_DB)
    cur = con.cursor()
    cur.executescript(ESQUEMA_SQLITE)
    crear_estaciones(cur, staging["stations"])
    crear_puntos(cur, staging["pois"])
    crear_carreteras(cur, staging["roads"])
    crear_tiempo(cur, readings)
    crear_lecturas(cur, readings)
    crear_eventos(cur, staging["events"])
    crear_puentes(cur, cruces)
    con.commit()
    con.close()


# Escribe el esquema equivalente para exportar a MySQL
def guardar_esquema_mysql():
    os.makedirs(SALIDA, exist_ok=True)
    with open(RUTA_SQL, "w", encoding="utf-8") as archivo:
        archivo.write(ESQUEMA_MYSQL)


# Convierte NaN de pandas en None para un JSON válido
def limpiar_nan(valor):
    if isinstance(valor, float) and valor != valor:
        return None
    return valor


# Guarda output/quarantine.json SIEMPRE, aunque la lista esté vacía
def guardar_cuarentena(quarantine):
    filas = []
    for registro in quarantine:
        fila = {clave: limpiar_nan(valor) for clave, valor in registro.items()}
        filas.append({"dataset": fila.get("dataset"), "id": fila.get("id"),
                      "motivo": fila.get("motivo"), "fila": fila})
    guardar_json(RUTA_CUARENTENA, filas)


# Porcentaje redondeado, sin dividir entre cero
def porcentaje(parte, total):
    if total:
        return round(100 * parte / total, 2)
    return 0.0


# Devuelve el conjunto de ids de una lista de filas
def ids_de(filas):
    ids = set()
    for fila in filas:
        ids.add(fila["id"])
    return ids


# Control 1: % de valores no nulos en los campos clave
def control_completitud(staging):
    resultado = {}
    for nombre, campos in CAMPOS_CLAVE.items():
        filas = staging.get(nombre, [])
        resultado[nombre] = {}
        for campo in campos:
            llenos = 0
            for fila in filas:
                if fila.get(campo) not in (None, ""):
                    llenos += 1
            resultado[nombre][campo] = porcentaje(llenos, len(filas))
    return resultado


# Control 2: ids duplicados que quedan en staging
def control_unicidad(staging):
    resultado = {}
    for nombre, filas in staging.items():
        ids = []
        for fila in filas:
            ids.append(fila["id"])
        unicos = set(ids)
        resultado[nombre] = {"filas": len(ids), "ids_unicos": len(unicos),
                             "duplicados": len(ids) - len(unicos)}
    return resultado


# Control 3: filas en cuarentena agrupadas por motivo
def control_rangos(quarantine):
    motivos = {}
    for fila in quarantine:
        tipo = fila["motivo"].split(":")[0]
        motivos[tipo] = motivos.get(tipo, 0) + 1
    return {"total_cuarentena": len(quarantine), "por_motivo": motivos}


# Control 4: claves foráneas que no encuentran su fila
def control_fk(staging, cruces):
    estaciones = ids_de(staging["stations"])
    puntos = ids_de(staging["pois"])
    carreteras = ids_de(staging["roads"])
    sin_station = 0
    for reading in staging["readings"]:
        if reading["station_id"] not in estaciones:
            sin_station += 1
    sin_road = 0
    for event in staging["events"]:
        if event.get("road_id") and event["road_id"] not in carreteras:
            sin_road += 1
    malos = 0
    for cruce in cruces:
        if cruce["station_id"] not in estaciones or cruce["poi_id"] not in puntos:
            malos += 1
    return {"readings_sin_station": sin_station,
            "events_road_no_encontrado": sin_road, "puentes_invalidos": malos}


# Control 5: filas por dataset en raw, staging y cuarentena
def control_recuentos(raw, staging, quarantine):
    resultado = {}
    for nombre in raw:
        en_cuarentena = 0
        for fila in quarantine:
            if fila["dataset"] == nombre:
                en_cuarentena += 1
        resultado[nombre] = {"raw": len(raw[nombre]),
                             "staging": len(staging.get(nombre, [])),
                             "cuarentena": en_cuarentena}
    return resultado


# Acumula lecturas por hora dentro de un lote
def acumular_horas(horas, lote):
    for reading in lote:
        hora = reading["timestamp"][:13] + ":00:00Z"
        fila = horas.setdefault(hora, {"hora": hora, "lecturas": 0,
                                       "temperaturas": [], "meteo_temp_c": None})
        fila["lecturas"] += 1
        fila["temperaturas"].append(reading["temperature_c"])
        fila["meteo_temp_c"] = reading["meteo_temp_c"]


# Agrega las lecturas por hora procesando en lotes de 1000
def resumen_horario(readings):
    horas = {}
    for lote in en_lotes(readings):
        acumular_horas(horas, lote)
    resumen = []
    for fila in horas.values():
        temp = media(fila["temperaturas"])
        resumen.append({"hora": fila["hora"], "lecturas": fila["lecturas"],
                        "temp_media_c": round(temp, 2) if temp is not None else None,
                        "meteo_temp_c": fila["meteo_temp_c"]})
    return resumen


# Dice si la carga quedó limpia (sin cuarentena, duplicados ni FK rotas)
def carga_ok(unicidad, fk, quarantine):
    if len(quarantine) != 0:
        return False
    for dato in unicidad.values():
        if dato["duplicados"] != 0:
            return False
    if fk["readings_sin_station"] != 0:
        return False
    return True


# Cuenta todas las filas de staging
def contar_filas(staging):
    total = 0
    for filas in staging.values():
        total += len(filas)
    return total


# Arma el bloque de integración externa del informe
def bloque_integracion(pct_pois, pct_meteo, fuente, fuente_pois):
    return {"pois_fuente": fuente_pois,
            "stations_con_poi_500m_pct": pct_pois,
            "readings_con_meteo_pct": pct_meteo,
            "meteo_fuente": fuente,
            "nota_meteo": NOTA_METEO,
            "licencias": {"OpenStreetMap": "ODbL 1.0", "ERA5": "CC BY 4.0"}}


# Construye y guarda el informe con los cinco controles
def crear_informe(raw, staging, quarantine, cruces, pct_pois, pct_meteo,
                  fuente, fuente_pois):
    unicidad = control_unicidad(staging)
    fk = control_fk(staging, cruces)
    resumen = {"filas_staging": contar_filas(staging),
               "filas_cuarentena": len(quarantine),
               "ok": carga_ok(unicidad, fk, quarantine)}
    informe = {
        "fecha": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "resumen": resumen,
        "completitud": control_completitud(staging),
        "unicidad": unicidad,
        "rangos": control_rangos(quarantine),
        "fk": fk,
        "recuentos": control_recuentos(raw, staging, quarantine),
        "integracion": bloque_integracion(pct_pois, pct_meteo, fuente, fuente_pois),
    }
    guardar_json(RUTA_INFORME, informe)
    return informe


# Guarda los cruces externos y el resumen horario
def guardar_analytics(cruces, readings):
    guardar_json(os.path.join(ANALYTICS, "stations_pois.json"), cruces)
    guardar_json(os.path.join(ANALYTICS, "readings_meteo.json"), readings)
    guardar_json(os.path.join(ANALYTICS, "resumen_horario.json"), resumen_horario(readings))


# Ejecuta la carga completa y devuelve el informe de calidad
def guardar_todo(raw, staging, quarantine, cruces, pct_pois, readings, pct_meteo,
                 fuente, fuente_pois):
    crear_sqlite(staging, cruces, readings)
    guardar_esquema_mysql()
    guardar_analytics(cruces, readings)
    guardar_cuarentena(quarantine)
    return crear_informe(raw, staging, quarantine, cruces, pct_pois,
                         pct_meteo, fuente, fuente_pois)
