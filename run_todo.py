# Pipeline Aruba completo en un solo comando
import argparse
import json
import os
import sys
import time

REPO = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(REPO, "src")
STAGING = os.path.join(REPO, "data", "staging")
DATASETS = ["stations", "pois", "roads", "readings", "events"]
FECHAS = {"readings": ["timestamp"], "events": ["started_at", "fin_estimado"]}


# Lee --solo-46 y devuelve las opciones
def leer_argumentos():
    parser = argparse.ArgumentParser(description="Pipeline Aruba completo")
    parser.add_argument("--solo-46", action="store_true",
                        help="salta extract y transform; usa data/staging")
    return parser.parse_args()


# Sitúa el proceso en la raíz del repo y deja el repo en el path
def preparar_entorno():
    os.chdir(REPO)
    if REPO not in sys.path:
        sys.path.insert(0, REPO)


# Fase 1: pide los datos a la API y los guarda en data/raw
def fase_extraccion():
    print("1. EXTRACT (API -> data/raw)")
    from extract.run import ejecutar
    ejecutar("incremental")


# Pasa las fechas del CSV a UTC con T y Z, como las espera la Tarea 4
def normalizar_fechas(nombre, tabla):
    import pandas as pd
    for columna in FECHAS.get(nombre, []):
        if columna in tabla.columns:
            fecha = pd.to_datetime(tabla[columna], utc=True, errors="coerce")
            tabla[columna] = fecha.dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    return tabla


# Convierte el staging CSV de la Tarea 3 al contrato JSON de la Tarea 4
def csv_a_json():
    import pandas as pd
    for nombre in DATASETS:
        ruta = os.path.join(STAGING, nombre + ".csv")
        if not os.path.exists(ruta):
            raise SystemExit("falta " + ruta + ", revisa la fase 2")
        tabla = normalizar_fechas(nombre, pd.read_csv(ruta))
        if nombre == "events" and "fin_estimado" in tabla.columns:
            tabla = tabla.rename(columns={"fin_estimado": "resolved_at"})
        filas = json.loads(tabla.to_json(orient="records"))
        with open(os.path.join(STAGING, nombre + ".json"), "w", encoding="utf-8") as archivo:
            json.dump(filas, archivo, ensure_ascii=False, indent=1)
        print("   " + nombre + ".json: " + str(len(filas)) + " filas")


# Reconstruye el raw que leyó la Tarea 3 para el informe de calidad
def leer_raw_para_informe():
    from transform.common import leer_raw
    from transform.roads import cargar_roads
    from transform.run_transform import leer_events
    raw = {}
    for nombre in ("stations", "pois"):
        raw[nombre] = leer_raw(nombre).to_dict("records")
    raw["roads"] = cargar_roads().to_dict("records")
    raw["readings"] = leer_raw("readings").to_dict("records")
    raw["events"] = leer_events().to_dict("records")
    return raw


# Junta la cuarentena de la Tarea 3 para el informe de calidad
def leer_cuarentena():
    import pandas as pd
    filas = []
    for nombre in DATASETS:
        ruta = os.path.join(REPO, "data", "cuarentena", nombre + ".csv")
        if not os.path.exists(ruta):
            continue
        for fila in pd.read_csv(ruta).to_dict("records"):
            fila["dataset"] = nombre
            filas.append(fila)
    return filas


# Fase 2: limpia data/raw, deja staging y recoge raw/cuarentena para el informe
def fase_transformacion():
    print("2. TRANSFORM (data/raw -> data/staging)")
    from transform.run_transform import ejecutar
    ejecutar()
    csv_a_json()
    return leer_raw_para_informe(), leer_cuarentena()


# Deja src/ delante para importar el extract.py y transform.py de Matías
def activar_src():
    sys.path.insert(0, SRC)
    for nombre in ("extract", "transform", "load"):
        sys.modules.pop(nombre, None)


# Fase 3: carga staging y cruza stations-pois y readings-meteo
def fase_integracion():
    print("3. INTEGRACIÓN EXTERNA (stations-pois y ERA5)")
    from transform import cargar_staging, cruzar_meteo, cruzar_stations_pois
    staging = cargar_staging()
    cruces, pct_pois = cruzar_stations_pois(staging["stations"], staging["pois"])
    readings, pct_meteo, fuente = cruzar_meteo(staging["readings"])
    return staging, cruces, readings, pct_pois, pct_meteo, fuente


# Fase 4: carga SQLite/SQL/analytics y escribe el informe de calidad
def fase_carga(staging, raw, quarantine, cruces, readings,
               pct_pois, pct_meteo, fuente, inicio):
    print("4. LOAD (SQLite, SQL MySQL, analytics y calidad)")
    from load import guardar_todo
    informe = guardar_todo(raw, staging, quarantine, cruces, pct_pois,
                           readings, pct_meteo, fuente)
    mostrar_resumen(informe, pct_pois, pct_meteo, fuente, inicio)
    return informe


# Muestra el resumen final con los porcentajes de cruce
def mostrar_resumen(informe, pct_pois, pct_meteo, fuente, inicio):
    print("")
    print("Listo en " + str(round(time.time() - inicio, 2)) + " s")
    print("Filas staging: " + str(informe["resumen"]["filas_staging"]) +
          " | cuarentena: " + str(informe["resumen"]["filas_cuarentena"]))
    print("Cruce stations-pois: " + str(pct_pois) + "%" +
          " | cruce readings-meteo: " + str(pct_meteo) + "% (" + fuente + ")")
    print("Salida: " + os.path.join(REPO, "output"))


# Encadena las fases: todo, o solo 4-6 con --solo-46
def main():
    opciones = leer_argumentos()
    preparar_entorno()
    inicio = time.time()
    raw, quarantine = None, []
    if opciones.solo_46:
        print("MODO --solo-46: integración y calidad desde data/staging")
    else:
        fase_extraccion()
        raw, quarantine = fase_transformacion()
    activar_src()
    staging, cruces, readings, pct_pois, pct_meteo, fuente = fase_integracion()
    if raw is None:
        raw = staging          # mismo criterio que src/main.py con --solo-46
    fase_carga(staging, raw, quarantine, cruces, readings,
               pct_pois, pct_meteo, fuente, inicio)


if __name__ == "__main__":
    main()
