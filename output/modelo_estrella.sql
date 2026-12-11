-- Modelo estrella exportable a MySQL.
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
