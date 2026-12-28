import faulthandler
import json
import sys
import threading
import unittest
from datetime import date
from pathlib import Path
from unittest import mock
import cropdata
from cropdata import fuentes, indicadores as I
from cropdata.cultivos import CULTIVOS, cultivo
from cropdata.modelo import PROM, Modelo, fmt, pearson

DATA = Path(cropdata.__file__).parent / "data"


class Indicadores(unittest.TestCase):
    def test_vpd(self):
        self.assertAlmostEqual(I.es(25), 3.168, 2)        # tabla FAO-56
        self.assertEqual(I.vpd(10, 10), 0)
        self.assertAlmostEqual(I.humedad_relativa(25, 13.9), 50, 0)

    def test_ra_fao_ejemplo_8(self):                      # 20° S, 3 de septiembre: 32,2
        self.assertAlmostEqual(I.ra_diaria(-20, 246), 32.2, 1)

    def test_et0_fao_ejemplo_18(self):                    # Uccle, 6 de julio: 3,9 mm
        u10 = 2.078 / (4.87 / __import__("math").log(672.58))
        self.assertAlmostEqual(I.et0(21.5, 12.3, 1.409, 22.07, u10, 50.8, 100, 187), 3.9, 1)

    def test_temporada(self):
        self.assertEqual(I.temporada_de(date(2026, 4, 30)), 2025)
        self.assertEqual(I.temporada_de(date(2026, 5, 1)), 2026)
        self.assertEqual([I.etapa_de(m) for m in (4, 5, 10, 12, 3)],
                         [None, "receso", "brotacion_flor", "cosecha", "cosecha"])

    def test_resumen_dia(self):
        h = {"t": [5.0] * 12 + [15.0] * 12, "td": [5.0] * 24, "pp": [.5] * 24, "rs": [0] * 12 + [300] * 12, "u": [2] * 24}
        d = I.resumir_dia(date(2025, 6, 1), h, -39.5, 146)
        self.assertEqual((d["hf"], d["pp"]), (12, 12))
        self.assertEqual(I.gdd_dia(d["h"], 5), 5)          # 12 h a 10 grados sobre la base
        self.assertEqual(I.gdd_dia(d["h"], 5, 10), 2.5)    # tope en 10 °C


class DatosDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.datos = json.loads((DATA / "malalhue.json").read_text(encoding="utf-8"))
        c = cultivo("frambuesa")
        cls.m = Modelo(cls.datos["dias"], c["tb"], c["tu"], c["ref"])

    def test_series(self):
        m = self.m
        self.assertEqual(m.completas, [2021, 2022, 2023, 2024, 2025])
        self.assertTrue(m.en_curso(2026))
        for a in m.completas:
            self.assertAlmostEqual(sum(m.mensual(a, "pp")), sum(d["pp"] for d in m.dias[a]), 3)
        self.assertAlmostEqual(m.indicadores(PROM)["lluvia_cosecha"],
                               sum(m.indicadores(a)["lluvia_cosecha"] for a in m.completas) / 5)

    def test_adelanto(self):
        m = self.m
        self.assertEqual(m.adelanto(2025, 2025), (0, True))
        self.assertLess(m.adelanto(2025)[0], m.adelanto(2023)[0])
        self.assertGreater(m.adelanto(2023, 2025)[0], 0)

    def test_en_curso_compara_mismo_periodo(self):
        n = len(self.m.dias[2026])
        v = {k: r for k, _, r, _ in self.m.comparar(2026, 2025)}
        dic = sum(d["pp"] for d in self.m.dias[2025][:n] if d["f"][5:7] == "12")
        self.assertAlmostEqual(v["lluvia_cosecha"], dic)

    def test_todos_los_cultivos(self):
        c = cultivo("frambuesa")
        m = Modelo(self.datos["dias"], c["tb"], c["tu"], c["ref"])
        for k in CULTIVOS:
            c = cultivo(k)
            m.fijar_cultivo(c["tb"], c["tu"], c["ref"])
            self.assertGreater(m.meta(), 0)
            self.assertIsNotNone(m.proyectar([]))
            for a in m.anios:
                for b in (PROM, *m.anios):
                    m.adelanto(a, b), m.comparar(a, b)

    def test_pronostico(self):
        d = json.loads((DATA / "pronostico.json").read_text())
        p = fuentes.leer_pronostico(d, -39.5)
        self.assertEqual(set(p), {"ecmwf_ifs025", "gfs_seamless"})
        self.assertTrue(all(len(x["h"]) == 24 for v in p.values() for x in v))

    def test_pronostico_sin_radiacion_y_corto(self):
        n = 72
        h = {"time": [f"2026-12-{28 + i // 24}T{i % 24:02d}:00" for i in range(n)]}
        h["temperature_2m_jma_seamless"] = [10.0] * 48 + [None] * 24
        h["precipitation_jma_seamless"] = [0.5] * n
        h["shortwave_radiation_jma_seamless"] = [None] * n
        p = fuentes.leer_pronostico({"hourly": h})
        self.assertEqual([(d["f"], d["pp"]) for d in p["jma_seamless"]], [("2026-12-28", 12), ("2026-12-29", 12)])

    def test_error_de_cupo(self):
        r = mock.Mock(status_code=429, json=lambda: {"error": True, "reason": "Daily API request limit exceeded."})
        with mock.patch.object(fuentes.requests, "get", return_value=r), self.assertRaisesRegex(fuentes.ErrorFuente, "cupo"):
            fuentes.clima(-39, -72)

    def test_utiles(self):
        self.assertEqual(fmt(-1234.5, 1), "−1.234,5")
        self.assertAlmostEqual(pearson([1, 2, 3], [2, 4, 6]), 1)


class Diagnostico(unittest.TestCase):
    def test_guarda_y_muestra_una_vez(self):
        import contextlib, io, tempfile
        from cropdata import diagnostico
        gancho, hilo = sys.excepthook, threading.excepthook
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stderr(io.StringIO()):
            try:
                self.assertEqual(diagnostico.iniciar(d), "")
                try:
                    1 / 0
                except ZeroDivisionError:
                    diagnostico.anotar(sys.exc_info())
                self.assertIn("ZeroDivisionError", diagnostico.iniciar(d))
                self.assertEqual(diagnostico.iniciar(d), "")
            finally:
                faulthandler.disable()
                sys.excepthook, threading.excepthook = gancho, hilo


if __name__ == "__main__":
    unittest.main()
