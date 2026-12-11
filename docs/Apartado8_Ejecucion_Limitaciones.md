# INSTRUCCIONES DE EJECUCIÓN, LIMITACIONES Y TRABAJO FUTURO

## 8.1 Requisitos e instalación

Para ejecutar el pipeline desde cero se necesitan Python 3.12, Git y la VPN de la universidad, porque la API solo es accesible en la red interna (10.151.50.171:8080). Docker es opcional y sirve para levantar MySQL. La instalación consta de cuatro pasos:

1. Clonar el repositorio e instalar las dependencias, declaradas con versiones fijas en requirements.txt: `pip install -r requirements.txt`.
2. Copiar .env.example como .env. Ahí se configuran la URL de la API y la conexión a MySQL. El fichero .env está excluido de Git. La única credencial escrita en el repositorio es la contraseña del MySQL local de desarrollo en docker-compose.yml.
3. Arrancar MySQL con `docker compose up -d mysql`. Es opcional: si no hay servidor, el pipeline avisa y sigue con SQLite.
4. Conectar la VPN.

## 8.2 Ejecución con un único comando

Todo el pipeline se ejecuta con un solo comando desde la raíz del repositorio:

- `python -m pipeline --modo completa`: primera carga o reconstrucción total; la extracción pide todo el histórico.
- `python -m pipeline --modo incremental`: cargas periódicas; la extracción solo pide lo posterior a la marca de agua de cada estación y de los eventos.

El orquestador encadena los tres pasos del pipeline, cada uno en un proceso independiente:

1. **extraccion:** API → capa raw.
2. **transformacion:** raw → staging y cuarentena.
3. **carga:** integración con POIs de OpenStreetMap y meteorología ERA5 → modelo en estrella en SQLite, copia en MySQL e informe de calidad.

Además admite estas opciones:

- `--offline`: sin acceso a la API ni a fuentes externas. Salta la extracción y hace la carga sin Overpass ni ERA5, a partir de las extracciones ya guardadas. Si hay un MySQL local arrancado, lo sigue usando.
- `--reconciliar`: relee el histórico de eventos para recoger los publicados con fecha pasada.
- `--desde <paso>`: reanuda tras un fallo sin repetir lo ya hecho. Por ejemplo, `--desde carga` repite solo la integración y la carga.
- `--solo <paso>`: ejecuta un único paso.
- `--plan`: muestra el comando de cada paso y comprueba la configuración sin ejecutar nada.

Si no se quiere instalar Python, el mismo pipeline se puede lanzar dentro de Docker con `docker compose run --rm pipeline --modo completa`, después de arrancar MySQL con `docker compose up -d mysql`.

## 8.3 Orquestación y reproducibilidad

- **Código modular:**
  - Cada fase vive en su propio paquete: extract, transform y src.
  - El orquestador (paquete pipeline) solo define el orden y cómo se llama a cada paso, y reutiliza las funciones existentes sin duplicarlas.
  - Cambiar o añadir un paso solo exige tocar la lista de pasos.
- **Fases desacopladas por disco:** cada paso lee lo que dejó el anterior en data/raw o data/staging. Por eso se puede reanudar en cualquier punto y repetir la transformación y la carga sin volver a llamar a la API.
- **Trazabilidad:**
  - Cada ejecución recibe un identificador.
  - En logs/pipeline.jsonl queda registrado el inicio, cada paso con su duración, estado y código de salida, y el final.
  - Ese registro se suma a los logs de la extracción y de la transformación, a los metadatos de la capa raw y a la columna `_ejecucion` de cada fila.
- **Gestión de errores:** si un paso falla, el pipeline se detiene sin ejecutar los siguientes, devuelve un código de salida distinto de 0 (lo detecta cualquier programador de tareas) y muestra el comando exacto para reanudar. Si se interrumpe con Ctrl+C, también lo registra y devuelve el código 130. Antes de empezar comprueba la configuración: que exista el fichero indicado con `--env`, que estén las variables necesarias, que estén instaladas las librerías y que existan los módulos de cada paso. Si falta algo, lo enumera y no ejecuta nada.
- **Carga incremental e idempotencia:**
  - La transformación une todas las extracciones guardadas, de la más antigua a la más reciente, y elimina duplicados (regla Q16 para lecturas; última versión por id para eventos).
  - La carga inserta con `INSERT OR REPLACE` por clave.
  - Así, una ejecución incremental añade lo nuevo sin perder el histórico, y repetir una ejecución no duplica filas. Lo hemos comprobado para las lecturas con una capa raw sintética: 143 lecturas, más 2 nuevas en una incremental, dan 145, y repetirla deja 145.
- **Entorno reproducible:**
  - Las dependencias están fijadas por versión.
  - La imagen de Docker usa Python 3.12 e instala esas mismas versiones.
  - La URL de la API y la conexión a MySQL se configuran en .env, fuera del código.
  - MySQL corre en un contenedor (`docker compose up -d mysql`) con la misma configuración en cualquier máquina.
  - El pipeline completo también se puede lanzar dentro de Docker.
- **Pruebas automáticas:** `python -m pytest` ejecuta las pruebas de la transformación y las del orquestador, que comprueban:
  - el orden de los pasos;
  - que un fallo detiene el pipeline;
  - la reanudación;
  - que --reconciliar solo llega a la extracción;
  - la validación de la configuración (incluido un .env con BOM o con comentarios);
  - que Ctrl+C deja registrado el final de la ejecución.

  Además, el orquestador se ha probado de principio a fin, desde la transformación hasta la carga, con una capa raw sintética. La ejecución completa con datos reales (unos 9 millones de lecturas) se hizo con `run_todo.py`, que llama a las mismas funciones; queda pendiente repetirla a través del orquestador con la VPN.

## 8.4 Limitaciones

- **Dependencia de la VPN:** sin conexión a la red de la universidad no se puede extraer. Las capas raw y staging permiten, aun así, reprocesar y recargar sin llamar a la API.
- **Reprocesado completo en cada ejecución:**
  - La extracción es incremental, pero la transformación vuelve a leer todas las extracciones guardadas.
  - Con el volumen actual (unos 9 millones de lecturas) esto es asumible, pero el tiempo de ejecución crecerá con el histórico.
- **MySQL como copia:**
  - El modelo se construye en SQLite y después se copia a MySQL.
  - Si MySQL no está disponible, el pipeline sigue solo con SQLite y lo indica en el informe de calidad.
- **Endpoints /export/\*:** no se extraen porque exigen un X-Session-Token que no tenemos (devuelven 401).
- **Paginación de /roads inestable:** solo se completa combinando varias pasadas y la recuperación por id. Si la API cambiara, habría que revisar esa lógica.
- **Datos de origen imperfectos:**
  - Las lecturas duplicadas se resuelven conservando la última, una decisión nuestra y no un dato de la API.
  - Hay eventos que se publican con fechas pasadas, por lo que el modo incremental necesita reconciliaciones periódicas (`--reconciliar`).
- **Fuentes externas:**
  - El cruce con ERA5 usa un único punto para toda la isla, con resolución horaria, más grueso que las estaciones.
  - Si Open-Meteo no responde, el cruce queda al 0 % y el informe lo refleja.
  - Overpass (OpenStreetMap) puede bloquear peticiones: se prueban varios espejos y, si todos fallan, se reutiliza la última descarga guardada.
- **Volumen en el repositorio:** las series completas (4,3 GB de lecturas) no caben en GitHub. En `datasets/` solo se versionan las dimensiones completas y muestras de lecturas y eventos; el resto se regenera con la API.
- **Docker y VPN:** el contenedor del pipeline depende de que la VPN del equipo anfitrión le dé acceso a la API, cosa que no se ha probado. MySQL tarda unos segundos en aceptar conexiones: si el pipeline arranca antes, la copia a MySQL se omite con un aviso.
- **Dependencias indirectas:** solo se fijan las versiones de las librerías que usamos directamente, no las de sus dependencias.
- **Ejecución en una sola máquina:** la ejecución es manual o programada en un solo equipo. No hay reintentos automáticos de la ejecución completa ni alertas si falla.

## 8.5 Trabajo futuro

- **Transformación incremental:** procesar solo las extracciones nuevas y hacer *upsert* sobre staging, para que el tiempo de ejecución no crezca con el histórico.
- **Cargar directamente en MySQL** en lugar de copiar desde SQLite, particionando por fecha la tabla de lecturas.
- **Programar la carga incremental:** primero con cron o el Programador de tareas de Windows y, a medio plazo, con un orquestador como Airflow o Prefect, que añade reintentos, alertas y un histórico visual de ejecuciones.
- **Integración continua:** usar GitHub Actions para ejecutar las pruebas y una ejecución de humo con datos sintéticos en cada cambio.
- **Datos en tiempo casi real:** solicitar acceso a los endpoints /export/\*.
