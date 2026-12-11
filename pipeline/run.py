"""Orquestador del pipeline de Aruba: un único comando para la carga completa o incremental.

Uso:
    python -m pipeline --modo completa
    python -m pipeline --modo incremental
    python -m pipeline --modo incremental --reconciliar      # relee el histórico de eventos
    python -m pipeline --modo completa --desde transformacion  # reanuda tras un fallo
    python -m pipeline --modo incremental --solo carga
    python -m pipeline --modo completa --offline            # sin red: transformación + carga sin OSM/ERA5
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


def ahora():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def cargar_env(ruta):
    """Lee un .env sencillo (CLAVE=valor) sin dependencias externas. No pisa variables ya definidas."""
    if not ruta.exists():
        return False
    for linea in ruta.read_text(encoding="utf-8").splitlines():
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        clave, valor = linea.split("=", 1)
        os.environ.setdefault(clave.strip(), valor.strip().strip('"').strip("'"))
    return True


def seleccionar(desde=None, solo=None):
    if solo:
        return [p for p in PASOS if p.nombre == solo]
    if desde:
        i = NOMBRES.index(desde)
        return list(PASOS[i:])
    return list(PASOS)


def comprobar(pasos, entorno=os.environ, buscar_modulo=importlib.util.find_spec):
    """Devuelve la lista de problemas que impedirían ejecutar (vacía si todo está bien)."""
    variables = dict.fromkeys(v for p in pasos for v in p.variables)
    problemas = [f"falta la variable {v} (cópiala de .env.example a .env)"
                 for v in variables if not entorno.get(v)]
    for p in pasos:
        try:
            encontrado = buscar_modulo(p.modulo) is not None
        except ModuleNotFoundError:
            encontrado = False
        if not encontrado:
            problemas.append(f"no existe el módulo {p.modulo} del paso «{p.nombre}»")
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
    """Ejecuta los pasos en orden. Devuelve 0 si todos terminan bien y 1 en cuanto uno falla."""
    id_ejec = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:6]
    registrar(log, {"ejecucion": id_ejec, "evento": "inicio", "modo": modo, "pasos": [p.nombre for p in pasos],
                    "reconciliar": reconciliar, "offline": offline, "momento": ahora()})
    t_total = time.monotonic()
    for p in pasos:
        cmd = comando(p, modo, reconciliar, offline)
        print(f"\n=== [{id_ejec}] {p.nombre}: {p.descripcion}\n    $ {' '.join(cmd[1:])}", flush=True)
        t0 = time.monotonic()
        codigo = lanzar(cmd, cwd=RAIZ, env={**os.environ, "PIPELINE_EJECUCION": id_ejec}).returncode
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
                    help="sin red: salta la extracción y carga sin Overpass ni ERA5 (usa data/raw ya extraída)")
    ap.add_argument("--plan", action="store_true", help="muestra los pasos y las comprobaciones sin ejecutar nada")
    ap.add_argument("--env", default=str(RAIZ / ".env"), help="fichero de configuración (por defecto .env)")
    return ap


def main(argv=None):
    args = parser().parse_args(argv)
    cargar_env(Path(args.env))
    if args.offline and not (args.desde or args.solo):
        args.desde = "transformacion"              # sin red no se puede extraer
    pasos = seleccionar(args.desde, args.solo)
    problemas = comprobar(pasos)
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
