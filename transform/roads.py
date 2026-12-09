import pandas as pd

from .common import leer_raw, fuera_de_aruba, separar, a_wkt


def cargar_roads():
    """Junta el listado paginado y las vías recuperadas con /roads/{id}."""
    df = leer_raw("roads")
    ejecucion = df["_ejecucion"].iloc[0]
    try:
        detalle = leer_raw("roads_detalle", ejecucion)
        df = pd.concat([df, detalle], ignore_index=True)
    except FileNotFoundError:
        pass   # en esa ejecución no hizo falta recuperar ninguna
    return df


def limpiar_roads(df):
    """Aplica las reglas Q01-Q04 y Q11. Devuelve (validos, cuarentena)."""
    cuarentena = []

    # Q01: el listado repite vías -> una fila por id
    antes = len(df)
    df = df.drop_duplicates(subset="id", keep="last")
    print(f"roads: {antes} filas -> {len(df)} ids únicos")

    # Tipado correcto
    df["lanes"] = pd.to_numeric(df["lanes"], errors="coerce").astype("Int64")
    df["speed_limit_kmh"] = pd.to_numeric(df["speed_limit_kmh"], errors="coerce").astype("Int64")
    df["length_m"] = pd.to_numeric(df["length_m"], errors="coerce")

    # Q11: inicio y fin del tramo dentro de Aruba
    df, malos = separar(df, fuera_de_aruba(df, "start_lat", "start_lon"), "Q11", "inicio fuera de Aruba")
    cuarentena.append(malos)
    df, malos = separar(df, fuera_de_aruba(df, "end_lat", "end_lon"), "Q11", "fin fuera de Aruba")
    cuarentena.append(malos)

    # Q02: geometría [lat, lon] -> WKT (lon lat)
    df["geometry_wkt"] = df["geometry"].apply(lambda g: a_wkt(g, "latlon"))

    # Q03: tramos que empiezan y acaban en el mismo punto (no se borran, se marcan)
    df["flag_degenerado"] = (df["start_lat"] == df["end_lat"]) & (df["start_lon"] == df["end_lon"])

    # Q04: calles residenciales con límite raro
    df["flag_velocidad_atipica"] = (df["road_type"] == "residential") & (df["speed_limit_kmh"] > 50)

    return df.drop(columns="geometry"), pd.concat(cuarentena, ignore_index=True)
    