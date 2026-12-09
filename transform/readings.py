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


def limpiar_readings(df, ids_estaciones):
    """Reglas Q09, Q10, Q12 y duplicados. Devuelve (validos, cuarentena).
    ids_estaciones: los id de stations ya limpias."""
    cuarentena = []

    # Duplicados: una lectura por estación y momento
    df = df.drop_duplicates(subset=["station_id", "timestamp"], keep="last")

    # Q09: fechas a UTC + hora de Aruba; la zona horaria está pendiente de confirmar
    df = a_utc(df, "timestamp")
    df["flag_zona_horaria_dudosa"] = True
    df, malos = separar(df, df["timestamp"].isna(), "Q09", "timestamp no válido")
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
    