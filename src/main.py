# Punto de entrada: flujo completo o solo tareas 4-6 desde data/staging
import argparse
import os
import time

from extract import SALIDA, extraer_todo, guardar_json
from load import guardar_todo
from transform import (cargar_staging, cruzar_meteo, cruzar_stations_pois,
                       guardar_staging, transformar_todo)


# Guarda la cuarentena en output/ (el staging vive en data/staging/)
def guardar_cuarentena(quarantine):
    guardar_json(os.path.join(SALIDA, "quarantine.json"), quarantine)


# Lee los argumentos: --solo-46 salta extracción y transformación
def leer_argumentos():
    parser = argparse.ArgumentParser(description="Pipeline Aruba")
    parser.add_argument("--solo-46", action="store_true",
                        help="solo integración y calidad desde data/staging")
    return parser.parse_args()


# Muestra el resumen final por pantalla
def mostrar_resumen(informe, pct_pois, pct_meteo, fuente, inicio):
    print("")
    print("Listo en " + str(round(time.time() - inicio, 2)) + " s")
    print("Filas staging: " + str(informe["resumen"]["filas_staging"]) +
          " | cuarentena: " + str(informe["resumen"]["filas_cuarentena"]))
    print("Cruce stations-pois: " + str(pct_pois) + "%" +
          " | cruce readings-meteo: " + str(pct_meteo) + "% (" + fuente + ")")
    print("Informe: " + os.path.join(SALIDA, "informe_calidad.json"))


# Ejecuta integración externa y carga (tareas 4-6) sobre un staging resuelto
def integrar_y_cargar(staging, quarantine, raw, inicio):
    print("3. INTEGRACIÓN EXTERNA")
    cruces, pct_pois = cruzar_stations_pois(staging["stations"], staging["pois"])
    readings, pct_meteo, fuente = cruzar_meteo(staging["readings"])
    print("4. LOAD (SQLite + SQL MySQL + analytics + calidad)")
    informe = guardar_todo(raw, staging, quarantine, cruces, pct_pois,
                           readings, pct_meteo, fuente)
    mostrar_resumen(informe, pct_pois, pct_meteo, fuente, inicio)


# Flujo completo: raw de Irene -> data/staging -> integración -> carga
def flujo_completo(inicio):
    print("1. EXTRACT (data/raw de Irene)")
    raw = extraer_todo()
    print("2. TRANSFORM (data/staging + cuarentena)")
    staging, quarantine = transformar_todo(raw)
    guardar_staging(staging)
    guardar_cuarentena(quarantine)
    integrar_y_cargar(staging, quarantine, raw, inicio)


# Tareas 4-6 solas: lee data/staging y no llama a extraer_todo()
def flujo_solo_46(inicio):
    print("TAREAS 4-6 (data/staging, sin extract)")
    staging = cargar_staging()
    integrar_y_cargar(staging, [], staging, inicio)


# Elige el flujo según los argumentos
def main():
    argumentos = leer_argumentos()
    inicio = time.time()
    if argumentos.solo_46:
        flujo_solo_46(inicio)
    else:
        flujo_completo(inicio)


if __name__ == "__main__":
    main()
