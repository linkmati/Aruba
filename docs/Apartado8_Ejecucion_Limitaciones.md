# INSTRUCCIONES DE EJECUCIÓN, LIMITACIONES Y TRABAJO FUTURO

## 8.1 Requisitos e instalación

Para ejecutar el pipeline desde cero se necesitan Python 3.12, Git y la VPN de la universidad, porque la API solo es accesible en la red interna (10.151.50.171:8080). Docker es opcional. La instalación consta de tres pasos:

1. Clonar el repositorio e instalar las dependencias, declaradas con versiones fijas en requirements.txt: `pip install -r requirements.txt`.
2. Copiar .env.example como .env. Ahí se configura la URL de la API. El fichero .env está excluido de Git, así que no hay ninguna configuración sensible en el código.
3. Conectar la VPN.

## 8.2 Ejecución con un único comando

Todo el pipeline se ejecuta con un solo comando desde la raíz del repositorio:

- `python -m pipeline --modo completa`: primera carga o reconstrucción total; la extracción pide todo el histórico.
- `python -m pipeline --modo incremental`: cargas periódicas; la extracción solo pide lo posterior a la marca de agua de cada estación y de los eventos.

El orquestador encadena los tres pasos del pipeline, cada uno en un proceso independiente:

1. **extraccion:** API → capa raw.
2. **transformacion:** raw → staging y cuarentena.
3. **carga:** cruce con POIs y ERA5 → modelo en estrella e informe de calidad.

Además admite estas opciones:

- `--reconciliar`: relee el histórico de eventos para recoger los publicados con fecha pasada.
- `--desde <paso>`: reanuda tras un fallo sin repetir lo ya hecho. Por ejemplo, `--desde transformacion` reprocesa la última extracción sin VPN.
- `--solo <paso>`: ejecuta un único paso.
- `--plan`: muestra el comando de cada paso y comprueba la configuración sin ejecutar nada.

Si no se quiere instalar Python, el mismo pipeline se lanza dentro de Docker con `docker compose run --rm pipeline --modo completa`.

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
- **Gestión de errores:** si un paso falla, el pipeline se detiene sin ejecutar los siguientes, devuelve un código de salida distinto de 0 (lo detecta cualquier programador de tareas) y muestra el comando exacto para reanudar. Antes de empezar comprueba que existan .env, las variables necesarias y los módulos de cada paso.
- **Idempotencia:** repetir una carga con la misma extracción deja exactamente las mismas filas, porque la carga vacía y reconstruye las tablas del modelo en estrella. Lo hemos comprobado ejecutándola dos veces seguidas.
- **Entorno reproducible:**
  - Las dependencias están fijadas por versión.
  - La imagen de Docker usa siempre Python 3.12 con esas mismas versiones.
  - Toda la configuración vive en .env.
  - El esquema del modelo se exporta también en SQL para MySQL (output/modelo_estrella.sql), que se puede levantar con `docker compose --profile mysql up -d`.
- **Pruebas automáticas:** `python -m pytest` ejecuta las pruebas de la transformación y las del orquestador, que comprueban:
  - el orden de los pasos;
  - que un fallo detiene el pipeline;
  - la reanudación;
  - que --reconciliar solo llega a la extracción;
  - la validación de la configuración.

  Además, el pipeline se ha probado de principio a fin, desde la transformación hasta la carga, con una capa raw sintética.

## 8.4 Limitaciones

- **Dependencia de la VPN:** sin conexión a la red de la universidad no se puede extraer. Las capas raw y staging permiten, aun así, reprocesar y recargar sin llamar a la API.
- **La carga incremental no acumula histórico:**
  - La transformación procesa solo la última extracción, y la carga reconstruye el modelo en estrella desde cero.
  - Tras una ejecución incremental, output/aruba.db solo contiene lo extraído en esa ejecución. En una prueba con datos sintéticos, las lecturas pasaron de 143 a 2.
  - Mientras no se corrija, el modo fiable para el modelo final es `--modo completa`.
  - Lo que sí es incremental es la extracción.
- **SQLite en lugar de MySQL:** el modelo en estrella se carga en SQLite (output/aruba.db). Para MySQL solo se genera el esquema, sin datos.
- **Endpoints /export/\*:** no se extraen porque exigen un X-Session-Token que no tenemos (devuelven 401).
- **Paginación de /roads inestable:** solo se completa combinando varias pasadas y la recuperación por id. Si la API cambiara, habría que revisar esa lógica.
- **Datos de origen imperfectos:**
  - Las lecturas duplicadas se resuelven conservando la última, una decisión nuestra y no un dato de la API.
  - Hay eventos que se publican con fechas pasadas, por lo que el modo incremental necesita reconciliaciones periódicas (`--reconciliar`).
- **Meteorología externa:**
  - El cruce con ERA5 usa un único punto para toda la isla, con resolución horaria, más grueso que las estaciones.
  - Si Open-Meteo no responde, el cruce queda al 0 % y el informe lo refleja.
- **Ejecución en una sola máquina:** la ejecución es manual o programada en un solo equipo. No hay reintentos automáticos de la ejecución completa ni alertas si falla.

## 8.5 Trabajo futuro

- **Carga incremental real:** acumular en staging todas las extracciones, o hacer *upsert* por clave de negocio en la carga en lugar de reconstruir las tablas.
- **Migrar la carga a MySQL:** reutilizar el esquema ya generado y conectar con SQLAlchemy y PyMySQL.
- **Programar la carga incremental:** primero con cron o el Programador de tareas de Windows y, a medio plazo, con un orquestador como Airflow o Prefect, que añade reintentos, alertas y un histórico visual de ejecuciones.
- **Integración continua:** usar GitHub Actions para ejecutar las pruebas y una ejecución de humo con datos sintéticos en cada cambio.
- **Datos en tiempo casi real:** solicitar acceso a los endpoints /export/\*.
