# Paso 4 — Integración de fuentes externas

## 1. Objetivo y alcance

Incorporar fuentes públicas al pipeline de Aruba, definir una clave de unión
espacial y temporal, resolver las diferencias de granularidad y medir qué
porcentaje de registros cruza correctamente. La implementación está en
`src/integrate_external.py` y se orquesta con `src/run_pipeline.py`.

Fuentes integradas:

1. **OpenStreetMap POIs + Roads** (muestras locales de la Fase 1) como fuente
   principal.
2. **Open-Meteo ERA5 Archive API** como fuente secundaria.
3. Las muestras de la API de estaciones de la Fase 1 como datos internos que
   se enriquecen.

## 2. Licencias y condiciones de uso

| Fuente | Licencia | Atribución | Condiciones |
|---|---|---|---|
| OSM POIs + Roads | ODbL 1.0 | © OpenStreetMap contributors | Atribución visible. Share-alike: si se distribuye una base derivada, debe hacerse bajo ODbL 1.0. |
| Open-Meteo ERA5 | CC BY 4.0 | ERA5 © Copernicus Climate Change Service (C3S/ECMWF), vía Open-Meteo | Atribución obligatoria. API gratuita para uso no comercial; sin endorsement. |
| API de estaciones (Fase 1) | Uso académico | Proyecto Big Data I | Muestras internas; no redistribuir fuera del aula. |

El informe `output/integration_report.json` incluye un bloque `sources` con
licencia, atribución y condiciones. La misma atribución aparece en el README
y en el informe Markdown generado.

## 3. Arquitectura de la integración

```text
staging/stations ─┐
staging/pois ─────┴─> haversine + buffer ──> stations enriquecidas
staging/events ───┐
staging/roads ────┴─> snap punto-polilínea ─> events enriquecidos
staging/readings ─┐
ERA5 horario ─────┴─> floor hora UTC ──────> readings enriquecidas
                                            + agregados estación-hora
```

La integración **no modifica** los campos originales. Agrega campos nuevos:

- Estaciones: `poi_count_within_primary_buffer`, `poi_counts_by_radius`,
  `nearest_poi_id`, `nearest_poi_name`, `nearest_poi_distance_m`.
- Eventos: `road_id_integrated`, `road_id_source` (`existing` / `snapped` /
  `none`), `road_snap_distance_m`, `road_link`.
- Lecturas: `hour_utc`, `local_hour`, `weather_matched`,
  `temperature_2m_era5`, `precipitation_mm_era5`.

## 4. Claves de unión

### 4.1 Espacial: estaciones ↔ POIs

Se usa la distancia **haversine** entre el punto de la estación y el punto del
POI. El buffer principal es de **250 m** y se calculan sensibilidades a 50,
100, 250 y 500 m. La granularidad es punto contra punto.

Para cada estación se guarda el POI más cercano (aunque esté fuera del
buffer), el número de POIs por radio y los identificadores de los POIs dentro
del buffer principal.

### 4.2 Espacial: eventos ↔ carreteras

Las carreteras son **líneas**. Para cada evento sin `road_id` se calcula la
distancia mínima del centroide del evento a cada segmento de la polilínea OSM
(proyección local equirectangular, precisa a escala urbana). Se asigna la
carretera más cercana si la distancia es menor o igual al umbral principal de
**500 m**. La sensibilidad se evalúa a 50, 150, 500 y 1000 m.

Reglas:

- Si el evento ya trae `road_id`, se conserva y se marca `existing`; no se
  sobrescribe.
- Si `road_id` es nulo y hay una carretera dentro del umbral, se marca
  `snapped` y se guarda la distancia.
- Si no hay carretera dentro del umbral, se marca `none`.
- El radio del evento no se intersecta con la polilínea: se usa el centroide.
  Es una limitación documentada y una mejora futura.

### 4.3 Temporal: lecturas ↔ ERA5

Las lecturas llegan cada 5 minutos. La clave de unión es la **hora UTC**:

```text
hour_key = floor_hour_utc(reading.timestamp)
hour_key == weather.timestamp
```

Zona horaria: **America/Aruba es UTC-4 todo el año**, sin horario de verano.
Open-Meteo se consulta con `timezone=UTC`. Por tanto:

```text
2026-11-07T01:35:00Z  -> hora UTC 2026-11-07T01:00:00Z
                      -> hora local 2026-11-06T21:00-04:00
```

La celda ERA5 solicitada (12.52, -70.03) tiene una resolución de ~0.25°
(~25 km), suficiente para cubrir toda Aruba; no hay variación espacial
interna en la fuente meteorológica.

### 4.4 Resolución de granularidad

| Dimensión | Fuente A | Fuente B | Resolución aplicada |
|---|---|---|---|
| Temporal | Lecturas cada 5 min | ERA5 horario | Join por hora UTC + agregación estación-hora (media de temperatura, suma de precipitación) |
| Espacial | Estaciones y POIs (punto) | Carreteras (línea) | Buffer haversine punto-punto y snap punto-polilínea |
| Espacial | Eventos (punto + radio) | Carreteras (línea) | Snap del centroide; radio no intersectado |
| Espacial | Aruba (isla) | ERA5 celda ~25 km | Una sola celda para toda la isla |

El pipeline genera dos vistas temporales:

1. **Registro a registro:** cada lectura hereda la hora ERA5 (2000 filas).
2. **Agregado estación-hora:** media/suma de las lecturas de 5 min para
   comparar con ERA5 (168 pares estación-hora en la última ejecución).

## 5. Fuente secundaria: Open-Meteo ERA5

Endpoint de referencia:

```text
https://archive-api.open-meteo.com/v1/era5
  ?latitude=12.52
  &longitude=-70.03
  &start_date=2024-01-01
  &end_date=2024-01-07
  &hourly=temperature_2m,precipitation
```

El enunciado muestra el rango 2024-01-01 a 2024-01-07 como ejemplo. La
implementación calcula el rango real a partir del mínimo y máximo timestamp de
las lecturas cargadas. En la última ejecución fueron 2026-11-07 a 2026-11-10,
y la API devolvió 96 filas horarias reales.

Cadena de transporte (sin dependencias obligatorias):

1. `urllib` de la biblioteca estándar.
2. `requests` si está instalado (usa certificados propios).
3. `curl` del sistema.
4. **Fallback sintético determinista** si todo falla o si se usa
   `--offline`.

El fallback se marca con `source = synthetic-fallback`, guarda el motivo en
`fallback_reason` y genera un ciclo diurno con ruido reproducible (semilla
fija) y lluvia dispersa. Permite ejecutar y validar el pipeline sin internet,
pero no sustituye observaciones reales.

## 6. Resultados del cruce (última ejecución)

### 6.1 Estaciones ↔ POIs

| Buffer | Pares estación-POI | Estaciones con POI | % estaciones |
|---:|---:|---:|---:|
| 50 m | 0 | 0/12 | 0,0% |
| 100 m | 0 | 0/12 | 0,0% |
| 250 m (principal) | — | 4/12 | **33,3%** |
| 500 m | — | 5/12 | 41,7% |

La muestra local contiene 50 de 614 POIs, por lo que el porcentaje es una
cota inferior.

### 6.2 Eventos ↔ carreteras

| Umbral | Eventos sin `road_id` con snap | % de candidatos |
|---:|---:|---:|
| 50 m | 1 | 0,17% |
| 150 m | 14 | 2,39% |
| 500 m (principal) | 67 | **11,45%** |
| 1000 m | 188 | 32,14% |

- Eventos en staging: 588 (1000 en raw; 412 en cuarentena por FK).
- Ya tenían `road_id`: 3.
- Candidatos sin carretera: 585.
- Snap ≤500 m: 67; sin carretera: 518.
- Cobertura final: 70/588 = **11,9%** del staging; 70/1000 = 7,0% del raw.

El snap es conservador porque la muestra local solo incluye 50 de 60
carreteras y los eventos están dispersos por toda la isla (mediana de
distancia a la carretera más cercana: ~1,5 km).

### 6.3 Lecturas ↔ ERA5

- Lecturas totales: 2000.
- Con hora ERA5: **2000/2000 (100%)**.
- Con temperatura ERA5 no nula: 2000/2000.
- Filas horarias: 96.
- Pares estación-hora comparados: 168.
- Sesgo de temperatura (observado − ERA5): **−2,0 °C**.
- MAE de temperatura: **3,09 °C**.
- Precipitación media por estación-hora: 0,417 mm observada vs 0,093 mm ERA5.

La diferencia de temperatura es plausible: las estaciones están a nivel de
suelo y ERA5 representa una celda media de ~25 km; además la muestra cubre
pocos días.

## 7. Porcentajes de cruce y su definición

- **% estaciones con POI:** estaciones con al menos un POI dentro del buffer
  principal / total de estaciones en staging.
- **% eventos con carretera:** eventos con `road_id` original o asignado por
  snap / total de eventos en staging (y también calculado sobre el raw).
- **% lecturas con meteo horaria:** lecturas cuya hora UTC existe en la serie
  ERA5 / total de lecturas en staging.

## 8. Ejecución y salidas

```bash
cd BigData/ArubaProyecto
python3 src/run_pipeline.py
```

Salidas del Paso 4:

- `output/integration_report.json`: informe completo con fuentes, licencias,
  claves, parámetros, resultados y salidas.
- `output/integration_report.md`: versión legible con tablas.
- `output/layers/analytics/stations.json`, `events.json`, `readings.json`,
  `weather_hourly.json`: datos enriquecidos.
- `output/layers/raw|staging/*.json`: capas previas para trazabilidad.

## 9. Limitaciones y mejoras

- Muestras parciales de POIs (50/614) y carreteras (50/60).
- Snap por centroide; no se intersecta el radio del evento.
- Una sola celda ERA5 para Aruba.
- El fallback sintético no representa el clima real.
- Mejoras: descargar la dimensión completa de carreteras, intersección
  geometría/radio, buffer de POIs con índice espacial y series ERA5 de más
  días para robustecer la comparación.
