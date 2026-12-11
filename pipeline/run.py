"""Orquestador del pipeline de Aruba: un único comando para la carga completa o incremental.

Uso:
    python -m pipeline --modo completa
    python -m pipeline --modo incremental
    python -m pipeline --modo incremental --reconciliar      # relee el histórico de eventos
    python -m pipeline --modo completa --desde transformacion  # reanuda tras un fallo
    python -m pipeline --modo incremental --solo carga
    python -m pipeline --modo completa --offline            # sin API ni fuentes externas (OSM/ERA5)
    python -m pipeline --modo completa --plan                 # muestra los pasos sin ejecutarlos

Cada paso se lanza como un proceso independiente con el mismo intérprete de Python. Si un paso
falla, el pipeline se detiene, lo registra y devuelve un código de salida distinto de 0, para que
un programador de tareas (cron, Programador de tareas de Windows, CI) lo detecte.
"""
import argparse
import importlib.util
import json
import os
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from pipeline.pasos import MODOS, NOMBRES, PASOS

RAIZ = Path(__file__).resolve().parent.parent
ENV_POR_DEFECTO = RAIZ / ".env"

# Librerías de terceros que necesitan los pasos (módulo que se importa -> paquete de requirements.txt)
DEPENDENCIAS = {"requests": "requests", "dotenv": "python-dotenv", "pandas": "pandas"}


def ahora():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def leer_env(ruta):
    """Devuelve las variables de un .env como diccionario.

    Usa python-dotenv, la misma librería que extract/config.py, para que el orquestador y la
    extracción entiendan el fichero igual (comillas, comentarios al final de línea, «export»).
    Se lee con utf-8-sig porque el Bloc de notas de Windows puede guardar el fichero con BOM."""
    try:
        from dotenv import dotenv_values
    except ImportError:                       # sin python-dotenv: lector mínimo de respaldo
        valores = {}
        for linea in ruta.read_text(encoding="utf-8-sig").splitlines():
            linea = linea.strip()
            if linea.startswith("export "):
                linea = linea[len("export "):]
            if not linea or linea.startswith("#") or "=" not in linea:
                continue
            clave, valor = (t.strip() for t in linea.split("=", 1))
            if valor[:1] in ("'", '"') and valor[-1:] == valor[:1] and len(valor) > 1:
                valor = valor[1:-1]
            elif " #" in valor:
                valor = valor.split(" #", 1)[0].rstrip()
            valores[clave] = valor
        return valores
    return {k: v for k, v in dotenv_values(ruta, encoding="utf-8-sig").items() if v is not None}


def cargar_env(ruta):
    """Carga un .env en os.environ sin pisar variables ya definidas. Devuelve False si no existe."""
    if not ruta.exists():
        return False
    for clave, valor in leer_env(ruta).items():
        os.environ.setdefault(clave, valor)
    return True


def seleccionar(desde=None, solo=None):
    if solo:
        return [p for p in PASOS if p.nombre == solo]
    if desde:
        i = NOMBRES.index(desde)
        return list(PASOS[i:])
    return list(PASOS)


def _existe(modulo, buscar_modulo):
    """(encontrado, detalle). find_spec importa el paquete padre, que puede fallar por otros motivos."""
    try:
        return buscar_modulo(modulo) is not None, ""
    except ModuleNotFoundError:
        return False, ""
    except Exception as error:               # p. ej. el __init__ del paquete lanza una excepción
        return False, f" ({type(error).__name__}: {error})"


def comprobar(pasos, entorno=os.environ, buscar_modulo=importlib.util.find_spec):
    """Devuelve la lista de problemas que impedirían ejecutar (vacía si todo está bien)."""
    variables = dict.fromkeys(v for p in pasos for v in p.variables)
    problemas = [f"falta la variable {v} (cópiala de .env.example a .env)"
                 for v in variables if not entorno.get(v)]
    for modulo, paquete in DEPENDENCIAS.items():
        if not _existe(modulo, buscar_modulo)[0]:
            problemas.append(f"falta la librería {paquete} (pip install -r requirements.txt)")
    for p in pasos:
        encontrado, detalle = _existe(p.modulo, buscar_modulo)
        if not encontrado:
            problemas.append(f"no existe el módulo {p.modulo} del paso «{p.nombre}»{detalle}")
    return problemas


def registrar(fichero, evento):
    fichero.parent.mkdir(parents=True, exist_ok=True)
    with fichero.open("a", encoding="utf-8") as f:
        f.write(json.dumps(evento, ensure_ascii=False) + "\n")


def comando(paso, modo, reconciliar=False, offline=False):
    """Línea de órdenes de un paso: python -m <comando> [--modo X] [--reconciliar] [--offline]."""
    cmd = [sys.executable, "-m", *paso.comando]
    if paso.usa_modo:
        cmd += ["--modo", modo]
    if reconciliar and paso.acepta_reconciliar:
        cmd.append("--reconciliar")
    if offline and paso.acepta_offline:
        cmd.append("--offline")
    return cmd


def ejecutar(pasos, modo, reconciliar=False, offline=False, log=RAIZ / "logs" / "pipeline.jsonl", lanzar=subprocess.run):
    """Ejecuta los pasos en orden. Devuelve 0 si todos terminan bien, 1 en cuanto uno falla y 130 si se
    interrumpe con Ctrl+C. En todos los casos deja el evento «fin» en el log."""
    id_ejec = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:6]
    registrar(log, {"ejecucion": id_ejec, "evento": "inicio", "modo": modo, "pasos": [p.nombre for p in pasos],
                    "reconciliar": reconciliar, "offline": offline, "momento": ahora()})
    t_total = time.monotonic()
    for p in pasos:
        cmd = comando(p, modo, reconciliar, offline)
        print(f"\n=== [{id_ejec}] {p.nombre}: {p.descripcion}\n    $ {' '.join(cmd[1:])}", flush=True)
        t0 = time.monotonic()
        try:
            codigo = lanzar(cmd, cwd=RAIZ, env={**os.environ, "PIPELINE_EJECUCION": id_ejec}).returncode
        except KeyboardInterrupt:
            registrar(log, {"ejecucion": id_ejec, "evento": "paso", "paso": p.nombre, "modo": modo,
                            "estado": "interrumpido", "duracion_s": round(time.monotonic() - t0, 1),
                            "momento": ahora()})
            registrar(log, {"ejecucion": id_ejec, "evento": "fin", "estado": "interrumpido", "paso_fallido": p.nombre,
                            "duracion_s": round(time.monotonic() - t_total, 1), "momento": ahora()})
            print(f"\nINTERRUMPIDO en el paso «{p.nombre}». Reanuda con: "
                  f"python -m pipeline --modo {modo} --desde {p.nombre}", file=sys.stderr)
            return 130
        estado = "ok" if codigo == 0 else "error"
        registrar(log, {"ejecucion": id_ejec, "evento": "paso", "paso": p.nombre, "modo": modo, "estado": estado,
                        "codigo_salida": codigo, "duracion_s": round(time.monotonic() - t0, 1), "momento": ahora()})
        if codigo != 0:
            print(f"\nERROR: el paso «{p.nombre}» terminó con código {codigo}. Pipeline detenido.\n"
                  f"  Corrige el error y reanuda con: python -m pipeline --modo {modo} --desde {p.nombre}",
                  file=sys.stderr)
            registrar(log, {"ejecucion": id_ejec, "evento": "fin", "estado": "error", "paso_fallido": p.nombre,
                            "duracion_s": round(time.monotonic() - t_total, 1), "momento": ahora()})
            return 1
    registrar(log, {"ejecucion": id_ejec, "evento": "fin", "estado": "ok",
                    "duracion_s": round(time.monotonic() - t_total, 1), "momento": ahora()})
    print(f"\nOK: pipeline {modo} terminado en {time.monotonic() - t_total:.0f} s (ejecución {id_ejec}).")
    return 0


def parser():
    ap = argparse.ArgumentParser(prog="python -m pipeline", description="Pipeline de carga de Aruba (Fase 2).")
    ap.add_argument("--modo", required=True, choices=MODOS,
                    help="completa: recarga todo; incremental: solo lo nuevo desde la última marca de agua")
    grupo = ap.add_mutually_exclusive_group()
    grupo.add_argument("--desde", choices=NOMBRES, help="empieza en este paso (para reanudar tras un fallo)")
    grupo.add_argument("--solo", choices=NOMBRES, help="ejecuta únicamente este paso")
    ap.add_argument("--reconciliar", action="store_true", help="relee el histórico de eventos (solo extracción)")
    ap.add_argument("--offline", action="store_true",
                    help="sin API ni fuentes externas: salta la extracción y carga sin Overpass ni ERA5 "
                         "(usa la data/raw ya extraída; MySQL local sí se usa si está arrancado)")
    ap.add_argument("--plan", action="store_true", help="muestra los pasos y las comprobaciones sin ejecutar nada")
    ap.add_argument("--env", help="fichero de configuración (por defecto .env en la raíz del repositorio)")
    return ap


def main(argv=None):
    args = parser().parse_args(argv)
    env_encontrado = cargar_env(Path(args.env) if args.env else ENV_POR_DEFECTO)
    if args.offline and not (args.desde or args.solo):
        args.desde = "transformacion"              # sin red no se puede extraer
    pasos = seleccionar(args.desde, args.solo)
    problemas = comprobar(pasos)
    if args.env and not env_encontrado:
        problemas.insert(0, f"no existe el fichero de configuración {args.env}")
    if args.offline and any(p.nombre == "extraccion" for p in pasos):
        problemas.append("--offline no se puede combinar con el paso de extracción")
    if args.plan:
        for i, p in enumerate(pasos, 1):
            linea = " ".join(["python"] + comando(p, args.modo, args.reconciliar, args.offline)[1:])
            print(f"{i}. {p.nombre:<15} {linea}\n   {'':<15} {p.descripcion}")
        print("\nComprobaciones:", "todo correcto" if not problemas else "")
        for pr in problemas:
            print("  -", pr)
        return 0 if not problemas else 2
    if problemas:
        print("No se puede ejecutar el pipeline:", *[f"  - {pr}" for pr in problemas], sep="\n", file=sys.stderr)
        return 2
    return ejecutar(pasos, args.modo, args.reconciliar, args.offline)


if __name__ == "__main__":
    sys.exit(main())
