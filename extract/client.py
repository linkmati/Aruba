import time
import requests
from .config import API_BASE_URL, TIMEOUT, MAX_RETRIES, PAUSE
from .raw import guardar, registrar_error

session = requests.Session()
REINTENTABLES = (429, 500, 502, 503, 504)


def get(path, params=None):
    """GET con reintentos y espera progresiva (1, 2, 4, 8 s). Guarda cada respuesta en raw."""
    url = f"{API_BASE_URL}/{path.lstrip('/')}"
    for intento in range(MAX_RETRIES + 1):
        try:
            r = session.get(url, params=params, timeout=TIMEOUT)
            if r.status_code == 200:
                datos = r.json()
                guardar(path, params, datos)          # capa raw
                time.sleep(PAUSE)
                return datos
            if r.status_code not in REINTENTABLES:
                r.raise_for_status()      # 4xx: error nuestro, no se reintenta
            error = f"HTTP {r.status_code}"
        except (requests.ConnectionError, requests.Timeout) as e:
            error = str(e)
        registrar_error(path, params, error)          # log de errores
        if intento == MAX_RETRIES:
            raise RuntimeError(f"Fallo tras {MAX_RETRIES} reintentos: {error}")
        espera = 2 ** intento
        print(f"  reintento {intento + 1} en {espera}s: {error}")
        time.sleep(espera)
