"""Transformación y limpieza (Tarea 3).
Uso:  python -m transform.run_transform
Lee el raw de data/raw: catálogos de la última ejecución y series incrementales
(readings, events) como unión de todas las ejecuciones, deduplicadas por Q16/id.
Deja:
  data/staging/<dataset>.csv     -> registros válidos
  data/cuarentena/<dataset>.csv  -> registros rechazados, con regla_id y motivo
  logs/transformacion.jsonl      -> resumen de cada ejecución"""
import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from .common import ejecuciones_de, iterar_raw, leer_raw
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
    """Eventos de todas las ejecuciones (completa + incrementales) y el detalle
    de los que seguían abiertos en cada una."""
    ejecuciones = ejecuciones_de("events")
    if not ejecuciones:
        return pd.DataFrame()
    df = leer_raw("events", ejecuciones)
    detalles = []
    for ejecucion in ejecuciones:
        try:
            detalles.append(leer_raw("events_detalle", ejecucion))
        except (FileNotFoundError, TypeError):
            continue
    if detalles:
        df = pd.concat([df] + detalles, ignore_index=True)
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

    # 2) Lecturas (comprueban que la estación existe), por lotes para no cargar 8.6M.
    #    Se unen todas las ejecuciones: la completa trae el histórico y las
    #    incrementales solo lo nuevo; Q16 deduplica entre lotes y entre snapshots.
    STAGING.mkdir(parents=True, exist_ok=True)
    CUARENTENA.mkdir(parents=True, exist_ok=True)
    leidos = validos = en_cuarentena = 0
    motivos = {}
    columnas_validos = columnas_cuarentena = None
    ruta_validos = STAGING / "readings.csv"
    ruta_cuarentena = CUARENTENA / "readings.csv"
    primero = True
    vistas = {}     # Q16: recuerda los timestamps de cada estación entre lotes
    for lote in iterar_raw("readings", ejecuciones_de("readings")):
        lote_validos, lote_cuarentena = limpiar_readings(lote, stations["id"], vistas)
        leidos += len(lote)
        validos += len(lote_validos)
        en_cuarentena += len(lote_cuarentena)
        for motivo, n in lote_cuarentena["motivo"].value_counts().items():
            motivos[motivo] = motivos.get(motivo, 0) + int(n)
        if columnas_validos is None:
            columnas_validos = list(lote_validos.columns)
            columnas_cuarentena = list(lote_cuarentena.columns)
        lote_validos.reindex(columns=columnas_validos).to_csv(
            ruta_validos, mode="w" if primero else "a", header=primero, index=False)
        lote_cuarentena.reindex(columns=columnas_cuarentena).to_csv(
            ruta_cuarentena, mode="w" if primero else "a", header=primero, index=False)
        primero = False
    if leidos:
        resumen["readings"] = {
            "leidos": leidos,
            "validos": validos,
            "cuarentena": en_cuarentena,
            "duplicados_eliminados": leidos - validos - en_cuarentena,
            "por_motivo": motivos,
        }
        print(f"readings: {resumen['readings']}")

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
    