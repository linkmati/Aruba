"""Tests del orquestador. Se ejecutan con «pytest» o con «python -m unittest discover tests»."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from pipeline import run
from pipeline.pasos import NOMBRES, PASOS

ENTORNO_OK = {"API_BASE_URL": "http://api.test/api/v1"}


class Lanzador:
    """Sustituye a subprocess.run: apunta los comandos y falla en el paso indicado."""

    def __init__(self, falla_en=None, interrumpe_en=None):
        self.comandos, self.falla_en, self.interrumpe_en = [], falla_en, interrumpe_en

    def __call__(self, cmd, cwd=None, env=None):
        self.comandos.append(cmd)
        if paso_de(cmd) == self.interrumpe_en:
            raise KeyboardInterrupt
        return SimpleNamespace(returncode=1 if paso_de(cmd) == self.falla_en else 0)


def paso_de(cmd):
    """Nombre del paso a partir de la línea de órdenes que lanza el orquestador."""
    tras_m = cmd[cmd.index("-m") + 1:]
    return "extraccion" if tras_m[0] == "extract.run" else tras_m[1]


class TestSeleccion(unittest.TestCase):
    def test_orden_completo(self):
        self.assertEqual([p.nombre for p in run.seleccionar()], list(NOMBRES))
        self.assertEqual(NOMBRES[0], "extraccion")
        self.assertEqual(NOMBRES, ("extraccion", "transformacion", "carga"))

    def test_desde_reanuda_en_el_paso_indicado(self):
        self.assertEqual([p.nombre for p in run.seleccionar(desde="transformacion")], ["transformacion", "carga"])

    def test_solo_un_paso(self):
        self.assertEqual([p.nombre for p in run.seleccionar(solo="carga")], ["carga"])

    def test_desde_y_solo_son_incompatibles(self):
        with self.assertRaises(SystemExit):
            run.parser().parse_args(["--modo", "completa", "--desde", "carga", "--solo", "transformacion"])

    def test_modo_obligatorio_y_valido(self):
        with self.assertRaises(SystemExit):
            run.parser().parse_args([])
        with self.assertRaises(SystemExit):
            run.parser().parse_args(["--modo", "parcial"])


class TestComprobaciones(unittest.TestCase):
    def test_todo_correcto(self):
        self.assertEqual(run.comprobar(PASOS, ENTORNO_OK, buscar_modulo=lambda m: object()), [])

    def test_detecta_variables_que_faltan(self):
        problemas = run.comprobar(PASOS, {}, buscar_modulo=lambda m: object())
        self.assertEqual(len(problemas), 1)
        self.assertIn("API_BASE_URL", problemas[0])

    def test_reanudar_sin_extraccion_no_pide_la_api(self):
        pasos = run.seleccionar(desde="transformacion")
        self.assertEqual(run.comprobar(pasos, {}, buscar_modulo=lambda m: object()), [])

    def test_detecta_modulos_que_no_existen(self):
        problemas = run.comprobar(PASOS, ENTORNO_OK, buscar_modulo=lambda m: None if m == "extract.run" else object())
        self.assertEqual(problemas, ["no existe el módulo extract.run del paso «extraccion»"])

    def test_lee_env_sin_pisar_variables_existentes(self):
        with tempfile.TemporaryDirectory() as d:
            env = Path(d) / ".env"
            env.write_text("# comentario\nPRUEBA_ARUBA_A=1\nPRUEBA_ARUBA_B='dos'\n", encoding="utf-8")
            run.os.environ["PRUEBA_ARUBA_A"] = "ya"
            try:
                self.assertTrue(run.cargar_env(env))
                self.assertEqual(run.os.environ["PRUEBA_ARUBA_A"], "ya")
                self.assertEqual(run.os.environ["PRUEBA_ARUBA_B"], "dos")
            finally:
                run.os.environ.pop("PRUEBA_ARUBA_A", None)
                run.os.environ.pop("PRUEBA_ARUBA_B", None)
        self.assertFalse(run.cargar_env(Path(d) / "no_existe.env"))

    def test_env_con_bom_comentarios_y_export(self):
        # El Bloc de notas puede guardar con BOM; los comentarios al final de línea no forman parte del valor
        with tempfile.TemporaryDirectory() as d:
            env = Path(d) / ".env"
            env.write_text("API_BASE_URL=http://api.test/v1  # con VPN\nexport OTRA='a # b'\n", encoding="utf-8-sig")
            valores = run.leer_env(env)
        self.assertEqual(valores["API_BASE_URL"], "http://api.test/v1")
        self.assertEqual(valores["OTRA"], "a # b")

    def test_fallo_al_importar_un_paquete_no_revienta(self):
        def buscar(m):
            if m == "extract.run":
                raise ValueError("config rota")
            return object()
        problemas = run.comprobar(PASOS, ENTORNO_OK, buscar_modulo=buscar)
        self.assertEqual(len(problemas), 1)
        self.assertIn("ValueError: config rota", problemas[0])

    def test_detecta_librerias_sin_instalar(self):
        problemas = run.comprobar(PASOS, ENTORNO_OK, buscar_modulo=lambda m: None if m == "pandas" else object())
        self.assertEqual(problemas, ["falta la librería pandas (pip install -r requirements.txt)"])


class TestEjecucion(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log = Path(self.tmp.name) / "logs" / "pipeline.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def eventos(self):
        return [json.loads(l) for l in self.log.read_text(encoding="utf-8").splitlines()]

    def test_ejecuta_todos_los_pasos_en_orden_con_el_modo(self):
        lz = Lanzador()
        self.assertEqual(run.ejecutar(list(PASOS), "incremental", log=self.log, lanzar=lz), 0)
        self.assertEqual([paso_de(c) for c in lz.comandos], list(NOMBRES))
        self.assertEqual(lz.comandos[0][1:], ["-m", "extract.run", "--modo", "incremental"])
        self.assertEqual(lz.comandos[1][1:], ["-m", "pipeline.fases", "transformacion"])
        self.assertEqual(lz.comandos[2][1:], ["-m", "pipeline.fases", "carga"])
        ev = self.eventos()
        self.assertEqual(ev[0]["evento"], "inicio")
        self.assertEqual(ev[-1]["estado"], "ok")
        self.assertEqual(len({e["ejecucion"] for e in ev}), 1)

    def test_un_fallo_detiene_el_pipeline(self):
        lz = Lanzador(falla_en="transformacion")
        self.assertEqual(run.ejecutar(list(PASOS), "completa", log=self.log, lanzar=lz), 1)
        self.assertEqual([paso_de(c) for c in lz.comandos], ["extraccion", "transformacion"])
        fin = self.eventos()[-1]
        self.assertEqual((fin["estado"], fin["paso_fallido"]), ("error", "transformacion"))

    def test_reconciliar_solo_llega_a_la_extraccion(self):
        lz = Lanzador()
        run.ejecutar(list(PASOS), "incremental", reconciliar=True, log=self.log, lanzar=lz)
        con = [paso_de(c) for c in lz.comandos if "--reconciliar" in c]
        self.assertEqual(con, ["extraccion"])

    def test_offline_solo_llega_a_la_carga(self):
        lz = Lanzador()
        run.ejecutar(run.seleccionar(desde="transformacion"), "completa", offline=True, log=self.log, lanzar=lz)
        self.assertEqual([paso_de(c) for c in lz.comandos if "--offline" in c], ["carga"])

    def test_offline_salta_la_extraccion(self):
        with tempfile.TemporaryDirectory() as d:
            env = Path(d) / "vacio.env"
            env.write_text("", encoding="utf-8")
            codigo = run.main(["--modo", "completa", "--offline", "--plan", "--env", str(env)])
        self.assertEqual(codigo, 0)          # sin extracción no hace falta API_BASE_URL

    def test_env_explicito_inexistente_se_avisa(self):
        with tempfile.TemporaryDirectory() as d:
            codigo = run.main(["--modo", "completa", "--offline", "--plan", "--env", str(Path(d) / "no.env")])
        self.assertEqual(codigo, 2)

    def test_ctrl_c_deja_el_fin_en_el_log(self):
        lz = Lanzador(interrumpe_en="transformacion")
        self.assertEqual(run.ejecutar(list(PASOS), "completa", log=self.log, lanzar=lz), 130)
        fin = self.eventos()[-1]
        self.assertEqual((fin["evento"], fin["estado"], fin["paso_fallido"]), ("fin", "interrumpido", "transformacion"))

    def test_main_no_ejecuta_si_faltan_requisitos(self):
        with tempfile.TemporaryDirectory() as d:
            codigo = run.main(["--modo", "completa", "--env", str(Path(d) / "vacio.env")])
        self.assertEqual(codigo, 2)


if __name__ == "__main__":
    unittest.main()
