"""Extracción completa o incremental.
Uso:  python -m extract.run --modo completa
      python -m extract.run --modo incremental [--reconciliar]"""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from .raw import Ejecucion
from .catalogs import extraer_catalogos
from .timeseries import (INICIO_HISTORICO, extraer_lecturas, extraer_eventos,
                         detalle_eventos, eventos_abiertos)
from .windows import UN_MICRO

ESTADO = Path("data/estado/marcas_agua.json")


def a_fecha(ts):
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def leer_estado():
    return json.loads(ESTADO.read_text()) if ESTADO.exists() else {}


def guardar_estado(estado):
    ESTADO.parent.mkdir(parents=True, exist_ok=True)
    ESTADO.write_text(json.dumps(estado, indent=2))


def ejecutar(modo, reconciliar=False):
    estado = {} if modo == "completa" else leer_estado()
    ahora = datetime.now(timezone.utc).replace(microsecond=0)
    with Ejecucion(modo) as run:
        # 1) Catálogos: carga completa siempre
        cat = extraer_catalogos()
        for nombre, filas in cat.items():
            run.anotar(nombre, len(filas))

        # 2) Lecturas: marca de agua por estación
        marcas = estado.setdefault("readings", {})
        total = 0
        for st in cat["stations"]:
            desde = a_fecha(marcas[st]) + UN_MICRO if st in marcas else INICIO_HISTORICO
            filas = extraer_lecturas([st], desde, ahora)
            total += len(filas)
            if filas:
                marcas[st] = max(f["timestamp"] for f in filas)
            guardar_estado(estado)                 # progreso guardado por estación
        run.anotar("readings", total)

        # 3) Eventos: marca de agua por started_at (o todo si se reconcilia)
        if "events" in estado and not reconciliar:
            desde = a_fecha(estado["events"]) + UN_MICRO
        else:
            desde = INICIO_HISTORICO
        ev = extraer_eventos(desde, ahora)
        run.anotar("events", len(ev))
        if ev:
            estado["events"] = max([estado.get("events", "")] + [e["started_at"] for e in ev])

        # 4) Ciclo de vida: volver a pedir los eventos que estaban abiertos
        det = detalle_eventos(estado.get("events_abiertos", []))
        run.anotar("events_detalle", len(det))
        estado["events_abiertos"] = sorted(set(eventos_abiertos(ev + det, ahora)))

        estado["ultima_ejecucion"] = run.id
        guardar_estado(estado)
    print(f"Ejecución {run.id}: {run.extraidos}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Extracción de la API de Aruba")
    p.add_argument("--modo", choices=["completa", "incremental"], default="incremental")
    p.add_argument("--reconciliar", action="store_true",
                   help="relee todos los eventos para detectar los añadidos con fecha antigua")
    a = p.parse_args()
    ejecutar(a.modo, a.reconciliar)
