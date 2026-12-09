# Punto de entrada del pipeline: python3 src/main.py
import os
import time

from extract import SALIDA, extraer_todo, guardar_estado, guardar_json
from load import guardar_todo
from transform import cruzar_meteo, cruzar_stations_pois, transformar_todo


# Guarda staging y cuarentena en output/
def guardar_capas(staging, quarantine):
    for nombre, filas in staging.items():
        ruta = os.path.join(SALIDA, "staging", nombre + ".json")
        guardar_json(ruta, filas)
    guardar_json(os.path.join(SALIDA, "quarantine.json"), quarantine)


# Muestra el resumen final por pantalla
def mostrar_resumen(informe, pct_pois, pct_meteo, fuente, inicio):
    print("")
    print("Listo en " + str(round(time.time() - inicio, 2)) + " s")
    print("Filas staging: " + str(informe["resumen"]["filas_staging"]) +
          " | cuarentena: " + str(informe["resumen"]["filas_cuarentena"]))
    print("Cruce stations-pois: " + str(pct_pois) + "%" +
          " | cruce readings-meteo: " + str(pct_meteo) + "% (" + fuente + ")")
    print("Informe: " + os.path.join(SALIDA, "informe_calidad.json"))


# Ejecuta extract -> transform -> load
def main():
    inicio = time.time()
    print("1. EXTRACT (raw)")
    raw, nuevas, limites = extraer_todo()
    for nombre, cantidad in nuevas.items():
        print("   " + nombre + ": " + str(cantidad) + " nuevas, " +
              str(len(raw[nombre])) + " en raw")
    print("2. TRANSFORM (staging + cuarentena)")
    staging, quarantine = transformar_todo(raw)
    guardar_capas(staging, quarantine)
    print("3. INTEGRACIÓN EXTERNA")
    cruces, pct_pois = cruzar_stations_pois(staging["stations"], staging["pois"])
    readings, pct_meteo, fuente = cruzar_meteo(staging["readings"])
    print("4. LOAD (SQLite + SQL MySQL + analytics + calidad)")
    informe = guardar_todo(raw, staging, quarantine, cruces, pct_pois,
                           readings, pct_meteo, fuente)
    guardar_estado(limites)
    mostrar_resumen(informe, pct_pois, pct_meteo, fuente, inicio)


if __name__ == "__main__":
    main()
