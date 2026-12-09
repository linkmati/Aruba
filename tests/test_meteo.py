# Prueba manual del fallback de meteo: sin red el cruce debe ser 0%, no 100%
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
from src import transform


LECTURA = {"id": "r1", "station_id": "s1", "timestamp": "2026-11-07T01:35:00Z",
           "temperature_c": 28.0, "humidity_pct": 70.0, "wind_speed_kmh": None,
           "wind_direction_deg": None, "pressure_hpa": None,
           "precipitation_mm": 0.0, "visibility_km": None, "uv_index": None}


class MeteoSinRedTest(unittest.TestCase):
    # Simula Open-Meteo caído y comprueba que no se usa la media local
    def test_sin_red_da_cero(self):
        with mock.patch.object(transform, "pedir_meteo", return_value=None):
            salida, pct, fuente, meses, errores = transform.cruzar_meteo([LECTURA])
        filas = list(salida)
        self.assertEqual(pct, 0.0)
        self.assertEqual(fuente, "ERA5_no_disponible")
        self.assertIsNone(filas[0]["meteo_temp_c"])
        self.assertEqual(meses, ["2026-11"])
        self.assertEqual(errores, [])

    # En offline no se llama a la red y la fuente lo dice
    def test_offline_no_pide_red(self):
        with mock.patch.object(transform, "pedir_meteo") as pedir:
            salida, pct, fuente, meses, errores = transform.cruzar_meteo(
                [LECTURA], offline=True)
            pedir.assert_not_called()
        self.assertEqual(pct, 0.0)
        self.assertIn("offline", fuente)
        self.assertEqual(len(list(salida)), 1)

    # Fuerza un timeout de requests y comprueba que pedir_meteo devuelve None
    def test_timeout_devuelve_none(self):
        errores = []
        with mock.patch("requests.get", side_effect=TimeoutError):
            self.assertIsNone(transform.pedir_meteo(
                "2026-11-07", "2026-11-08", errores))
        self.assertEqual(errores[0]["error"], "TimeoutError")


if __name__ == "__main__":
    unittest.main()
