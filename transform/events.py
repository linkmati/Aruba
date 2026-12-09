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
    