# Capa de carga: SQLite + esquema exportable a MySQL, analytics e informe
import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone

from .extract import SALIDA, guardar_json

NOTA_METEO = ("Solo cuenta la descarga real ERA5: si Open-Meteo falla, "
              "meteo_* queda en None y el % de cruce es 0.")

RUTA_DB = os.path.join(SALIDA, "aruba.db")
RUTA_SQL = os.path.join(SALIDA, "modelo_estrella.sql")
RUTA_INFORME = os.path.join(SALIDA, "informe_calidad.json")
RUTA_CUARENTENA = os.path.join(SALIDA, "quarantine.json")
ANALYTICS = os.path.join(SALIDA, "analytics")
RUTA_ANALYTICS_READINGS = os.path.join(ANALYTICS, "readings_meteo.jsonl")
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
  hora TEXT PRIMARY KEY, fecha TEXT, anio INTEGER, mes INTEGER, dia INTEGER, hora_dia INTEGER,
  fecha_local TEXT, hora_local INTEGER
);
CREATE TABLE IF NOT EXISTS fact_readings (
  id TEXT PRIMARY KEY, station_id TEXT, hora TEXT, timestamp TEXT, temperature_c REAL,
  humidity_pct REAL, wind_speed_kmh REAL, precipitation_mm REAL, meteo_temp_c REAL
);
CREATE TABLE IF NOT EXISTS fact_events (
  id TEXT PRIMARY KEY, road_id TEXT, type TEXT, severity TEXT, started_at TEXT,
  resolved_at TEXT, latitude REAL, longitude REAL, radius_m REAL, hora TEXT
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
  hora VARCHAR(20) PRIMARY KEY, fecha DATE, anio INT, mes INT, dia INT, hora_dia INT,
  fecha_local DATE, hora_local INT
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
  hora VARCHAR(20),
  FOREIGN KEY (road_id) REFERENCES dim_roads(id),
  FOREIGN KEY (hora) REFERENCES dim_time(hora)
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
def crear_tiempo(cur, horas):
    def filas():
        for hora in horas:
            local = datetime.strptime(hora, "%Y-%m-%dT%H:%M:%SZ") - timedelta(hours=4)
            yield (hora, hora[:10], int(hora[:4]), int(hora[5:7]),
                   int(hora[8:10]), int(hora[11:13]),
                   local.strftime("%Y-%m-%d"), local.hour)
    insertar_lotes(cur, "INSERT OR REPLACE INTO dim_time VALUES (?,?,?,?,?,?,?,?)", filas())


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


# Carga lecturas y escribe el analytics JSONL en un solo recorrido, por lotes
def crear_lecturas(cur, readings, horas):
    sql = "INSERT OR REPLACE INTO fact_readings VALUES (?,?,?,?,?,?,?,?,?)"
    lote, lineas = [], []
    archivo = open(RUTA_ANALYTICS_READINGS, "w", encoding="utf-8")
    try:
        for reading in readings:
            hora = reading["timestamp"][:13] + ":00:00Z"
            lote.append((reading["id"], reading["station_id"], hora,
                         reading["timestamp"], reading["temperature_c"],
                         reading["humidity_pct"], reading["wind_speed_kmh"],
                         reading["precipitation_mm"], reading["meteo_temp_c"]))
            if len(lote) == LOTE:
                cur.executemany(sql, lote)
                lote = []
            acumular_lectura(horas, reading)
            lineas.append(json.dumps(reading, ensure_ascii=False))
            if len(lineas) == LOTE:
                archivo.write("\n".join(lineas) + "\n")
                lineas = []
        if lote:
            cur.executemany(sql, lote)
        if lineas:
            archivo.write("\n".join(lineas) + "\n")
    finally:
        archivo.close()


# Carga los eventos en su tabla de hechos
def crear_eventos(cur, events):
    filas = []
    for event in events:
        filas.append((event["id"], event["road_id"], event["type"], event["severity"],
                      event["started_at"], event["resolved_at"], event["latitude"],
                      event["longitude"], event["radius_m"], hora_de(event["started_at"])))
    insertar_lotes(cur, "INSERT OR REPLACE INTO fact_events VALUES (?,?,?,?,?,?,?,?,?,?)", filas)


def hora_de(fecha):
    return fecha[:13] + ":00:00Z" if fecha else None


def añadir_columnas(cur):
    nuevas = {"dim_time": [("fecha_local", "TEXT"), ("hora_local", "INTEGER")],
              "fact_events": [("hora", "TEXT")]}
    for tabla, columnas in nuevas.items():
        existentes = [fila[1] for fila in cur.execute(f"PRAGMA table_info({tabla})")]
        for nombre, tipo in columnas:
            if nombre not in existentes:
                cur.execute(f"ALTER TABLE {tabla} ADD COLUMN {nombre} {tipo}")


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
    añadir_columnas(cur)
    crear_estaciones(cur, staging["stations"])
    crear_puntos(cur, staging["pois"])
    crear_carreteras(cur, staging["roads"])
    crear_eventos(cur, staging["events"])
    crear_puentes(cur, cruces)
    horas = {}
    crear_lecturas(cur, readings, horas)
    horas_eventos = {hora_de(event["started_at"]) for event in staging["events"]}
    crear_tiempo(cur, (set(horas) | horas_eventos) - {None})
    con.commit()
    con.close()
    return lista_resumen(horas)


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


# Control 1: % de valores no nulos en los campos clave (una pasada por dataset)
def control_completitud(staging):
    resultado = {}
    for nombre, campos in CAMPOS_CLAVE.items():
        filas = staging.get(nombre, [])
        llenos = {campo: 0 for campo in campos}
        total = 0
        for fila in filas:
            total += 1
            for campo in campos:
                if fila.get(campo) not in (None, ""):
                    llenos[campo] += 1
        resultado[nombre] = {campo: porcentaje(llenos[campo], total)
                             for campo in campos}
    return resultado


# Control 2: ids duplicados que quedan en staging (solo se guarda el set)
def control_unicidad(staging):
    resultado = {}
    for nombre, filas in staging.items():
        ids = set()
        total = 0
        for fila in filas:
            ids.add(fila["id"])
            total += 1
        resultado[nombre] = {"filas": total, "ids_unicos": len(ids),
                             "duplicados": total - len(ids)}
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
        # El raw puede venir como recuento (int) o como lista de filas
        bruto = raw[nombre]
        filas_raw = bruto if isinstance(bruto, int) else len(bruto)
        resultado[nombre] = {"raw": filas_raw,
                             "staging": len(staging.get(nombre, [])),
                             "cuarentena": en_cuarentena}
    return resultado


# Acumula una lectura en su hora sin guardar todas las temperaturas
def acumular_lectura(horas, reading):
    hora = reading["timestamp"][:13] + ":00:00Z"
    fila = horas.setdefault(hora, {"hora": hora, "lecturas": 0,
                                   "temp_suma": 0.0, "temp_n": 0,
                                   "meteo_temp_c": None})
    fila["lecturas"] += 1
    temp = reading["temperature_c"]
    if temp is not None and temp == temp:          # temp == temp descarta NaN
        fila["temp_suma"] += temp
        fila["temp_n"] += 1
    fila["meteo_temp_c"] = reading["meteo_temp_c"]


# Acumula lecturas por hora dentro de un lote
def acumular_horas(horas, lote):
    for reading in lote:
        acumular_lectura(horas, reading)


# Pasa el acumulador por hora a la lista que se guarda en analytics
def lista_resumen(horas):
    resumen = []
    for fila in horas.values():
        media_temp = (fila["temp_suma"] / fila["temp_n"]
                      if fila["temp_n"] else None)
        resumen.append({"hora": fila["hora"], "lecturas": fila["lecturas"],
                        "temp_media_c": round(media_temp, 2)
                        if media_temp is not None else None,
                        "meteo_temp_c": fila["meteo_temp_c"]})
    return resumen


# Agrega las lecturas por hora procesando en lotes de 1000
def resumen_horario(readings):
    horas = {}
    for lote in en_lotes(readings):
        acumular_horas(horas, lote)
    return lista_resumen(horas)


# La cuarentena no invalida: solo duplicados y readings sin estación son fallo
def carga_ok(unicidad, fk):
    for dato in unicidad.values():
        if dato["duplicados"] != 0:
            return False
    return fk["readings_sin_station"] == 0


# La cuarentena se cuenta como aviso, no como fallo de la carga
def avisos_de(quarantine):
    if not quarantine:
        return []
    return [str(len(quarantine)) + " en cuarentena"]


# Estado graduado: ok limpio, con_avisos si solo hay cuarentena, fallo si rompe ok
def estado_de(ok, quarantine):
    if not ok:
        return "fallo"
    return "con_avisos" if quarantine else "ok"


# Cuenta todas las filas de staging
def contar_filas(staging):
    total = 0
    for filas in staging.values():
        total += len(filas)
    return total


# Arma el bloque de integración externa del informe
def bloque_integracion(pct_pois, pct_meteo, fuente, fuente_pois, offline=False,
                       error_pois=None, meses_fallidos=None, errores_meteo=None):
    return {"offline": offline,
            "pois_fuente": fuente_pois,
            "pois_error": error_pois,
            "stations_con_poi_500m_pct": pct_pois,
            "readings_con_meteo_pct": pct_meteo,
            "meteo_fuente": fuente,
            "meteo_parcial": bool(meses_fallidos),
            "meteo_meses_fallidos": meses_fallidos or [],
            "meteo_errores": errores_meteo or [],
            "nota_meteo": NOTA_METEO,
            "licencias": {"OpenStreetMap": "ODbL 1.0", "ERA5": "CC BY 4.0"}}


# Construye y guarda el informe con los cinco controles
def crear_informe(raw, staging, quarantine, cruces, pct_pois, pct_meteo,
                  fuente, fuente_pois, offline=False, error_pois=None,
                  meses_fallidos=None, errores_meteo=None, mysql=None):
    unicidad = control_unicidad(staging)
    fk = control_fk(staging, cruces)
    ok = carga_ok(unicidad, fk)
    resumen = {"filas_staging": contar_filas(staging),
               "filas_cuarentena": len(quarantine),
               "ok": ok,
               "avisos": avisos_de(quarantine),
               "estado": estado_de(ok, quarantine)}
    informe = {
        "fecha": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "resumen": resumen,
        "completitud": control_completitud(staging),
        "unicidad": unicidad,
        "rangos": control_rangos(quarantine),
        "fk": fk,
        "recuentos": control_recuentos(raw, staging, quarantine),
        "integracion": bloque_integracion(pct_pois, pct_meteo, fuente, fuente_pois,
                                          offline, error_pois, meses_fallidos,
                                          errores_meteo),
        "mysql": mysql or {"ok": False, "mensaje": "no intentado"},
    }
    guardar_json(RUTA_INFORME, informe)
    return informe


# Guarda los cruces externos y el resumen horario (readings_meteo ya va a JSONL)
def guardar_analytics(cruces, resumen):
    guardar_json(os.path.join(ANALYTICS, "stations_pois.json"), cruces)
    guardar_json(os.path.join(ANALYTICS, "resumen_horario.json"), resumen)
    viejo = os.path.join(ANALYTICS, "readings_meteo.json")
    if os.path.exists(viejo):
        os.remove(viejo)      # el analytics de lecturas ahora es .jsonl


# Ejecuta la carga completa y devuelve el informe de calidad
def guardar_todo(raw, staging, quarantine, cruces, pct_pois, readings, pct_meteo,
                 fuente, fuente_pois, offline=False, error_pois=None,
                 meses_fallidos=None, errores_meteo=None):
    resumen = crear_sqlite(staging, cruces, readings)
    from .mysql_load import cargar_desde_sqlite
    mysql = cargar_desde_sqlite(RUTA_DB, ESQUEMA_MYSQL)
    guardar_esquema_mysql()
    guardar_analytics(cruces, resumen)
    guardar_cuarentena(quarantine)
    return crear_informe(raw, staging, quarantine, cruces, pct_pois,
                         pct_meteo, fuente, fuente_pois, offline, error_pois,
                         meses_fallidos, errores_meteo, mysql)
