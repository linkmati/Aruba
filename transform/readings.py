import numpy as np
import pandas as pd

from .common import a_utc, separar

# Q10: rangos físicamente posibles (mínimo, máximo) para cada variable
RANGOS = {
    "temperature_c": (-10, 50),
    "humidity_pct": (0, 100),
    "wind_speed_kmh": (0, 200),
    "wind_direction_deg": (0, 360),
    "pressure_hpa": (900, 1100),
    "precipitation_mm": (0, 500),
    "visibility_km": (0, 50),
    "uv_index": (0, 15),
}


def repetidas_en_lotes_anteriores(df, vistas):
    """True en las lecturas cuyo (station_id, timestamp) ya apareció en un lote anterior.
    vistas: diccionario {station_id: array con los timestamps ya vistos}. Se actualiza aquí."""
    claves = df["timestamp"].astype("int64").to_numpy()
    repetida = np.zeros(len(df), dtype=bool)
    for estacion, posiciones in df.groupby("station_id").indices.items():
        anteriores = vistas.get(estacion, np.array([], dtype="int64"))
        repetida[posiciones] = np.isin(claves[posiciones], anteriores)
        vistas[estacion] = np.concatenate([anteriores, claves[posiciones]])
    return pd.Series(repetida, index=df.index)


def limpiar_readings(df, ids_estaciones, vistas=None):
    """Reglas Q09, Q10, Q12 y Q16. Devuelve (validos, cuarentena).
    ids_estaciones: los id de stations ya limpias.
    vistas: si las lecturas llegan por lotes, el diccionario que recuerda los lotes anteriores."""
    cuarentena = []

    # Q09: fechas a UTC + hora de Aruba; la zona horaria está pendiente de confirmar
    df = a_utc(df, "timestamp")
    df["flag_zona_horaria_dudosa"] = True
    df, malos = separar(df, df["timestamp"].isna(), "Q09", "timestamp no válido")
    cuarentena.append(malos)

    # Q16: una lectura por estación y momento, en TODO el conjunto (no solo en este lote).
    # Se conserva la primera recibida; la repetida va a cuarentena (abril de 2026).
    repetida = df.duplicated(subset=["station_id", "timestamp"], keep="first")
    if vistas is not None:
        repetida = repetida | repetidas_en_lotes_anteriores(df, vistas)
    df, malos = separar(df, repetida, "Q16", "lectura duplicada (misma estación y timestamp)")
    cuarentena.append(malos)

    # Q12: la estación tiene que existir
    df, malos = separar(df, ~df["station_id"].isin(ids_estaciones), "Q12", "station_id inexistente")
    cuarentena.append(malos)

    # Q10: cada variable dentro de su rango (los vacíos también van a cuarentena)
    for columna, (minimo, maximo) in RANGOS.items():
        df[columna] = pd.to_numeric(df[columna], errors="coerce")
        fuera = ~df[columna].between(minimo, maximo)
        df, malos = separar(df, fuera, "Q10", f"{columna} fuera de rango [{minimo}, {maximo}]")
        cuarentena.append(malos)

    return df, pd.concat(cuarentena, ignore_index=True)
    