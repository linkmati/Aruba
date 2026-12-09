import pandas as pd

from .common import leer_raw, fuera_de_aruba, separar


def limpiar_pois(df):
    """Reglas Q05, Q06 y Q11. Devuelve (validos, cuarentena)."""
    cuarentena = []

    df = df.drop_duplicates(subset="id", keep="last")

    # Q05: dirección vacía ("" o solo espacios) -> nulo de verdad
    df["address"] = df["address"].replace(r"^\s*$", None, regex=True)

    # Q06: capacidad casi siempre nula; se conserva y se marca si existe
    df["capacity"] = pd.to_numeric(df["capacity"], errors="coerce").astype("Int64")
    df["tiene_capacidad"] = df["capacity"].notna()

    # Q11: coordenadas dentro de Aruba
    df, malos = separar(df, fuera_de_aruba(df), "Q11", "coordenadas fuera de Aruba")
    cuarentena.append(malos)

    return df, pd.concat(cuarentena, ignore_index=True)
    