from datetime import datetime, timedelta, timezone

UN_MICRO = timedelta(microseconds=1)
DIAS_VENTANA = 30   # 30 días x 288 = 8.640 lecturas por estación < 10.000


def ventanas(desde, hasta, dias=DIAS_VENTANA):
    """Divide [desde, hasta] en ventanas sin huecos ni solapes.
    La API incluye 'from' y 'to', así que cada ventana termina
    1 microsegundo antes de que empiece la siguiente."""
    actual = desde
    while actual <= hasta:
        fin = min(actual + timedelta(days=dias) - UN_MICRO, hasta)
        yield actual, fin
        actual = fin + UN_MICRO


def iso(dt):
    """Fecha en UTC con el formato que acepta la API."""
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
