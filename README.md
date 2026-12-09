# ArubaProyecto

Pipeline de datos de Aruba: extracción, transformación, integración externa y
carga SQLite con esquema exportable a MySQL.

## Ejecución

```bash
python run_todo.py             # pipeline completo
python run_todo.py --solo-46   # solo integración y carga desde data/staging
```

## Muestra y streaming

La muestra local trae **2000 lecturas y 1000 eventos**, suficiente para la
práctica. El código no depende de ese tamaño: `src/load.py` inserta por lotes
de 1000 (`en_lotes`/`insertar_lotes`) en `crear_lecturas`, `crear_tiempo` y
`resumen_horario`, y `src/transform.py` indexa la meteo por tramos mensuales.
Con archivos mayores el contrato JSON no cambia.

## Fuentes externas

- **OSM:** descarga real por Overpass (`amenity`, recuadro de Aruba, timeout
  20 s) guardada en `data/external/osm_pois.json`. Si falla, se usa
  `data/staging/pois.json` rotulado como `muestra_local`, no como
  OpenStreetMap. La fuente real queda en `output/informe_calidad.json`.
- **ERA5:** Open-Meteo por tramos de un mes, timeout 15 s por tramo. Si falla
  todo, `meteo_*` queda en `None`, la fuente es `ERA5_no_disponible` y el
  porcentaje es 0; no se usan medias locales como si fueran externas.

## Salidas

- `output/informe_calidad.json`: cinco controles de calidad + integración.
- `output/quarantine.json`: rechazos con `dataset`, `id`, `motivo` y `fila`;
  se escribe siempre, aunque sea `[]`.
- `output/analytics/`: pares stations-POIs, readings con meteo y resumen horario.
- `output/aruba.db`: SQLite que **acumula** con `INSERT OR REPLACE`.
- `output/modelo_estrella.sql`: esquema exportable a MySQL (la carga real es
  SQLite; no hay driver MySQL en el pipeline).

`output/*.db` no se versiona.
