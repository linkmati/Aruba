# Paso 6 — Calidad automatizada

## 1. Objetivo

Ejecutar controles automáticos en cada carga, enviar los registros inválidos a
una zona de cuarentena con el motivo del rechazo y generar un informe con
métricas comparadas contra la situación inicial de la Fase 1. La
implementación está en `src/quality.py` y se orquesta con
`src/run_pipeline.py`.

## 2. Los cinco controles

### 2.1 Completitud

Comprueba nulos y cadenas vacías en los campos requeridos de cada entidad:

| Entidad | Campos requeridos |
|---|---|
| stations | `id`, `name`, `code`, `latitude`, `longitude` |
| pois | `id`, `type`, `latitude`, `longitude` |
| roads | `id`, `road_type`, `start_lat`, `start_lon`, `end_lat`, `end_lon` |
| events | `id`, `type`, `severity`, `latitude`, `longitude`, `started_at` |
| readings | `id`, `station_id`, `timestamp`, `temperature_c`, `humidity_pct`, `pressure_hpa` |

Los campos opcionales (`geometry`, `road_id`, `resolved_at`, `capacity`,
`address`) pueden ser nulos; la Fase 1 documentó que el 58,5% de los eventos
no tienen geometría, y eso **no** es un error de completitud.

### 2.2 Unicidad de claves

Se comprueba que `id` no se repita dentro de cada entidad. La primera
aparición pasa a staging; las apariciones posteriores van a cuarentena con
motivo `unicidad:<entidad>.id`. El detalle de duplicados queda en el informe.

### 2.3 Rangos válidos

| Entidad | Regla |
|---|---|
| stations | latitud 12,2–12,65; longitud −70,1 a −69,85; elevación 0–1000 m |
| pois | latitud/longitud de Aruba; capacidad ≥ 0 |
| roads | extremos dentro de Aruba; carriles 1–12; velocidad 0–150 km/h; longitud > 0 |
| events | latitud/longitud de Aruba; radio 0–10.000 m; severidad en `{low, medium, high, critical}`; timestamps parseables; `resolved_at >= started_at` |
| readings | temperatura −10–50 °C; **humedad 0–100%**; **presión 950–1050 hPa**; viento 0–250 km/h; dirección 0–360°; precipitación 0–500 mm; visibilidad 0–100 km; UV 0–20; timestamp parseable |

Un registro que viola una o más reglas va a cuarentena con el campo, el valor
y el rango esperado.

### 2.4 Integridad referencial

- `readings.station_id` debe existir en `stations` (staging).
- `events.road_id` debe existir en `roads` (staging) **solo cuando no es
  nulo**. Un evento sin carretera es válido: la Fase 1 ya reportó un 58,5% de
  eventos sin geometría y sin `road_id`.

### 2.5 Coherencia de recuentos entre capas

Para cada entidad se verifica:

```text
raw == staging + cuarentena
analítica == staging
```

La capa analítica enriquece filas, no las filtra; por eso debe conservar el
mismo recuento que staging. La serie externa `weather_hourly` se compara
también (raw = staging = analítica = filas descargadas).

## 3. Zona de cuarentena

Ningún registro se descarta en silencio. Cada rechazo se guarda en
`output/quarantine.json` con esta estructura:

```json
{
  "entity": "events",
  "record_id": "a3bde2ff-...",
  "failed_checks": ["integridad_referencial"],
  "reason_codes": ["integridad_referencial:events.road_id"],
  "reasons": [
    {
      "check": "integridad_referencial",
      "field": "road_id",
      "code": "integridad_referencial:events.road_id",
      "detail": "road_id '...' no existe en roads (muestra local)"
    }
  ],
  "record": { "...": "registro original completo" }
}
```

El informe resume la cuarentena por entidad, por control y por motivo, y
conserva el registro original para auditoría o reproceso.

## 4. Informe generado en cada ejecución

Archivos:

- `output/quality_report.json`: métricas completas y comparación con Fase 1.
- `output/quality_report.md`: versión legible.
- `output/quarantine.json`: registros rechazados con motivo.

El JSON contiene:

- `resumen`: extraídos, cargados, en cuarentena y porcentaje.
- `controles.completitud`, `unicidad`, `rangos`, `integridad_referencial`,
  `coherencia_recuentos` y `fuente_externa_meteo`.
- `cuarentena`: total y desglose.
- `baseline_fase1`: valores del universo y de la muestra de Fase 1, más la
  tabla de comparaciones.
- `hallazgos`: lectura automática de los resultados.

## 5. Resultados de la última ejecución

| Métrica | Valor |
|---|---:|
| Registros extraídos (raw) | 3112 |
| Registros cargados (staging) | 2700 |
| Registros en cuarentena | **412 (13,24%)** |
| Duplicados de `id` | 0 |
| Violaciones de rango en readings | 0 |
| Faltantes de completitud | 0 |
| Violaciones FK readings → stations | 0 |
| Violaciones FK events → roads | **412** |
| Coherencia entre capas | **OK** |

Desglose de la cuarentena:

| Entidad | Registros | Motivo |
|---|---:|---|
| events | 412 | `integridad_referencial:events.road_id` |
| stations, pois, roads, readings | 0 | — |

### Hallazgo principal

La muestra local contiene **50 de 60 carreteras**. De los 415 eventos con
`road_id` no nulo, **412 referencian carreteras que no están en la muestra**.
Como no se puede verificar la FK, se envían a cuarentena para no perder
integridad referencial. Con la dimensión completa de carreteras (60) o con la
extracción completa de Fase 1, estas referencias serían resolubles.

Esto es una limitación de la muestra, no un fallo del pipeline: la decisión es
explícita, trazable y reversible (basta reprocesar la cuarentena con la
dimensión completa).

## 6. Comparación con la Fase 1

Baseline usado: `BigData/ADocs/totales_reales.json` (universo completo) y los
valores de la muestra documentados en Fase 1 (2000 lecturas y 1000 eventos).

| Métrica | Fase 1 | Actual | Estado |
|---|---:|---:|---|
| Estaciones | 12 | 12 | igual |
| POIs | 614 | 50 | muestra |
| Carreteras | 60 | 50 | muestra |
| Eventos | 72.105 | 1.000 | muestra |
| Lecturas | 8.663.436 | 2.000 | muestra |
| Eventos sin geometría | 58,5% (muestra) / 58,0% (universo) | 58,5% | igual |
| Duplicados de `id` en readings | 0 | 0 | igual |
| Violaciones de rango en readings | 0 | 0 | igual |
| Violaciones FK readings → stations | 0 | 0 | igual |

Las diferencias de totales son esperadas por el muestreo local y no implican
pérdida de datos. Las métricas de calidad (duplicados, rangos, porcentaje de
geometría nula) sí son comparables y coinciden con la Fase 1.

## 7. Ejecución

```bash
cd BigData/ArubaProyecto
python3 src/run_pipeline.py
```

El comando ejecuta los cinco controles, la integración del Paso 4, la
coherencia entre capas y escribe los informes. Código de salida 0 si todo
cuadra; 1 si la coherencia falla.

## 8. Limitaciones y mejoras

- La cuarentena por FK de carreteras se resolverá al cargar la dimensión
  completa.
- Los controles de rango cubren los campos críticos; se pueden añadir reglas
  de negocio (por ejemplo, coherencia de direcciones de viento o duración de
  eventos).
- El baseline de totales es del universo completo; para comparaciones exactas
  conviene conservar la muestra original y su fecha de extracción.
- Mejoras: reproceso automático de cuarentena, pruebas unitarias de las
  reglas, métricas históricas por ejecución y alertas cuando la tasa de
  cuarentena supere un umbral.
