"""Puntos de entrada de los pasos 2 y 3 para el orquestador.

    python -m pipeline.fases transformacion
    python -m pipeline.fases carga [--offline]

No contiene lógica propia: reutiliza las funciones de Aitana (``transform/``) y de Matías
(``src/`` y ``run_todo.py``). Separarlas en dos procesos permite reanudar el pipeline desde la
carga sin repetir la extracción ni la transformación: todo lo que la carga necesita lo lee de
disco (data/raw, data/staging y data/cuarentena).
"""
import argparse
import os
import sys
import time


def transformacion():
    import run_todo
    from transform.run_transform import ejecutar

    ejecutar()                 # data/raw -> data/staging/*.csv y data/cuarentena/*.csv
    run_todo.csv_a_json()      # staging CSV -> contrato JSON que espera la carga


def carga(offline=False):
    """Integración externa (OSM + ERA5), carga SQLite + espejo MySQL e informe de calidad.
    offline=True no llama a Overpass ni a ERA5 (igual que run_todo.py --offline)."""
    import run_todo
    from src.extract import SALIDA

    os.makedirs(SALIDA, exist_ok=True)           # por si output/ no existe en un clon limpio
    inicio = time.time()
    raw = run_todo.leer_raw_para_informe()       # recuentos de raw para el informe de calidad
    cuarentena = run_todo.leer_cuarentena()
    (staging, cruces, readings, pct_pois, pct_meteo, fuente, fuente_pois,
     error_pois, meses_fallidos, errores_meteo) = run_todo.fase_integracion(offline)
    run_todo.fase_carga(staging, raw, cuarentena, cruces, readings, pct_pois, pct_meteo, fuente,
                        fuente_pois, inicio, offline, error_pois, meses_fallidos, errores_meteo)


FASES = {"transformacion": transformacion, "carga": carga}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m pipeline.fases")
    ap.add_argument("fase", choices=sorted(FASES))
    ap.add_argument("--offline", action="store_true", help="carga sin Overpass ni ERA5")
    args = ap.parse_args(argv)
    if args.fase == "carga":
        carga(args.offline)
    else:
        transformacion()
    return 0


if __name__ == "__main__":
    sys.exit(main())
