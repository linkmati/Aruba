# Paso 6 — Calidad automatizada

## 1. Objetivo y archivos reales

Ejecutar controles automáticos en cada carga, guardar los rechazos con su
motivo y escribir un informe con cifras reales. Los controles están en
`src/load.py` y se orquestan desde `run_todo.py` (fase 4).

Archivos que produce cada ejecución:

- `output/informe_calidad.json`: los cinco controles y el bloque de integración.
- `output/quarantine.json`: **siempre** se escribe, aunque sea `[]`.
- `output/analytics/`: cruces y resumen horario.
- `output/aruba.db`: SQLite que acumula con `INSERT OR REPLACE`.
- `output/modelo_estrella.sql`: esquema exportable a MySQL.
- MySQL real: `src/mysql_load.py` espeja el estrella con
  `mysql-connector-python` (opcional, import lazy); sin servidor avisa y sigue
  con SQLite. Los timestamps ISO de SQLite (`...T...Z`) se normalizan a
  `YYYY-MM-DD HH:MM:SS` antes del `INSERT` porque MySQL `DATETIME` no acepta
  la `Z`.

## 2. Los cinco controles

### 2.1 Completitud

`control_completitud()` recorre `CAMPOS_CLAVE` y calcula el porcentaje de
valores no nulos por campo. Los campos se definen en `src/load.py` para
stations, pois, roads, readings y events.

### 2.2 Unicidad

`control_unicidad()` cuenta filas, ids únicos y duplicados por dataset. El
detalle queda en `output/informe_calidad.json` dentro de `unicidad`.

### 2.3 Rangos y cuarentena

`control_rangos()` agrupa la cuarentena por el prefijo de `motivo`. La
cuarentena se lee de `data/cuarentena/<dataset>.csv` en `run_todo.py`, se
marca con su `dataset` y se escribe completa en `output/quarantine.json` con
los campos `dataset`, `id`, `motivo` y `fila`.

Una fila en cuarentena **no** invalida la carga. `carga_ok()` solo exige
`duplicados == 0` y `readings_sin_station == 0`; la cuarentena se publica en
`resumen.avisos` (`["N en cuarentena"]`) y `resumen.estado` pasa a
`con_avisos`. `estado` es `ok` sin avisos y `fallo` si se rompe la condición
dura.

### 2.4 Integridad referencial

`control_fk()` comprueba:

- `readings.station_id` existe en stations.
- `events.road_id`, cuando no es nulo, existe en roads.
- Cada par del puente stations-POIs tiene sus dos extremos.

El resultado va en el bloque `fk` del informe. Una referencia no resoluble se
reporta; no se borra la fila en silencio. En la última ejecución,
`events_road_no_encontrado=412`: 412 eventos apuntan a carreteras que no están
en la muestra local de `roads`. Se dejan en `fact_events` y se reportan; no se
borran para no perder eventos reales.

### 2.5 Recuentos entre capas

`control_recuentos()` compara raw, staging y cuarentena por dataset. En
`--solo-46` el raw es el propio staging, porque no se reextrae.

## 3. Cuarentena siempre escrita

`guardar_cuarentena()` se llama al final de `guardar_todo()` y escribe
`output/quarantine.json` incluso con cero rechazos:

```json
[]
```

Cuando hay rechazos, cada elemento conserva la fila original:

```json
{
  "dataset": "events",
  "id": "a3bde2ff-...",
  "motivo": "integridad_referencial:events.road_id",
  "fila": { "...": "registro original" }
}
```

Así el archivo existe en todas las ejecuciones y se puede auditar o reprocesar.

## 4. Resultados de la última ejecución local (datos completos)

Ejecución real sobre la raw completa (snapshot bulk + incremento), Overpass
(696 POIs) y ERA5 (85 tramos mensuales, 2019-12 a 2026-12):

| Métrica | Valor |
|---|---:|
| Filas en staging | **8.827.254** |
| Filas en cuarentena | **227.136** (Q16) |
| `ok` / `estado` | **true / "con_avisos"** |
| Duplicados de `id` | 0 |
| FK readings → stations | 0 |
| FK events → roads | 0 |
| Pois tras fusión | **1.310** (614 locales + 696 OSM, 0 duplicados) |
| Puentes stations-POIs inválidos | 0 |
| Stations con POI <500 m | **91,67%** (11/12) |
| Lecturas con meteo | **100%** (8.746.620/8.746.620, ERA5) |
| MySQL real | **ok**, 8.888.178 filas en `localhost/aruba` |

La cuarentena son 227.136 lecturas repetidas (misma estación y timestamp) que
llegan duplicadas en la raw; Q16 conserva la primera y publica el resto en
`quarantine.json`. No invalidan la carga, por eso `estado="con_avisos"`. Los 7
eventos repetidos entre snapshots se deduplican por `id` antes de staging.

La fusión `fusionar_pois()` mete los POIs OSM en `staging["pois"]` antes de
cargar, así que `bridge_stations_pois.poi_id` siempre existe en `dim_pois`.
El cruce de POIs usa la fuente indicada en `integracion.pois_fuente`:
`OpenStreetMap Overpass` si la descarga funciona (o si se reutiliza la última
descarga real cacheada), `muestra_local` si no. El cruce de meteo usa
`ERA5_no_disponible` y 0% cuando no hay red. El informe no presenta medias
locales como si fueran externas.

En esta ejecución (2026-12-10) sí hubo MySQL real: `docker compose up -d mysql`
levantó MySQL 8 y `docker compose exec mysql mysqladmin ping` confirmó
readiness. El espejo cargó **8.888.178 filas** y `mysql.ok=true` en el informe:

| Tabla | Filas |
|---|---:|
| `dim_stations` | 12 |
| `dim_pois` | 1.310 |
| `dim_roads` | 5.507 |
| `dim_time` | 60.741 |
| `fact_readings` | 8.746.620 |
| `fact_events` | 73.805 |
| `bridge_stations_pois` | 183 |

`fk.events_road_no_encontrado=0`: con las 5.507 vías completas todos los
`road_id` de events existen. El control sigue contando cualquier huérfano y lo
reporta; no se borran filas en silencio.

## 5. Acumulación de la base

`crear_sqlite()` ya no borra tablas. Cada carga usa `INSERT OR REPLACE` por
clave primaria y un índice único en `bridge_stations_pois`, de modo que las
filas nuevas se acumulan y las repetidas se actualizan. `output/*.db` está en
`.gitignore` para no versionar la base.

## 6. Ejecución

```bash
git clone https://github.com/linkmati/Aruba
cd Aruba
docker compose up -d          # MySQL 8 opcional en localhost:3306
python run_todo.py --solo-46
python run_todo.py --offline
python run_todo.py
```

## 7. Limitaciones

- La raw trae snapshots incrementales: `readings` y `events` se leen como unión
  de todas las ejecuciones (de la más antigua a la última) y se deduplican
  (Q16 por estación+timestamp; events por `id` con la última versión).
- `readings` se lee en streaming por chunks de 100.000 (`transform/common.py`),
  se guarda en JSONL y se recorre por streaming; los analytics de lecturas
  también se escriben en JSONL por lotes de 1.000 inserts (`src/load.py`). El
  resto de datasets pequeños se cargan en memoria.
- Con el universo completo, `quarantine.json` ocupa 176 MB y
  `analytics/readings_meteo.jsonl` 4,6 GB; se generan en disco pero no se
  versionan. El informe guarda los recuentos y motivos.
- El esquema MySQL es exportable y `src/mysql_load.py` intenta la carga real
  con `mysql-connector-python` (dependencia opcional, import lazy). Sin
  servidor, avisa y la carga queda en SQLite; `docker compose up` levanta
  MySQL 8 con la base `aruba`.
