"""Pruebas unitarias de la transformación (Tarea 3).
Uso:  python -m pytest"""
import pandas as pd

from transform.common import a_wkt, fuera_de_aruba, separar
from transform.roads import limpiar_roads
from transform.readings import limpiar_readings
from transform.events import limpiar_events, actualizar_historial


# ---------- Funciones comunes ----------

def test_a_wkt_da_la_vuelta_a_roads():
    # roads viene en [lat, lon]; WKT siempre va (lon lat)
    assert a_wkt([[12.5, -70.0], [12.6, -70.1]], "latlon") == "LINESTRING(-70.0 12.5, -70.1 12.6)"


def test_a_wkt_respeta_events():
    # events ya viene en [lon, lat]
    assert a_wkt([[-70.0, 12.5]], "lonlat") == "POINT(-70.0 12.5)"


def test_a_wkt_geometria_vacia():
    assert a_wkt(None, "latlon") is None


def test_fuera_de_aruba():
    df = pd.DataFrame({"latitude": [12.5, 40.4, None], "longitude": [-70.0, -3.7, -70.0]})
    assert fuera_de_aruba(df).tolist() == [False, True, True]


def test_separar_anota_regla_y_motivo():
    df = pd.DataFrame({"x": [1, 2, 3]})
    validos, malos = separar(df, df["x"] > 2, "Q99", "demasiado grande")
    assert len(validos) == 2
    assert malos["regla_id"].tolist() == ["Q99"]
    assert malos["motivo"].tolist() == ["demasiado grande"]


# ---------- Roads ----------

def via(id_via, **cambios):
    base = {"id": id_via, "name": "Calle", "road_type": "residential",
            "start_lat": 12.5, "start_lon": -70.0, "end_lat": 12.51, "end_lon": -70.0,
            "lanes": 2, "speed_limit_kmh": 30, "length_m": 100.0,
            "geometry": [[12.5, -70.0], [12.51, -70.0]]}
    return {**base, **cambios}


def test_roads_quita_duplicados():
    df = pd.DataFrame([via("r1"), via("r1"), via("r2")])
    validos, _ = limpiar_roads(df)
    assert sorted(validos["id"]) == ["r1", "r2"]


def test_roads_marca_tramo_degenerado():
    df = pd.DataFrame([via("r1", end_lat=12.5)])     # empieza y acaba en el mismo punto
    validos, _ = limpiar_roads(df)
    assert validos["flag_degenerado"].iloc[0]


def test_roads_marca_velocidad_atipica():
    df = pd.DataFrame([via("r1", speed_limit_kmh=80)])
    validos, _ = limpiar_roads(df)
    assert validos["flag_velocidad_atipica"].iloc[0]


# ---------- Readings ----------

def lectura(**cambios):
    base = {"station_id": "s1", "timestamp": "2026-12-05T09:00:00Z",
            "temperature_c": 28, "humidity_pct": 70, "wind_speed_kmh": 20,
            "wind_direction_deg": 90, "pressure_hpa": 1014, "precipitation_mm": 0,
            "visibility_km": 12, "uv_index": 3}
    return {**base, **cambios}


def test_readings_temperatura_imposible_a_cuarentena():
    df = pd.DataFrame([lectura(), lectura(timestamp="2026-12-05T09:05:00Z", temperature_c=200)])
    validos, malos = limpiar_readings(df, ["s1"])
    assert len(validos) == 1
    assert malos["regla_id"].tolist() == ["Q10"]


def test_readings_estacion_inexistente_a_cuarentena():
    df = pd.DataFrame([lectura(station_id="s9")])
    validos, malos = limpiar_readings(df, ["s1"])
    assert len(validos) == 0
    assert malos["regla_id"].tolist() == ["Q12"]


# ---------- Events ----------

def evento(id_evento, **cambios):
    base = {"id": id_evento, "type": "accident", "severity": "high", "title": "t",
            "description": "d", "latitude": 12.5, "longitude": -70.0, "radius_m": 10,
            "road_id": "r1", "geometry": [[-70.0, 12.5]],
            "started_at": "2026-12-01T00:00:00Z", "resolved_at": "2026-12-10T00:00:00Z",
            "_extraido_en": "2026-12-05T00:00:00+00:00"}
    return {**base, **cambios}


def test_events_metodo_union():
    df = pd.DataFrame([evento("e1"), evento("e2", road_id=None), evento("e3", road_id="no_existe")])
    validos, _ = limpiar_events(df, ["r1"])
    assert validos["metodo_union"].tolist() == ["road_id", "proximidad", "proximidad"]


def test_events_tipo_desconocido_a_cuarentena():
    df = pd.DataFrame([evento("e1", type="meteorito")])
    validos, malos = limpiar_events(df, ["r1"])
    assert len(validos) == 0
    assert malos["regla_id"].tolist() == ["Q15"]


def test_historial_es_idempotente():
    limpios, _ = limpiar_events(pd.DataFrame([evento("e1")]), ["r1"])
    h1 = actualizar_historial(limpios)
    h2 = actualizar_historial(limpios, h1)          # misma carga otra vez
    assert len(h2) == 1


def test_historial_crea_version_si_cambia():
    antes, _ = limpiar_events(pd.DataFrame([evento("e1")]), ["r1"])
    despues, _ = limpiar_events(pd.DataFrame([evento("e1", severity="critical")]), ["r1"])
    h = actualizar_historial(despues, actualizar_historial(antes))
    assert len(h) == 2
    assert h["es_actual"].tolist() == [False, True]





def test_readings_duplicada_en_el_mismo_lote():
    df = pd.DataFrame([lectura(), lectura(temperature_c=30)])      # mismo momento, otro valor
    validos, malos = limpiar_readings(df, ["s1"])
    assert validos["temperature_c"].tolist() == [28]                # se queda la primera
    assert malos["regla_id"].tolist() == ["Q16"]


def test_readings_duplicada_entre_lotes():
    vistas = {}
    lote1 = pd.DataFrame([lectura()])
    lote2 = pd.DataFrame([lectura(temperature_c=30),
                          lectura(timestamp="2026-12-05T09:05:00Z")])
    v1, _ = limpiar_readings(lote1, ["s1"], vistas)
    v2, malos = limpiar_readings(lote2, ["s1"], vistas)
    assert len(v1) == 1 and len(v2) == 1                           # la repetida no pasa
    assert malos["regla_id"].tolist() == ["Q16"]

    