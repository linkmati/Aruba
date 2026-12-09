# Pipeline de carga de Aruba (Proyecto de Big Data I, Fase 2)

Pipeline en Python que extrae los datos de la API *Aruba Island Inventory*, los limpia, los cruza con
fuentes externas (POIs cercanos y meteorología ERA5) y los carga en un modelo en estrella. Todo se
ejecuta con **un único comando**, en modo **completo** o **incremental**.

```
1. extraccion         2. transformacion            3. carga
API -> data/raw  -->  data/raw -> data/staging -->  cruces externos -> output/aruba.db
(Irene)               + data/cuarentena (Aitana)    + informe de calidad (Matías)
```

## 1. Requisitos

| Requisito | Versión probada | Para qué |
|---|---|---|
| Python | 3.12 | ejecutar el pipeline |
| VPN de la universidad | — | la API solo es accesible en `10.151.50.171:8080` |
| Git | — | clonar el repositorio |
| Docker Desktop (opcional) | 4.x | ejecutar sin instalar Python, o levantar MySQL |

## 2. Instalación desde cero

```bash
git clone https://github.com/linkmati/Aruba.git
cd Aruba

python -m venv .venv
# Windows:  .venv\Scripts\activate      Linux/macOS:  source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env          # en Windows: copy .env.example .env
# Edita .env si cambia la URL de la API. .env no se sube nunca a Git.
```

## 3. Ejecución: un único comando

Desde la raíz del repositorio y con la VPN conectada:

```bash
python -m pipeline --modo completa       # primera carga: todo el histórico
python -m pipeline --modo incremental    # cargas posteriores: solo lo nuevo
```

| Opción | Qué hace |
|---|---|
| `--modo completa` | la extracción ignora las marcas de agua y pide todo el histórico |
| `--modo incremental` | catálogos completos; lecturas y eventos desde la última marca de agua |
| `--reconciliar` | la extracción relee el histórico de eventos (recoge los publicados con fecha pasada) |
| `--desde PASO` | reanuda desde un paso: `extraccion`, `transformacion` o `carga` |
| `--solo PASO` | ejecuta un único paso |
| `--plan` | muestra los comandos de cada paso y comprueba la configuración sin ejecutar nada |

Si un paso falla, el pipeline se detiene, devuelve un código de salida distinto de 0 y muestra el
comando exacto para reanudar. Ejemplo real:

```
ERROR: el paso «carga» terminó con código 1. Pipeline detenido.
  Corrige el error y reanuda con: python -m pipeline --modo incremental --desde carga
```

Sin VPN se pueden repetir la transformación y la carga sobre la última extracción guardada:
`python -m pipeline --modo incremental --desde transformacion`.

**Alternativa con Docker** (no hace falta instalar Python):

```bash
docker compose run --rm pipeline --modo completa
```

`run_todo.py` (y `src/main.py`) siguen funcionando como antes; `python -m pipeline` es el punto de
entrada recomendado porque añade los modos, la reanudación y el registro de ejecuciones.

## 4. Dónde queda cada cosa

| Ruta | Contenido |
|---|---|
| `data/raw/<dataset>/<ejecución>/` | respuestas originales de la API (JSON gzip) con sus metadatos |
| `data/estado/marcas_agua.json` | marcas de agua de la carga incremental |
| `data/staging/` | datos limpios (CSV y JSON) e historial SCD2 de eventos |
| `data/cuarentena/` | filas rechazadas con la regla (`regla_id`) y el motivo |
| `output/aruba.db` | modelo en estrella (SQLite) |
| `output/modelo_estrella.sql` | el mismo esquema en SQL para MySQL |
| `output/analytics/` | tablas agregadas para el análisis |
| `output/informe_calidad.json` | informe de calidad de la última ejecución |
| `logs/ejecuciones.jsonl`, `logs/pipeline.log` | registro de la extracción |
| `logs/transformacion.jsonl` | recuentos de la transformación por dataset |
| `logs/pipeline.jsonl` | registro del orquestador: inicio, cada paso con duración y estado, fin |

## 5. MySQL (opcional)

La carga escribe en SQLite. Para tener el mismo esquema en MySQL:

```bash
python -m pipeline --modo completa            # genera output/modelo_estrella.sql
docker compose --profile mysql up -d          # MySQL 8.4 con ese esquema (UTF-8, UTC)
```

## 6. Tests

```bash
python -m pytest
```

## 7. Estructura del repositorio

```
extract/        extracción de la API (ventanas, paginación, reintentos, marcas de agua)  - Irene
transform/      limpieza, tipado, cuarentena y SCD2 de eventos                           - Aitana
src/            integración externa, carga del modelo en estrella e informe de calidad     - Matías
run_todo.py     funciones de enlace entre fases                                           - Matías
pipeline/       orquestador: python -m pipeline                                           - Pablo
docs/           documentación de cada tarea
tests/          pruebas unitarias
```

## 8. Problemas frecuentes

| Síntoma | Causa y solución |
|---|---|
| `ConnectionError` / reintentos en la extracción | la VPN no está conectada |
| `falta la variable API_BASE_URL` | no existe `.env`: cópialo de `.env.example` |
| `no existe el módulo …` | no se está ejecutando desde la raíz del repositorio |
| `falta data/raw` / `falta data/staging` | se ha usado `--desde` sin haber hecho antes la extracción |
| la carga incremental deja pocas filas en `aruba.db` | ver limitaciones: la carga se rehace con la última extracción |
