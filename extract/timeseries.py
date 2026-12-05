from datetime import datetime, timezone
from .client import get
from .config import MAX_LIMIT
from .windows import ventanas, iso, UN_MICRO

INICIO_HISTORICO = datetime(2019, 12, 31, 23, 0, tzinfo=timezone.utc)   # primera lectura (Fase 1)


def pedir_ventana(path, desde, hasta, **filtros):
    """Pide una ventana. Si llegan 10.000 filas, la API puede haber cortado:
    se parte la ventana en dos y se piden por separado."""
    filas = get(path, {"from": iso(desde), "to": iso(hasta), "limit": MAX_LIMIT, **filtros})
    if len(filas) >= MAX_LIMIT:
        mitad = desde + (hasta - desde) / 2
        print(f"  {path}: {len(filas)} filas, se parte la ventana {iso(desde)} - {iso(hasta)}")
        return pedir_ventana(path, desde, mitad, **filtros) + pedir_ventana(path, mitad + UN_MICRO, hasta, **filtros)
    return filas


def extraer_lecturas(ids_estaciones, desde, hasta):
    """/stations/{id}/readings (no documentado), por ventanas."""
    todas = []
    for st in ids_estaciones:
        n = 0
        for a, b in ventanas(desde, hasta):
            filas = pedir_ventana(f"stations/{st}/readings", a, b)
            todas += filas
            n += len(filas)
        print(f"  lecturas {st}: {n}")
    return todas


def extraer_eventos(desde, hasta):
    """/events (no documentado), por ventanas."""
    todos = []
    for a, b in ventanas(desde, hasta):
        todos += pedir_ventana("events", a, b)
    print(f"  eventos: {len(todos)}")
    return todos


def detalle_eventos(ids_eventos):
    """/events/{id} (no documentado): estado actual de cada evento."""
    return [get(f"events/{eid}") for eid in ids_eventos]


def eventos_abiertos(eventos, ahora=None):
    """Eventos que todavía no se han resuelto: hay que volver a consultarlos."""
    ahora = iso(ahora or datetime.now(timezone.utc))
    return [e["id"] for e in eventos if e["resolved_at"] > ahora]
