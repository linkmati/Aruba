import json
import requests
from pathlib import Path
from .client import get

MAX_PAGINA = {"stations": 20, "pois": 50, "roads": 20}   # máximos según /openapi.json
IDS_ROADS = Path("data/roads_ids_conocidos.json")


def paginar(endpoint, tam_pagina=None, **filtros):
    """Recorre todas las páginas de un catálogo con offset."""
    tam_pagina = tam_pagina or MAX_PAGINA[endpoint]
    filas, offset = [], 0
    while True:
        d = get(endpoint, {"limit": tam_pagina, "offset": offset, **filtros})
        filas += d["items"]
        if not d["has_more"]:
            return filas, d["total"]
        offset += tam_pagina


def extraer_catalogo(endpoint):
    filas, total = paginar(endpoint)
    unicos = {f["id"]: f for f in filas}
    print(f"{endpoint}: total API {total} | filas {len(filas)} | ids únicos {len(unicos)}")
    return unicos, total


def guardar_ids(unicos):
    """Guarda los ids encontrados para no perderlos si se corta la conexión."""
    IDS_ROADS.write_text(json.dumps(sorted(unicos)))


def extraer_roads():
    unicos, total = extraer_catalogo("roads")

    # 1) ids de cargas anteriores que faltan -> /roads/{id}
    conocidos = set(json.loads(IDS_ROADS.read_text())) if IDS_ROADS.exists() else set()
    for rid in conocidos - unicos.keys():
        try:
            unicos[rid] = get(f"roads/{rid}")
        except requests.HTTPError:
            print(f"  roads/{rid} ya no existe")
    guardar_ids(unicos)
    print(f"  tras /roads/{{id}}: {len(unicos)} de {total}")

    # 2) pasadas extra (por tipo y con otros tamaños de página) hasta completar
    tipos = [t["value"] for t in get("roads/types")]
    pasadas = [{"road_type": t} for t in tipos] + [{"tam_pagina": n} for n in range(19, 4, -1)]
    for p in pasadas:
        if len(unicos) >= total:
            break
        filas, _ = paginar("roads", **p)
        unicos.update({f["id"]: f for f in filas})
        guardar_ids(unicos)                      # progreso guardado en cada pasada
        print(f"  pasada {p}: {len(unicos)} de {total}")

    if len(unicos) < total:
        print(f"  AVISO: faltan {total - len(unicos)} vías")
    return unicos, total


def extraer_catalogos():
    return {
        "stations": extraer_catalogo("stations")[0],
        "pois": extraer_catalogo("pois")[0],
        "roads": extraer_roads()[0],
    }
