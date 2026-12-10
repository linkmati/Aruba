# Tabla de trazabilidad: Fase 1 → Tarea 3 (Transformación)

Cada problema de calidad detectado en la Fase 1 se relaciona con la regla implementada y la
función donde se aplica. Los registros que no superan una regla no se borran: se guardan en
`data/cuarentena/<dataset>.csv` con las columnas `regla_id` y `motivo`.

| ID | Problema detectado en la Fase 1 | Dataset | Regla implementada | Tratamiento | Módulo / función |
|---|---|---|---|---|---|
| Q01 | El listado paginado de /roads repite 278 vías y omite otras 278 | roads | Se juntan el listado y las vías recuperadas con /roads/{id} y se deja una fila por `id` | Deduplicar | `roads.cargar_roads`, `roads.limpiar_roads` |
| Q02 | La geometría viene en [lat, lon] en roads y en [lon, lat] en events | roads, events | Se convierte a WKT, siempre en orden (lon lat) | Normalizar | `common.a_wkt` |
| Q03 | 61 tramos (1,1 %) empiezan y acaban en el mismo punto | roads | `flag_degenerado` = True | Marcar (no se borran) | `roads.limpiar_roads` |
| Q04 | Calles residenciales con límite de hasta 80 km/h | roads | `flag_velocidad_atipica` = True si residencial y > 50 km/h | Marcar | `roads.limpiar_roads` |
| Q05 | Dirección vacía en el 72,1 % de los POIs | pois | Textos vacíos o solo espacios → NULL | Normalizar nulos | `pois.limpiar_pois` |
| Q06 | Capacidad nula en el 99,5 % de los POIs; unidad no documentada | pois | Se conserva como entero nulo y se añade `tiene_capacidad` | Documentar y marcar | `pois.limpiar_pois` |
| Q07 | El 58 % de los eventos no trae `road_id` | events | `road_id` inexistente en roads → NULL; `metodo_union` = "road_id" o "proximidad" | Marcar método de unión | `events.limpiar_events` |
| Q08 | `resolved_at` parece una duración prevista, no un cierre real; 9 con fecha futura | events | Se renombra a `fin_estimado`; `flag_fin_futuro` si es posterior a la extracción | Renombrar y marcar | `events.limpiar_events` |
| Q09 | Zona horaria dudosa (temperatura máxima a las 02:00, UV de noche) | readings, events | Fechas a UTC + columna `_aruba` (UTC−4, sin horario de verano); `flag_zona_horaria_dudosa`; fecha no válida → cuarentena | Normalizar a UTC, sin corregir hasta confirmarlo con el cliente | `common.a_utc`, `readings.limpiar_readings`, `events.limpiar_events` |
| Q10 | Valores que podrían salir de rangos físicos | readings | Cada variable dentro de su rango (p. ej. humedad 0-100 %, UV 0-15) | Cuarentena | `readings.limpiar_readings` (diccionario `RANGOS`) |
| Q11 | Coordenadas que deben caer dentro de Aruba (lat 12,2-12,7; lon −70,2 a −69,8) | todos | Coordenadas fuera del recuadro o vacías | Cuarentena | `common.fuera_de_aruba` |
| Q12 | Las lecturas dependen de `station_id` (FK a stations) | readings | `station_id` que no existe en stations | Cuarentena | `readings.limpiar_readings` |
| Q13 | /events/{id} no da el historial de estados del evento | events | Historial SCD tipo 2: hash por versión, `valido_desde`, `valido_hasta`, `es_actual` | Versionar | `events.actualizar_historial` |
| Q14 | `district` es un enum de 6 valores | stations | Distrito fuera de la lista | Cuarentena | `stations.limpiar_stations` |
| Q15 | `type` (10 valores) y `severity` (4 valores) son enums | events | Valor fuera de la lista | Cuarentena | `events.limpiar_events` |
| Q16 | Lecturas de abril de 2026 duplicadas con valores distintos (detectadas en la extracción) | readings | Una lectura por estación y momento en todo el conjunto, también entre lotes; la repetida va a cuarentena | Cuarentena | `readings.limpiar_readings` |
## Problemas resueltos en otras tareas

| Problema de la Fase 1 | Dónde se resuelve |
|---|---|
| Límite silencioso de 1.000 filas en readings y events | Extracción (`extract/timeseries.py`): `limit=10000` y ventanas que se parten en dos si llegan 10.000 filas |
| Catálogos sin fecha de actualización | Extracción: cada fila guarda `_ejecucion` y `_extraido_en` |

## Ejecución

    python -m transform.run_transform   # limpia la última extracción
    python -m pytest                    # 14 pruebas unitarias

Cada ejecución añade una línea a `logs/transformacion.jsonl` con los registros leídos,
válidos, en cuarentena y duplicados eliminados por dataset, y el número de rechazos por motivo.
