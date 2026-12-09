"""Transformación y limpieza (Tarea 3).
Uso:  python -m transform.run_transform
Lee la última ejecución de data/raw, limpia cada dataset y deja:
  data/staging/<dataset>.csv     -> registros válidos
  data/cuarentena/<dataset>.csv  -> registros rechazados, con regla_id y motivo
  logs/transformacion.jsonl      -> resumen de cada ejecución"""
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from .common import leer_raw
from .roads import cargar_roads, limpiar_roads
from .stations import limpiar_stations
from .pois import limpiar_pois
from .readings import limpiar_readings
from .events import limpiar_events, actualizar_historial

STAGING = Path("data/staging")
CUARENTENA = Path("data/cuarentena")
HISTORIAL = STAGING / "events_historial.csv"
LOG = Path("logs/transformacion.jsonl")


def guardar(df, carpeta, nombre):
    carpeta.mkdir(parents=True, exist_ok=True)
    df.to_csv(carpeta / f"{nombre}.csv", index=False)


def leer_events():
    """Eventos de la última ejecución + el detalle de los que seguían abiertos."""
    df = leer_raw("events")
    ejecucion = df["_ejecucion"].iloc[0] if len(df) else None
    try:
        detalle = leer_raw("events_detalle", ejecucion)
        df = pd.concat([df, detalle], ignore_index=True)
    except (FileNotFoundError, TypeError):
        pass
    return df


def ejecutar():
    inicio = datetime.now(timezone.utc).isoformat(timespec="seconds")
    resumen = {}

    def procesar(nombre, crudo, validos, cuarentena):
        """Guarda el resultado de un dataset y apunta sus recuentos."""
        guardar(validos, STAGING, nombre)
        guardar(cuarentena, CUARENTENA, nombre)
        resumen[nombre] = {
            "leidos": len(crudo),
            "validos": len(validos),
            "cuarentena": len(cuarentena),
            "duplicados_eliminados": len(crudo) - len(validos) - len(cuarentena),
            "por_motivo": cuarentena["motivo"].value_counts().to_dict() if len(cuarentena) else {},
        }
        print(f"{nombre}: {resumen[nombre]}")

    # 1) Catálogos (primero, porque los demás los necesitan para comprobar claves)
    crudo = leer_raw("stations")
    stations, cuar = limpiar_stations(crudo.copy())
    procesar("stations", crudo, stations, cuar)

    crudo = leer_raw("pois")
    pois, cuar = limpiar_pois(crudo.copy())
    procesar("pois", crudo, pois, cuar)

    crudo = cargar_roads()
    roads, cuar = limpiar_roads(crudo.copy())
    procesar("roads", crudo, roads, cuar)

    # 2) Lecturas (comprueban que la estación existe)
    crudo = leer_raw("readings")
    if len(crudo):
        readings, cuar = limpiar_readings(crudo.copy(), stations["id"])
        procesar("readings", crudo, readings, cuar)

    # 3) Eventos + historial de versiones (SCD tipo 2)
    crudo = leer_events()
    if len(crudo):
        events, cuar = limpiar_events(crudo.copy(), roads["id"])
        procesar("events", crudo, events, cuar)
        historial = pd.read_csv(HISTORIAL, dtype={"hash": str}) if HISTORIAL.exists() else None
        historial = actualizar_historial(events, historial)
        guardar(historial, STAGING, "events_historial")

    # 4) Resumen de la ejecución
    LOG.parent.mkdir(exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps({"inicio": inicio,
                            "fin": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                            "datasets": resumen}, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    ejecutar()

    