# ArubaProyecto

Pipeline de datos de Aruba: extracción, transformación, integración externa
(OSM + ERA5), carga SQLite con espejo MySQL opcional, analytics y control de
calidad. Todo se orquesta con `run_todo.py`.

## Ejecución

```bash
python run_todo.py             # pipeline completo (necesita API/VPN)
python run_todo.py --solo-46   # integración y carga desde data/staging, sin red
python run_todo.py --offline   # igual que --solo-46
```

### MySQL real (opcional)

`src/mysql_load.py` intenta espejar el modelo estrella en MySQL después de
crear SQLite. Lee `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_USER`, `MYSQL_PASSWORD` y
`MYSQL_DB` del entorno (defaults `localhost`, `3306`, `root`, `aruba`, `aruba`).
Si no hay servidor, imprime un mensaje claro y el pipeline sigue con SQLite
como espejo local. Para levantarlo:

```bash
docker compose up -d
python run_todo.py --solo-46
```

## Universo vs ejecución cargada

La API de la VPN no estaba disponible en esta ejecución (no hubo
`API_BASE_URL` accesible), así que no se reextrajo: se usó el staging versionado
y las descargas externas reales que sí respondieron.

| Dataset | Universo real de la API | Cargado aquí |
|---|---:|---:|
| stations | 12 | 12 |
| roads | 5507 | 50 (muestra de staging) |
| pois | 614 | 746 (50 locales + 696 OSM) |
| readings | 8.66M | 2000 |
| events | 72.1k | 1000 |

Cifras de la última ejecución real (`python` sobre staging + Overpass + ERA5):
3808 filas en staging, 0 en cuarentena, 0 duplicados, 0 readings sin estación,
91.67% de estaciones con POI a <500 m (11/12), 100% de lecturas con meteo
(2000/2000, ERA5 2026-11) y 412 eventos con `road_id` fuera de la muestra de 50
vías (se reportan, no se borran). El límite de 8.66M lecturas es de streaming:
`src/load.py` inserta por lotes de 1000.

## Fuentes externas y raw

- **OSM:** Overpass por espejos (el principal puede banear la IP). Cada
  descarga se guarda cruda en `data/raw/osm/pois_YYYYMMDDTHHMMSSZ.json`; la
  versión normalizada se copia en `data/external/osm_pois.json`. Si todos los
  espejos fallan, se usa `data/staging/pois.json` rotulado `muestra_local`.
- **ERA5:** Open-Meteo por tramos mensuales. La respuesta cruda de cada mes se
  guarda en `data/raw/era5/YYYY-MM.json`. Si falla todo, `meteo_*` queda en
  `None`, la fuente es `ERA5_no_disponible` y el porcentaje es 0.

## dim_pois y puentes

Antes de cargar, `fusionar_pois()` mezcla en `staging["pois"]` los POIs OSM
(`id` con prefijo `osm-`, mismo esquema) sin duplicar por `id`. Así todo
`bridge_stations_pois.poi_id` existe en `dim_pois`; el control
`fk.puentes_invalidos` queda en 0.

## Calidad graduada

`resumen.ok` exige solo `duplicados == 0` y `readings_sin_station == 0`. Una
fila en cuarentena ya no invalida la carga: se informa en `resumen.avisos`
(`["N en cuarentena"]`) y `resumen.estado` pasa a `con_avisos`. Si se rompe la
condición dura, `estado` es `fallo`.

## Salidas

- `output/informe_calidad.json`: cinco controles + integración + estado MySQL.
- `output/quarantine.json`: rechazos con `dataset`, `id`, `motivo` y `fila`;
  siempre se escribe, aunque sea `[]`.
- `output/analytics/`: pares stations-POIs, lecturas con meteo (JSONL) y
  resumen horario.
- `output/aruba.db`: SQLite que acumula con `INSERT OR REPLACE`.
- `output/modelo_estrella.sql`: esquema exportable a MySQL.

`output/*.db` no se versiona.
