# Paso 4 — Integración de fuentes externas

## 1. Objetivo y archivos reales

Cruzar los datos internos de Aruba con dos fuentes externas y medir cuánto
cruza de verdad. Toda la integración vive en `src/transform.py` y se orquesta
desde `run_todo.py` (fase 3). No hay módulos intermedios ni capas paralelas.

Fuentes:

1. **OpenStreetMap (POIs)** por descarga real a Overpass.
2. **Open-Meteo ERA5 Archive** por descarga real por tramos mensuales.
3. Los datos de `data/staging/` como fuente interna.

## 2. Licencias

| Fuente | Licencia | Atribución |
|---|---|---|
| OpenStreetMap | ODbL 1.0 | © OpenStreetMap contributors |
| Open-Meteo ERA5 | CC BY 4.0 | ERA5 © Copernicus (C3S/ECMWF), vía Open-Meteo |
| Datos internos | Uso académico | Proyecto Big Data I |

`output/informe_calidad.json` guarda estas licencias en
`integracion.licencias` junto con la fuente realmente usada.

## 3. POIs: Overpass real o muestra rotulada

`descargar_pois_osm()` lanza una consulta Overpass de `amenity` dentro del
recuadro de Aruba (`12.2,-70.2,12.7,-69.8`), con timeout de 40 s y espejos de
respaldo. Si responde, `normalizar_pois_osm()` convierte los nodos al contrato de
`pois`, guarda la respuesta cruda en
`data/raw/osm/pois_YYYYMMDDTHHMMSSZ.json` y una copia normalizada en
`data/external/osm_pois.json`.

Si Overpass falla, `cargar_pois()` reutiliza la última descarga real
normalizada en `data/external/osm_pois.json` (misma fuente OpenStreetMap); solo
si ese caché no existe usa `data/staging/pois.json` y lo rotula
**`muestra_local`**, nunca como OpenStreetMap. La fuente y el texto del error
quedan escritos en `integracion.pois_fuente` y `integracion.pois_error` del
informe. Con `--offline` o `--solo-46` no se llama a Overpass en absoluto.

## 4. Claves de unión

### 4.1 Estaciones ↔ POIs

`distancia_metros()` aplica haversine punto-punto. `cruzar_estacion()` une
cada estación con los POIs a menos de **500 m** y guarda la distancia. El
resultado son pares `station_id`/`poi_id` que se cargan en
`bridge_stations_pois` y en `output/analytics/stations_pois.json`.

### 4.2 Lecturas ↔ ERA5

`index_meteo()` parte el rango de lecturas en tramos de un mes con
`tramos_mensuales()` y pide cada tramo con `pedir_meteo()` y `timeout=15`.
`indexar_meteo()` indexa la respuesta por hora UTC y `agregar_meteo()` añade
`meteo_temp_c`, `meteo_humedad_pct` y `meteo_lluvia_mm` a cada lectura.

Si todos los tramos fallan, la fuente es **`ERA5_no_disponible`**, los campos
`meteo_*` quedan en `None` y el porcentaje real es **0**. No se rellena con
medias locales ni con datos sintéticos. Si falla solo una parte, la fuente es
**`Open-Meteo ERA5 (parcial)`**, `integracion.meteo_parcial` queda en `true` y
`integracion.meteo_meses_fallidos` lista los meses que no respondieron. Cada
error de red se guarda con su tramo en `integracion.meteo_errores`.

## 5. Resultados de la última ejecución local (datos completos)

Staging comprobado: **8.827.254 filas** (12 estaciones, **1.310 POIs** tras
fusionar 696 OSM + 614 locales, **5.507 carreteras**, **8.746.620 lecturas** y
**73.805 eventos**). Cuarentena: **227.136** lecturas duplicadas (regla Q16,
misma estación y timestamp).

| Cruce | Resultado local | Nota |
|---|---:|---|
| Stations con POI <500 m | **91,67%** (11/12) | 696 POIs de Overpass |
| Lecturas con meteo | **100%** (8.746.620/8.746.620) | ERA5 2019-12 a 2026-12 (85 tramos, 0 fallidos) |

Si Overpass no responde, el porcentaje se recalcula con el catálogo local (614
POIs) y el informe siempre indica cuál se usó. El porcentaje de meteo no se
inventa: se lee de la descarga real o queda en 0 con `ERA5_no_disponible`.
Cada descarga externa queda además cruda en `data/raw/osm/` y `data/raw/era5/`.

El informe deja `fk.events_road_no_encontrado=0`: con las 5.507 carreteras
completas todos los `road_id` de events existen. Si alguno no existiera se
reportaría sin borrar la fila (ver Paso 6).

## 6. Salidas reales

- `output/analytics/stations_pois.json`: pares estación-POI y distancias.
- `output/analytics/readings_meteo.jsonl`: lecturas con sus campos de meteo,
  escritas por lotes para no duplicar la lista en memoria.
- `output/analytics/resumen_horario.json`: agregado por hora UTC.
- `output/informe_calidad.json`: bloque `integracion` con `pois_fuente`,
  `meteo_fuente`, porcentajes y licencias.
- `output/quarantine.json`: cuarentena (vacía `[]` si no hay rechazos).
- `data/raw/osm/pois_YYYYMMDDTHHMMSSZ.json`: respuesta cruda de Overpass.
- `data/raw/era5/YYYY-MM.json`: respuesta cruda mensual de Open-Meteo.
- `data/external/osm_pois.json`: copia normalizada de la última descarga.

## 7. Ejecución

```bash
git clone https://github.com/linkmati/Aruba
cd Aruba
python run_todo.py --solo-46   # usa data/staging y NO usa red (offline)
python run_todo.py --offline   # igual: sin extract ni Overpass/ERA5
python run_todo.py             # extract + transform + integración + carga
```

`--solo-46` y `--offline` usan `data/staging`: POIs locales, meteo en
`None` y fuente `ERA5_no_disponible (offline)`. Si no existe staging, el modo
offline avisa y no llama a la API. Así la corrección se puede repetir sin red
y sin depender de Overpass/Open-Meteo.

## 8. Limitaciones

- El catálogo local de POIs es una foto del snapshot; el cruce externo usa los
  696 POIs de Overpass descargados en esta ejecución.
- Una sola celda ERA5 (~25 km) cubre toda la isla.
- Si no hay red, OSM se rotula como muestra y ERA5 queda no disponible; el
  pipeline no disfraza ninguna de las dos cosas.
- `readings` se escribe en JSONL y `agregar_meteo()` es un generador: la carga
  consume fila a fila y escribe `readings_meteo.jsonl` por lotes (4,6 GB con
  las 8,75M lecturas). Los datasets pequeños siguen en JSON en memoria.
