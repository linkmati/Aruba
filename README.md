# ArubaProyecto

Pipeline de datos de Aruba: extracción, transformación, integración externa
(OSM + ERA5), carga SQLite con espejo MySQL opcional, analytics y control de
calidad. Todo se ejecuta con **un único comando**, `python -m pipeline` (Tarea 7);
`run_todo.py` se mantiene como alternativa y llama a las mismas funciones.

## Ejecución con el orquestador (Tarea 7)

Un único comando para todo el pipeline, con modo completo o incremental, reanudación y log por
ejecución. Detalle en [`docs/Tarea7_Orquestacion.md`](docs/Tarea7_Orquestacion.md).

```bash
pip install -r requirements.txt
copy .env.example .env                    # Linux/macOS: cp .env.example .env
python -m pipeline --modo completa        # primera carga (necesita VPN)
python -m pipeline --modo incremental     # cargas posteriores: solo lo nuevo
python -m pipeline --modo completa --offline       # sin red: transformación + carga sin OSM/ERA5
python -m pipeline --modo incremental --desde carga  # reanudar tras un fallo
```

## Ejecución con run_todo.py

```bash
python run_todo.py             # pipeline completo (necesita API/VPN)
python run_todo.py --solo-46   # integración y carga desde data/staging, sin red
python run_todo.py --offline   # igual que --solo-46
```

### MySQL real (opcional)

`src/mysql_load.py` espeja el modelo estrella en MySQL después de crear
SQLite. Lee `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_USER`, `MYSQL_PASSWORD` y
`MYSQL_DB` del entorno (defaults `localhost`, `3306`, `root`, `aruba`, `aruba`).
Si no hay servidor, avisa y el pipeline sigue con SQLite como espejo local.
Verificado el 2026-12-10 con `docker compose up -d mysql` (MySQL 8 en
`localhost:3306`): **8.888.178 filas** cargadas (12 `dim_stations`, 1.310
`dim_pois`, 5.507 `dim_roads`, 60.741 `dim_time`, 8.746.620 `fact_readings`,
73.805 `fact_events`, 183 `bridge_stations_pois`). Los timestamps ISO de SQLite
se convierten a `DATETIME` antes de insertar. Para levantarlo:

```bash
copy .env.example .env      # Linux/macOS: cp .env.example .env (compose lee la contraseña de aquí)
docker compose up -d mysql
python -m pipeline --modo completa --offline
```

## Snapshots completos + incrementales

`data2/raw` (carpeta local, fuera del repositorio) trae una extracción **completa** (`20261205T181424Z_bcf795`:
8.973.588 lecturas, 73.805 eventos, 614 POIs, 5.507 vías, 12 estaciones) y una
**incremental** posterior (`20261205T192523Z_d91005`: 168 lecturas nuevas y 7
actualizaciones de eventos). El snapshot final por sí solo no contiene el
histórico: `transform/common.py` usa la última ejecución para los catálogos,
pero `readings` y `events` se leen como **unión de todas las ejecuciones**, de
la más antigua a la más reciente. Q16 deduplica lecturas por
`(station_id, timestamp)` y los eventos se deduplican por `id` quedándose la
última versión. Así el estudio usa el universo completo, no solo el delta.

## Cifras de la ejecución completa (2026-12-10)

| Dataset | Raw | Staging | Cuarentena |
|---|---:|---:|---:|
| stations | 12 | 12 | 0 |
| pois | 614 (+696 OSM) | **1.310** | 0 |
| roads | 5.785 (5.507 + detalle) | 5.507 | 0 |
| readings | **8.973.756** | **8.746.620** | **227.136 (Q16)** |
| events | 73.812 | 73.805 | 0 |

Totales: **8.827.254 filas en staging** y **227.136 en cuarentena** (todas
lecturas duplicadas del mismo instante; no son datos corruptos). Estado
`ok=true`, `estado="con_avisos"` por esa cuarentena, **0 duplicados de id** en
staging, **0 lecturas sin estación**, **0 eventos con `road_id` fuera** y **0
puentes inválidos**. Integración real: 696 POIs de Overpass (1.310 tras
fusionar los 614 locales), **91,67%** de estaciones con POI a <500 m (11/12) y
**100%** de lecturas con meteo ERA5 (8.746.620/8.746.620; 85 tramos mensuales,
2019-12 a 2026-12, sin meses fallidos).

## Datasets versionados

`datasets/` guarda una foto pequeña y honesta del proyecto, inspeccionable sin
VPN. Lo que es completo y lo que es muestra está declarado en
`datasets/MANIFEST.json` (filas, `sha256`, origen, fecha y
`completo_o_muestra` por fichero):

| Fichero | Filas | Estado |
|---|---:|---|
| `stations.json` | 12 | **completo** |
| `pois.json` | 614 | **completo** (solo locales; los 696 OSM fusionados no van aquí) |
| `roads.json` | 5.507 | **completo** (~3,4 MB) |
| `readings_sample.json` | 2.000 | **muestra** de las primeras lecturas |
| `events_sample.json` | 1.000 | **muestra** de los primeros eventos |

Las dimensiones son pequeñas y por eso se versionan enteras. Las series
grandes no: el `readings` completo son 4,3 GB en JSONL (1,9 GB en CSV) y
`events` 60 MB; GitHub rechaza ficheros de más de 100 MB y el repo debe seguir
siendo clonable. De ahí los nombres `_sample` explícitos y el recorte a las
primeras 2.000 lecturas / 1.000 eventos.

Lo completo no desaparece: se regenera con la API por VPN
(`python -m extract.run --modo completa` y `python run_todo.py`) o se consulta
en `data2/` local, fuera del repo. `data/` está ignorado por git; lo que se
versiona aquí es solo la copia curada de `datasets/`. El manifest incluye el
bloque `universo` (12 estaciones, 5.507 vías, 614 POIs, 8.663.436 lecturas,
72.105 eventos de la API), el bloque `data2` y los comandos de reproducción
completa.

## Fuentes externas y raw

- **OSM:** Overpass por espejos (el principal puede banear la IP). Cada
  descarga se guarda cruda en `data/raw/osm/pois_YYYYMMDDTHHMMSSZ.json`; la
  versión normalizada se copia en `data/external/osm_pois.json`. Si todos los
  espejos fallan, se reutiliza esa última descarga real normalizada; solo si no
  existe se usa `data/staging/pois.json` rotulado `muestra_local`.
- **ERA5:** Open-Meteo por tramos mensuales. La respuesta cruda de cada mes se
  guarda en `data/raw/era5/YYYY-MM.json`. Si falla todo, `meteo_*` queda en
  `None`, la fuente es `ERA5_no_disponible` y el porcentaje es 0.

## dim_pois y puentes

Antes de cargar, `fusionar_pois()` mezcla en `staging["pois"]` los POIs OSM
(`id` con prefijo `osm-`, mismo esquema) sin duplicar por `id`. Así todo
`bridge_stations_pois.poi_id` existe en `dim_pois`; el control
`fk.puentes_invalidos` queda en 0. En esta ejecución hay 170 pares
estación-POI a <500 m calculados con los 696 POIs OSM.

## Calidad graduada

`resumen.ok` exige solo `duplicados == 0` y `readings_sin_station == 0`. Una
fila en cuarentena ya no invalida la carga: se informa en `resumen.avisos`
(`["227136 en cuarentena"]`) y `resumen.estado` pasa a `con_avisos`. Si se rompe
la condición dura, `estado` es `fallo`.

## Salidas

- `output/informe_calidad.json`: cinco controles + integración + estado MySQL.
- `output/quarantine.json`: rechazos con `dataset`, `id`, `motivo` y `fila`;
  siempre se escribe, aunque sea `[]`.
- `output/analytics/`: pares stations-POIs, lecturas con meteo (JSONL de
  4,6 GB) y resumen horario (60.741 horas). El JSONL completo y
  `quarantine.json` (176 MB) se generan en disco pero **no se versionan** por
  tamaño; el informe conserva los recuentos y motivos.
- `output/aruba.db`: SQLite que acumula con `INSERT OR REPLACE`.
- `output/modelo_estrella.sql`: esquema exportable a MySQL.

`output/*.db` no se versiona.
