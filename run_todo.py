# Pipeline Aruba completo en un solo comando (único entrypoint)
import argparse
import json
import os
import sys
import time

REPO = os.path.dirname(os.path.abspath(__file__))
STAGING = os.path.join(REPO, "data", "staging")
DATASETS = ["stations", "pois", "roads", "readings", "events"]
FECHAS = {"readings": ["timestamp"], "events": ["started_at", "fin_estimado"]}


# Lee --solo-46 y devuelve las opciones
def leer_argumentos():
    parser = argparse.ArgumentParser(description="Pipeline Aruba completo")
    parser.add_argument("--solo-46", action="store_true",
                        help="salta extract/transform; usa data/staging y modo offline "
                             "(sin Overpass/ERA5)")
    parser.add_argument("--offline", action="store_true",
                        help="no usa red: salta extract y Overpass/ERA5; "
                             "carga data/staging si existe")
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


# Convierte un valor de pandas en algo que json.dumps pueda escribir
def valor_json(valor):
    import pandas as pd
    if valor is None:
        return None
    try:
        if pd.isna(valor):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(valor, "item"):
        return valor.item()
    return valor


# Convierte el staging CSV de la Tarea 3 al contrato JSON de la Tarea 4
def csv_a_json():
    import pandas as pd
    for nombre in DATASETS:
        ruta = os.path.join(STAGING, nombre + ".csv")
        if not os.path.exists(ruta):
            raise SystemExit("falta " + ruta + ", revisa la fase 2")
        # readings va a JSONL para poder recorrerlo sin cargarlo entero
        es_jsonl = nombre == "readings"
        destino = os.path.join(STAGING, nombre + (".jsonl" if es_jsonl else ".json"))
        total = 0
        with open(destino, "w", encoding="utf-8") as archivo:
            if not es_jsonl:
                archivo.write("[")
            primero = True
            for trozo in pd.read_csv(ruta, chunksize=100000):
                trozo = normalizar_fechas(nombre, trozo)
                if nombre == "events" and "fin_estimado" in trozo.columns:
                    trozo = trozo.rename(columns={"fin_estimado": "resolved_at"})
                for fila in trozo.to_dict("records"):
                    fila = {clave: valor_json(valor) for clave, valor in fila.items()}
                    if es_jsonl:
                        archivo.write(json.dumps(fila, ensure_ascii=False) + "\n")
                    else:
                        if not primero:
                            archivo.write(",")
                        archivo.write(json.dumps(fila, ensure_ascii=False))
                        primero = False
                    total += 1
            if not es_jsonl:
                archivo.write("]")
        if es_jsonl:
            viejo = os.path.join(STAGING, nombre + ".json")
            if os.path.exists(viejo):
                os.remove(viejo)
        print("   " + os.path.basename(destino) + ": " + str(total) + " filas")


# Recuenta el raw que leyó la Tarea 3 sin duplicarlo en listas de dicts
def leer_raw_para_informe():
    from transform.common import ejecuciones_de, leer_raw
    from transform.roads import cargar_roads
    from transform.run_transform import leer_events
    raw = {}
    for nombre in ("stations", "pois"):
        raw[nombre] = len(leer_raw(nombre))
    # readings y events son incrementales: cuentan la unión de ejecuciones
    raw["readings"] = sum(len(lote) for lote in
                          leer_raw("readings", ejecuciones_de("readings")))
    raw["roads"] = len(cargar_roads())
    raw["events"] = len(leer_events())
    return raw


# Junta la cuarentena de la Tarea 3 para el informe de calidad
def leer_cuarentena():
    import pandas as pd
    filas = []
    for nombre in DATASETS:
        ruta = os.path.join(REPO, "data", "cuarentena", nombre + ".csv")
        if not os.path.exists(ruta):
            continue
        for trozo in pd.read_csv(ruta, chunksize=100000):
            for fila in trozo.to_dict("records"):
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


# Fase 3: carga staging, descarga POIs OSM y cruza readings con ERA5
def fase_integracion(offline=False):
    aviso = " [OFFLINE: sin Overpass ni ERA5]" if offline else ""
    print("3. INTEGRACIÓN EXTERNA (OSM Overpass y ERA5)" + aviso)
    from src.transform import (cargar_pois, cargar_staging, cruzar_meteo,
                               cruzar_stations_pois, fusionar_pois)
    staging = cargar_staging()
    pois, fuente_pois, error_pois = cargar_pois(staging["pois"], offline)
    staging["pois"] = fusionar_pois(staging["pois"], pois)
    cruces, pct_pois = cruzar_stations_pois(staging["stations"], pois)
    readings, pct_meteo, fuente, meses_fallidos, errores_meteo = cruzar_meteo(
        staging["readings"], offline)
    return (staging, cruces, readings, pct_pois, pct_meteo, fuente, fuente_pois,
            error_pois, meses_fallidos, errores_meteo)


# Fase 4: carga SQLite, esquema MySQL y analytics; escribe el informe
def fase_carga(staging, raw, quarantine, cruces, readings,
               pct_pois, pct_meteo, fuente, fuente_pois, inicio,
               offline=False, error_pois=None, meses_fallidos=None,
               errores_meteo=None):
    print("4. LOAD (SQLite + esquema MySQL exportable, analytics y calidad)")
    from src.load import guardar_todo
    informe = guardar_todo(raw, staging, quarantine, cruces, pct_pois,
                           readings, pct_meteo, fuente, fuente_pois, offline,
                           error_pois, meses_fallidos, errores_meteo)
    mostrar_resumen(informe, pct_pois, pct_meteo, fuente, inicio, offline)
    return informe


# Muestra el resumen final con las fuentes y los porcentajes de cruce
def mostrar_resumen(informe, pct_pois, pct_meteo, fuente, inicio, offline=False):
    print("")
    print("Listo en " + str(round(time.time() - inicio, 2)) + " s")
    print("Modo: " + ("offline (sin red externa)" if offline else "online"))
    print("Filas staging: " + str(informe["resumen"]["filas_staging"]) +
          " | cuarentena: " + str(informe["resumen"]["filas_cuarentena"]))
    print("POIs: " + informe["integracion"]["pois_fuente"] +
          " | stations-pois: " + str(pct_pois) + "%" +
          " | readings-meteo: " + str(pct_meteo) + "% (" + fuente + ")")
    if informe["integracion"].get("meteo_meses_fallidos"):
        print("Meses ERA5 fallidos: " +
              ", ".join(informe["integracion"]["meteo_meses_fallidos"]))
    # Siempre se imprime, aunque el control FK devuelva 0
    huerfanos = informe.get("fk", {}).get("events_road_no_encontrado") or 0
    print("FK events -> roads sin encontrar: " + str(huerfanos) +
          " (reportados, no borrados)")
    print("FK events->roads huérfanos: " + str(huerfanos) + " (reportados)")
    print("Salida: " + os.path.join(REPO, "output"))


# Comprueba si hay staging para poder trabajar sin red
def hay_staging():
    for nombre in DATASETS:
        for extension in (".json", ".jsonl"):
            if os.path.exists(os.path.join(STAGING, nombre + extension)):
                return True
    return False


# Encadena las fases: todo, o solo 4-6 con --solo-46
def main():
    opciones = leer_argumentos()
    preparar_entorno()
    inicio = time.time()
    offline = opciones.offline or opciones.solo_46
    raw, quarantine = None, []
    if offline:
        if not hay_staging():
            raise SystemExit("MODO offline: no hay data/staging y no se llama a la "
                             "API. Ejecuta 'python run_todo.py' una vez con red o "
                             "copia data/staging desde el repo.")
        modo = "--solo-46" if opciones.solo_46 else "--offline"
        print("MODO " + modo + ": sin extract ni Overpass/ERA5; uso data/staging")
    else:
        fase_extraccion()
        raw, quarantine = fase_transformacion()
    (staging, cruces, readings, pct_pois, pct_meteo, fuente, fuente_pois,
     error_pois, meses_fallidos, errores_meteo) = fase_integracion(offline)
    if raw is None:
        raw = staging          # mismo criterio que src/main.py con --solo-46
    fase_carga(staging, raw, quarantine, cruces, readings,
               pct_pois, pct_meteo, fuente, fuente_pois, inicio,
               offline, error_pois, meses_fallidos, errores_meteo)


if __name__ == "__main__":
    main()
