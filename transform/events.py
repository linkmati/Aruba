import pandas as pd

from .common import a_utc, fuera_de_aruba, separar, a_wkt

TIPOS = {"accident", "medical_emergency", "lane_closure", "fire", "power_outage",
         "public_event", "flood", "hazmat_spill", "storm", "construction"}
SEVERIDADES = {"low", "medium", "high", "critical"}


def limpiar_events(df, ids_roads):
    """Reglas Q02, Q07, Q08, Q09, Q11 y Q15. Devuelve (validos, cuarentena).
    ids_roads: los id de roads ya limpias."""
    cuarentena = []

    df = df.drop_duplicates(subset="id", keep="last")

    # Q09: fechas a UTC + hora de Aruba
    df = a_utc(df, "started_at")
    df = a_utc(df, "resolved_at")
    df["_extraido_en"] = pd.to_datetime(df["_extraido_en"], utc=True)
    df, malos = separar(df, df["started_at"].isna(), "Q09", "started_at no válido")
    cuarentena.append(malos)

    # Q11: coordenadas dentro de Aruba
    df, malos = separar(df, fuera_de_aruba(df), "Q11", "coordenadas fuera de Aruba")
    cuarentena.append(malos)

    # Q15: tipo y gravedad conocidos
    df, malos = separar(df, ~df["type"].isin(TIPOS), "Q15", "tipo de evento desconocido")
    cuarentena.append(malos)
    df, malos = separar(df, ~df["severity"].isin(SEVERIDADES), "Q15", "gravedad desconocida")
    cuarentena.append(malos)

    # Q02: geometría [lon, lat] -> WKT (lon lat)
    df["geometry_wkt"] = df["geometry"].apply(lambda g: a_wkt(g, "lonlat"))

    # Q07: cómo se une cada evento a una carretera
    df.loc[~df["road_id"].isin(ids_roads), "road_id"] = None   # road_id que no existe -> nulo
    df["metodo_union"] = df["road_id"].notna().map({True: "road_id", False: "proximidad"})

    # Q08: resolved_at es una duración prevista, no un cierre real
    df = df.rename(columns={"resolved_at": "fin_estimado", "resolved_at_aruba": "fin_estimado_aruba"})
    df["flag_fin_futuro"] = df["fin_estimado"] > df["_extraido_en"]

    return df.drop(columns="geometry"), pd.concat(cuarentena, ignore_index=True)

# Campos que, si cambian, crean una versión nueva del evento
CAMPOS_VERSION = ["type", "severity", "title", "description", "latitude", "longitude",
                  "radius_m", "road_id", "fin_estimado", "estado"]


def calcular_hash(df):
    """Un código por fila que cambia si cambia cualquiera de CAMPOS_VERSION."""
    return pd.util.hash_pandas_object(df[CAMPOS_VERSION].astype(str), index=False).astype(str)


def actualizar_historial(nuevos, historial=None):
    """SCD tipo 2 (Q13): guarda una versión nueva de cada evento que cambia.
    nuevos: eventos limpios de esta ejecución. historial: el de ejecuciones anteriores."""
    ahora = nuevos["_extraido_en"].max()
    nuevos = nuevos.copy()
    nuevos["estado"] = nuevos["flag_fin_futuro"].map({True: "activo", False: "resuelto_estimado"})
    nuevos["hash"] = calcular_hash(nuevos)

    # Primera ejecución: todo es versión nueva
    if historial is None or historial.empty:
        nuevos["valido_desde"] = ahora
        nuevos["valido_hasta"] = pd.NaT
        nuevos["es_actual"] = True
        return nuevos
    # Al leer el historial de un archivo, las fechas y True/False llegan como texto
    historial = historial.copy()

    for col in ["valido_desde", "valido_hasta"]:
        historial[col] = pd.to_datetime(historial[col], utc=True)
    historial["es_actual"] = historial["es_actual"].astype(bool)
    # Comparar con la versión actual guardada
    actuales = historial.loc[historial["es_actual"], ["id", "hash"]]
    cruce = nuevos.merge(actuales, on="id", how="left", suffixes=("", "_anterior"))
    ids_nuevos = cruce.loc[cruce["hash_anterior"].isna(), "id"]
    ids_cambiados = cruce.loc[cruce["hash_anterior"].notna()
                              & (cruce["hash"] != cruce["hash_anterior"]), "id"]

    # Cerrar las versiones anteriores de los que han cambiado
    cerrar = historial["es_actual"] & historial["id"].isin(ids_cambiados)
    historial.loc[cerrar, "valido_hasta"] = ahora
    historial.loc[cerrar, "es_actual"] = False

    # Añadir las versiones nuevas
    a_insertar = nuevos[nuevos["id"].isin(ids_nuevos) | nuevos["id"].isin(ids_cambiados)].copy()
    a_insertar["valido_desde"] = ahora
    a_insertar["valido_hasta"] = pd.NaT
    a_insertar["es_actual"] = True

    print(f"historial events: {len(ids_nuevos)} nuevos, {len(ids_cambiados)} con cambios")
    return pd.concat([historial, a_insertar], ignore_index=True)
