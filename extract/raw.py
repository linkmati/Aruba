import gzip
import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

RAW = Path("data/raw")
LOGS = Path("logs")
_actual = None      # ejecución en curso


def ahora():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def dataset_de(path):
    """stations/{id}/readings -> readings, events/{id} -> events_detalle, roads/types -> roads_types"""
    p = path.strip("/").split("/")
    if len(p) == 3 and p[2] == "readings":
        return "readings"
    if len(p) == 2:
        return f"{p[0]}_types" if p[1] == "types" else f"{p[0]}_detalle"
    return p[0]


class Ejecucion:
    """Uso:  with Ejecucion("completa") as run: ..."""

    def __init__(self, modo):
        self.id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "_" + uuid.uuid4().hex[:6]
        self.modo = modo
        self.peticiones = 0
        self.recibidos = {}     # filas recibidas por dataset (antes de deduplicar)
        self.extraidos = {}     # filas finales por dataset (las anota quien llama)
        self.errores = []

    def anotar(self, dataset, n):
        self.extraidos[dataset] = n

    def __enter__(self):
        global _actual
        LOGS.mkdir(exist_ok=True)
        logging.basicConfig(filename=LOGS / "pipeline.log", level=logging.INFO,
                            format="%(asctime)s %(levelname)s %(message)s")
        self.inicio = ahora()
        _actual = self
        logging.info(f"INICIO ejecución {self.id} modo={self.modo}")
        return self

    def __exit__(self, tipo, error, traza):
        global _actual
        if error:
            self.errores.append(repr(error))
        resumen = {
            "ejecucion": self.id, "modo": self.modo,
            "inicio": self.inicio, "fin": ahora(),
            "estado": "error" if error else "ok",
            "peticiones": self.peticiones,
            "registros_recibidos": self.recibidos,
            "registros_extraidos": self.extraidos,
            "errores": self.errores,
        }
        with open(LOGS / "ejecuciones.jsonl", "a") as f:
            f.write(json.dumps(resumen, ensure_ascii=False) + "\n")
        logging.info(f"FIN ejecución {self.id} estado={resumen['estado']} extraidos={self.extraidos}")
        _actual = None
        return False        # si hubo error, se sigue lanzando


def guardar(path, params, datos):
    """Guarda la respuesta original de la API en la capa raw con sus metadatos."""
    run = _actual
    if run is None:
        return
    run.peticiones += 1
    ds = dataset_de(path)
    if isinstance(datos, list):
        n = len(datos)
    elif isinstance(datos, dict) and "items" in datos:
        n = len(datos["items"])
    else:
        n = 1
    run.recibidos[ds] = run.recibidos.get(ds, 0) + n
    carpeta = RAW / ds / run.id
    carpeta.mkdir(parents=True, exist_ok=True)
    meta = {"ejecucion": run.id, "extraido_en": ahora(), "endpoint": path,
            "parametros": params or {}, "registros": n}
    with gzip.open(carpeta / f"{run.peticiones:06d}.json.gz", "wt", encoding="utf-8") as f:
        json.dump({"metadata": meta, "datos": datos}, f, ensure_ascii=False)


def registrar_error(path, params, error):
    logging.warning(f"{path} {params} -> {error}")
    if _actual is not None:
        _actual.errores.append(f"{ahora()} {path} {params} {error}")
