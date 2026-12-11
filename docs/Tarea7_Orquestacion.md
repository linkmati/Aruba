# Tarea 7: orquestación y reproducibilidad

Pipeline en Python que extrae los datos de la API *Aruba Island Inventory*, los limpia, los cruza con
fuentes externas (POIs cercanos y meteorología ERA5) y los carga en un modelo en estrella. Todo se
ejecuta con **un único comando**, en modo **completo** o **incremental**.

```
1. extraccion         2. transformacion            3. carga
API -> data/raw  -->  data/raw -> data/staging -->  OSM + ERA5 -> output/aruba.db
(Irene)               + data/cuarentena (Aitana)    + espejo MySQL + calidad (Matías, Rafa)
```

## 1. Requisitos

| Requisito | Versión probada | Para qué |
|---|---|---|
| Python | 3.12 | ejecutar el pipeline |
| VPN de la universidad | — | la API solo es accesible en `10.151.50.171:8080` |
| Git | — | clonar el repositorio |
| Docker Desktop (opcional) | 4.x | levantar MySQL, o ejecutar sin instalar Python |

## 2. Instalación desde cero

```bash
git clone https://github.com/linkmati/Aruba.git
cd Aruba

python -m venv .venv
# Windows:  .venv\Scripts\activate      Linux/macOS:  source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env          # en Windows: copy .env.example .env
# Edita .env si cambia la URL de la API o la conexión a MySQL. .env no se sube nunca a Git.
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
| `--offline` | sin API ni fuentes externas: salta la extracción y carga sin Overpass ni ERA5 (usa la `data/raw` ya extraída; MySQL local sí se usa si está arrancado) |
| `--reconciliar` | la extracción relee el histórico de eventos (recoge los publicados con fecha pasada) |
| `--desde PASO` | reanuda desde un paso: `extraccion`, `transformacion` o `carga` |
| `--solo PASO` | ejecuta un único paso |
| `--plan` | muestra los comandos de cada paso y comprueba la configuración (fichero `.env`, variables, librerías y módulos) sin ejecutar nada |
| `--env FICHERO` | usa otro fichero de configuración en lugar de `.env` |

Si un paso falla, el pipeline se detiene, devuelve un código de salida distinto de 0 y muestra el
comando exacto para reanudar. Ejemplo de salida:

```
ERROR: el paso «carga» terminó con código 1. Pipeline detenido.
  Corrige el error y reanuda con: python -m pipeline --modo incremental --desde carga
```

Sin VPN se pueden repetir la transformación y la carga sobre las extracciones ya guardadas:
`python -m pipeline --modo completa --offline`.

Si se interrumpe con Ctrl+C, el log registra el paso como `interrumpido`, devuelve el código 130 y
también indica cómo reanudar.

**Alternativa con Docker** (no hace falta instalar Python):

```bash
docker compose up -d mysql                          # antes, y esperar unos segundos a que acepte conexiones
docker compose run --rm pipeline --modo completa
```

El contenedor llega a la API a través de la VPN del equipo anfitrión; según el cliente VPN puede no
funcionar. Esta vía no se ha probado contra la API real.

## Estado de las pruebas

- 21 tests del orquestador (`python -m pytest tests/test_orquestacion.py`).
- Transformación y carga de principio a fin con una capa raw sintética, también con `--offline`.
- Incremental con datos sintéticos: 143 lecturas + 2 nuevas en otra extracción = 145; repetir deja 145.
- Pendiente: ejecución completa a través del orquestador contra la API real (necesita VPN). Las
  cifras de la ejecución real del README proceden de `run_todo.py`, que llama a las mismas funciones.

`run_todo.py` sigue funcionando como antes; `python -m pipeline` añade el modo completo o
incremental de la extracción, la reanudación por pasos y el registro de ejecuciones.

## 4. Dónde queda cada cosa

| Ruta | Contenido |
|---|---|
| `data/raw/<dataset>/<ejecución>/` | respuestas originales de la API (JSON gzip) con sus metadatos |
| `data/estado/marcas_agua.json` | marcas de agua de la carga incremental |
| `data/staging/` | datos limpios (CSV y JSON) e historial SCD2 de eventos |
| `data/cuarentena/` | filas rechazadas con la regla (`regla_id`) y el motivo |
| `output/aruba.db` | modelo en estrella (SQLite, acumula con `INSERT OR REPLACE`) |
| MySQL `aruba` | espejo del modelo en estrella (si hay servidor MySQL) |
| `output/modelo_estrella.sql` | esquema del modelo en SQL para MySQL |
| `output/analytics/` | tablas agregadas para el análisis |
| `output/informe_calidad.json` | informe de calidad de la última ejecución |
| `logs/ejecuciones.jsonl`, `logs/pipeline.log` | registro de la extracción |
| `logs/transformacion.jsonl` | recuentos de la transformación por dataset |
| `logs/pipeline.jsonl` | registro del orquestador: inicio, cada paso con duración y estado, fin |

## 5. MySQL

La carga escribe el modelo en SQLite y después lo copia a MySQL (`src/mysql_load.py`). Si no hay
servidor MySQL, avisa y sigue solo con SQLite.

```bash
docker compose up -d mysql                    # MySQL 8 en localhost:3306 (usuario root / aruba)
python -m pipeline --modo completa
```

## 6. Tests

```bash
python -m pytest
```

## 7. Estructura del repositorio

```
extract/        extracción de la API (ventanas, paginación, reintentos, marcas de agua)  - Irene
transform/      limpieza, tipado, cuarentena y SCD2 de eventos                           - Aitana
src/            integración OSM/ERA5, modelo en estrella, MySQL e informe de calidad      - Matías, Rafa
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
| `MySQL: fallo MySQL en …; sigo con SQLite` | MySQL no está arrancado: `docker compose up -d mysql` |
