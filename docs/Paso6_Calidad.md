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
- `output/modelo_estrella.sql`: esquema exportable a MySQL (sin driver).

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

| Métrica | Valor |
|---|---:|
| Filas en staging | **3112** |
| Filas en cuarentena | **0** |
| Duplicados de `id` | 0 |
| FK readings → stations | 0 |
| FK events → roads | 412 | huérfanos reportados, no borrados |
| Stations con POI <500 m | **41.67%** (5/12) |
| Lecturas con meteo | según red |

El cruce de POIs usa la fuente indicada en `integracion.pois_fuente`:
`OpenStreetMap Overpass` si la descarga funciona, `muestra_local` si no. El
cruce de meteo usa `ERA5_no_disponible` y 0% cuando no hay red. El informe no
presenta medias locales como si fueran externas.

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
python run_todo.py --solo-46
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
- El esquema MySQL es exportable, pero el pipeline no incluye driver MySQL:
  la carga real es SQLite.
