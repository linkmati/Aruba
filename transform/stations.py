import pandas as pd

from .common import leer_raw, fuera_de_aruba, separar

DISTRITOS = {"Noord", "Santa Cruz", "Oranjestad", "Paradera", "Savaneta", "San Nicolaas"}


def limpiar_stations(df):
    """Reglas Q11 y Q14. Devuelve (validos, cuarentena)."""
    cuarentena = []

    df = df.drop_duplicates(subset="id", keep="last")

    # Tipado
    df["elevation_m"] = pd.to_numeric(df["elevation_m"], errors="coerce")
    df["is_active"] = df["is_active"].astype(bool)

    # Q11: coordenadas dentro de Aruba
    df, malos = separar(df, fuera_de_aruba(df), "Q11", "coordenadas fuera de Aruba")
    cuarentena.append(malos)

    # Q14: el distrito tiene que ser uno de los 6 conocidos
    df, malos = separar(df, ~df["district"].isin(DISTRITOS), "Q14", "distrito desconocido")
    cuarentena.append(malos)

    return df, pd.concat(cuarentena, ignore_index=True)
    