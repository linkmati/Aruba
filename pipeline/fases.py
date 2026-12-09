"""Puntos de entrada de los pasos 2 y 3 para el orquestador.

    python -m pipeline.fases transformacion
    python -m pipeline.fases carga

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


def carga():
    import run_todo
    from src.extract import SALIDA

    os.makedirs(SALIDA, exist_ok=True)           # src/load.py no crea output/ antes de abrir SQLite
    inicio = time.time()
    raw = run_todo.leer_raw_para_informe()       # para comparar con la Fase 1 en el informe
    cuarentena = run_todo.leer_cuarentena()
    staging, cruces, readings, pct_pois, pct_meteo, fuente = run_todo.fase_integracion()
    run_todo.fase_carga(staging, raw, cuarentena, cruces, readings, pct_pois, pct_meteo, fuente, inicio)


FASES = {"transformacion": transformacion, "carga": carga}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m pipeline.fases")
    ap.add_argument("fase", choices=sorted(FASES))
    FASES[ap.parse_args(argv).fase]()
    return 0


if __name__ == "__main__":
    sys.exit(main())
