import os
from dotenv import load_dotenv

load_dotenv()
API_BASE_URL = os.environ["API_BASE_URL"]
TIMEOUT = 60          # segundos por petición
MAX_RETRIES = 4
PAUSE = 0.2           # pausa entre peticiones para no saturar la API
MAX_LIMIT = 10000     # máximo que acepta la API (con 10001 da 422)
