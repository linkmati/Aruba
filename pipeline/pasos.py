"""Pasos del pipeline, en el orden en que se ejecutan.

Cada paso se lanza como un proceso aparte con ``python -m <comando...>``:

1. extraccion      -> ``extract.run`` (Irene, Tarea 2)
2. transformacion  -> ``transform.run_transform`` (Aitana, Tarea 3) + conversión a JSON
3. carga           -> integración OSM/ERA5, carga SQLite + MySQL y calidad (Matías y Rafa, Tareas 4-6)

Los pasos 2 y 3 pasan por ``pipeline.fases``, que solo llama a las funciones que ya existen en
el repositorio (``transform/``, ``src/`` y ``run_todo.py``) sin duplicarlas. Si un compañero
cambia el nombre de su módulo o sus argumentos, solo hay que tocar esta lista.
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Paso:
    nombre: str                  # nombre corto que se usa en --desde y --solo
    comando: tuple               # lo que va detrás de «python -m»
    descripcion: str
    usa_modo: bool = False       # el módulo entiende --modo completa|incremental
    acepta_reconciliar: bool = False
    acepta_offline: bool = False # entiende --offline (sin Overpass ni ERA5)
    variables: tuple = field(default_factory=tuple)   # variables de entorno que necesita

    @property
    def modulo(self):
        return self.comando[0]


PASOS = (
    Paso("extraccion", ("extract.run",),
         "API de Aruba -> data/raw (JSON comprimido + metadatos, marcas de agua)",
         usa_modo=True, acepta_reconciliar=True, variables=("API_BASE_URL",)),
    Paso("transformacion", ("pipeline.fases", "transformacion"),
         "data/raw -> data/staging (tipos, UTC, duplicados, rangos, SCD2) + data/cuarentena"),
    Paso("carga", ("pipeline.fases", "carga"),
         "POIs OSM y ERA5 -> modelo estrella (SQLite + espejo MySQL) + informe de calidad",
         acepta_offline=True),
)

NOMBRES = tuple(p.nombre for p in PASOS)
MODOS = ("completa", "incremental")
