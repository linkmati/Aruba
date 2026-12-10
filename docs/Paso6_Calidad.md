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

## 4. Resultados de la última ejecución local

Ejecución real sobre staging + Overpass (696 POIs) + ERA5 (2026-11):

| Métrica | Valor |
|---|---:|
| Filas en staging | **3808** |
| Filas en cuarentena | **0** |
| `ok` / `estado` | **true / "ok"** |
| Duplicados de `id` | 0 |
| FK readings → stations | 0 |
| FK events → roads | 412 (huérfanos reportados, no borrados) |
| Pois tras fusión | **746** (50 locales + 696 OSM, 0 duplicados) |
| Puentes stations-POIs inválidos | 0 |
| Stations con POI <500 m | **91.67%** (11/12) |
| Lecturas con meteo | **100%** (2000/2000, ERA5) |
| MySQL real | **ok**, 4505 filas en `localhost/aruba` |

La fusión `fusionar_pois()` mete los POIs OSM en `staging["pois"]` antes de
cargar, así que `bridge_stations_pois.poi_id` siempre existe en `dim_pois`.
El cruce de POIs usa la fuente indicada en `integracion.pois_fuente`:
`OpenStreetMap Overpass` si la descarga funciona (o si se reutiliza la última
descarga real cacheada), `muestra_local` si no. El cruce de meteo usa
`ERA5_no_disponible` y 0% cuando no hay red. El informe no presenta medias
locales como si fueran externas.

En esta ejecución (2026-12-10) sí hubo MySQL real: el daemon de Docker Desktop
no estaba activo al inicio, se abrió la app, `docker compose up -d mysql`
levantó MySQL 8 y `docker compose exec mysql mysqladmin ping` confirmó
readiness (el servicio no define healthcheck en compose). `docker compose ps`
muestra `aruba_upstream-mysql-1` con servicio `mysql`. El espejo cargó **4505
filas** y `mysql.ok=true` en el informe:

| Tabla | Filas |
|---|---:|
| `dim_stations` | 12 |
| `dim_pois` | 746 |
| `dim_roads` | 50 |
| `dim_time` | 514 |
| `fact_readings` | 2000 |
| `fact_events` | 1000 |
| `bridge_stations_pois` | 183 |

Los 412 eventos con `road_id` fuera de la muestra local no son un error de
carga: `events` trae más carreteras que el recorte de `roads`. El control FK los
cuenta, el informe los expone y ninguna fase los elimina. Si se necesita FK
perfecta, hay que ampliar `roads`, no borrar eventos.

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

- La muestra local de POIs es parcial; el porcentaje depende de la fuente.
- Si no hay red, OSM se rotula como `muestra_local` y ERA5 queda en 0%.
- `readings` se lee en streaming por chunks de 100.000 (`transform/common.py`) y se
  guarda en JSONL y se recorre por streaming; los analytics de
  lecturas también se escriben en JSONL por lotes de 1.000 inserts (`src/load.py`). El resto de datasets pequeños
  se cargan en memoria. Para 8.6M de lecturas el límite restante es el JSON de
  `raw` en la ejecución completa, no la fase de carga.
- El esquema MySQL es exportable y `src/mysql_load.py` intenta la carga real
  con `mysql-connector-python` (dependencia opcional, import lazy). Sin
  servidor, avisa y la carga queda en SQLite; `docker compose up` levanta
  MySQL 8 con la base `aruba`.
