import faulthandler
import json
import sys
import threading
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest import mock
import cropdata
from cropdata import fuentes, indicadores as I
from cropdata.cultivos import CULTIVOS, VARIEDADES, cultivo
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
            self.assertEqual(len(m.diaria(a, "pp")), len(m.dias[a]))
        self.assertEqual(len(m.diaria(PROM, "tm")), 365)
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

    def test_variedades(self):
        for k, l in VARIEDADES.items():
            for v in l:
                c = cultivo(k, v[0])
                self.assertEqual((c["variedad"], c["tb"] is not None), (v[0], True))
                if v[1] is None:  # sin base propia: hereda la de la especie y lo declara
                    self.assertEqual(c["tb"], CULTIVOS[k][1])
                    self.assertIn("usa la de la especie", c["nota"])
        c = cultivo("frambuesa", "Mía", [{"nombre": "Mía", "tb": 5.5, "tu": None, "ref": [1, 10]}], {"tb": 6.5})
        self.assertEqual((c["tb"], c["tu"], c["ref"], c["ajustado"]), (6.5, None, (1, 10), True))
        self.assertEqual(cultivo("frambuesa", "No existe")["variedad"], "")

    def test_pronostico(self):
        p = json.loads((DATA / "pronostico.json").read_text())
        self.assertEqual(set(p["modelos"]), set(fuentes.MODELOS))
        d = fuentes.dias_pronostico(p)
        self.assertTrue(all(len(x["h"]) == 24 for v in d.values() for x in v))
        ini = datetime.fromisoformat(p["inicio"]) + timedelta(days=7)
        with mock.patch.object(fuentes, "hora_local", return_value=ini + timedelta(hours=15)):
            h1 = fuentes.horas_pronostico(p, "ecmwf_ifs", -39.5, -72.5, 1)
            h3 = fuentes.horas_pronostico(p, "ecmwf_ifs", -39.5, -72.5, 3)
        self.assertEqual((h1[0]["hora"], h3[1]["hora"]), (ini, ini + timedelta(hours=3)))
        self.assertAlmostEqual(sum(h["pp"] for h in h1[:72]), sum(h["pp"] for h in h3[:24]), 6)
        self.assertEqual(h3[0]["ra"], max(h["ra"] for h in h1[:3]))
        self.assertEqual([h["dia"] for h in h1[:24]].count(True), 15)  # 28-dic en Malalhue: 15 h de luz

    def test_pronostico_sin_rachas_y_corto(self):
        n = 72
        h = {"time": [f"2026-12-{28 + i // 24}T{i % 24:02d}:00" for i in range(n)]}
        h["temperature_2m_jma_seamless"] = [10.0] * 48 + [None] * 24
        h["precipitation_jma_seamless"] = [0.5] * n
        h["wind_gusts_10m_jma_seamless"] = [None] * n
        p = fuentes.resumir_respuesta({"hourly": h, "utc_offset_seconds": -10800})
        self.assertEqual([(d["f"], d["pp"]) for d in fuentes.dias_pronostico(p)["jma_seamless"]], [("2026-12-28", 12), ("2026-12-29", 12)])

    def test_estaciones(self):
        e = json.loads((DATA / "estaciones.json").read_text(encoding="utf-8"))["estaciones"]
        c = fuentes.estaciones_cercanas(e, -39.542, -72.509)
        self.assertEqual([x["nombre"] for _, x in c], ["Pichoy", "Temuco"])
        self.assertAlmostEqual(c[0][0], 51, delta=2)
        self.assertEqual(fuentes.estaciones_cercanas(e, 40, 0), [])

    def test_grilla_responde_lista(self):
        d = json.loads((DATA / "grilla.json").read_text())
        n = fuentes.GRILLA_N
        filas = [{"latitude": 0, "longitude": 0, "utc_offset_seconds": -10800,
                  "hourly": {"time": ["2026-12-28T00:00", "2026-12-28T01:00"],
                             **{v: [d["horas"][c][h][i][j] for h in (0, 1)] for c, v in fuentes.CAPAS_GRILLA.items()}}}
                 for i in range(n) for j in range(n)]
        r = mock.Mock(status_code=200, json=lambda: filas)
        with mock.patch.object(fuentes.requests, "get", return_value=r):
            g = fuentes.grilla(-39.542, -72.509, "ecmwf_ifs")
        self.assertEqual(g["horas"]["t"][:2], d["horas"]["t"][:2])
        self.assertEqual((g["lats"][0], g["lons"][-1]), (d["lats"][0], d["lons"][-1]))

    def test_error_de_cupo(self):
        r = mock.Mock(status_code=429, json=lambda: {"error": True, "reason": "Daily API request limit exceeded."})
        with mock.patch.object(fuentes.requests, "get", return_value=r), self.assertRaisesRegex(fuentes.ErrorFuente, "cupo"):
            fuentes.clima(-39, -72)

    def test_cosechas_siguen_la_temporada_elegida(self):
        """Una cosecha de enero guardada como 2024 (may-abr) debe cruzarse con 2025 si la temporada pasa a ene-dic."""
        from cropdata.modelo import con_temporada
        reg = [{"temporada": 2024, "inicio": "2025-01-10", "kg": 1}, {"temporada": 2024, "inicio": "2024-12-20", "kg": 2}]
        try:
            self.assertEqual([r["temporada"] for r in con_temporada(reg)], [2024, 2024])
            I.fijar_ciclo(1, 12)
            self.assertEqual([r["temporada"] for r in con_temporada(reg)], [2025, 2024])
            I.fijar_ciclo(1, 6)  # diciembre queda fuera de la temporada
            self.assertEqual([r["kg"] for r in con_temporada(reg)], [1])
        finally:
            I.fijar_ciclo(5, 4)

    def test_escritura_no_deja_archivo_cortado(self):
        import os
        import tempfile
        ruta = os.path.join(tempfile.mkdtemp(), "cosechas.json")
        fuentes.escribir_json(ruta, {"a": [1]})
        with mock.patch.object(fuentes.json, "dump", side_effect=lambda d, f, **k: (f.write("{corta"), 1 / 0)):
            with self.assertRaises(ZeroDivisionError):  # se corta a mitad de escribir
                fuentes.escribir_json(ruta, {"a": []})
        self.assertEqual(fuentes.leer_json(ruta, None), {"a": [1]})

    def test_podar_mapas(self):
        import os
        import tempfile
        podar = fuentes.podar
        d = tempfile.mkdtemp()
        for i in range(5):
            with open(os.path.join(d, f"t{i}.png"), "wb") as f:
                f.write(b"x" * 100)
            os.utime(os.path.join(d, f"t{i}.png"), (i, i))
        podar(d, tope=600)
        self.assertEqual(len(os.listdir(d)), 5)
        podar(d, tope=400, queda=250)
        self.assertEqual(sorted(os.listdir(d)), ["t3.png", "t4.png"])  # se van las más viejas

    def test_altura_por_punto_en_grilla(self):
        """Open-Meteo responde 400 si en una consulta de varios puntos hay una sola altura."""
        visto = {}
        with mock.patch.object(fuentes, "_get", side_effect=lambda *a, **k: visto.update(k) or (_ for _ in ()).throw(RuntimeError)):
            with self.assertRaises(RuntimeError):
                fuentes.grilla(-39.5, -72.5, "ecmwf_ifs", "modelo")
        self.assertEqual(visto["elevation"].split(","), ["nan"] * fuentes.GRILLA_N ** 2)
        with mock.patch.object(fuentes, "_get", side_effect=lambda *a, **k: visto.update(k) or (_ for _ in ()).throw(RuntimeError)):
            with self.assertRaises(RuntimeError):
                fuentes.pronostico(-39.5, -72.5, "modelo")
        self.assertEqual(visto["elevation"], "nan")

    def test_temporada_a_eleccion(self):
        try:
            I.fijar_ciclo(1, 12)
            m = Modelo(self.datos["dias"], 6, 25, (12, 15))
            self.assertEqual((I.nombre(2025), m.L, m.ini_gdd), ("2025", 365, 212))
            self.assertTrue(all(d["f"][:4] == str(a) for a in m.anios for d in m.dias[a]))
            I.fijar_ciclo(8, 3)
            m = Modelo(self.datos["dias"], 6, 25, (12, 15))
            self.assertEqual((I.nombre(2025), m.L, m.ini_gdd), ("2025-26", 243, 0))
            self.assertFalse(any(d["f"][5:7] in ("04", "05", "06", "07") for a in m.anios for d in m.dias[a]))
            I.fijar_ciclo(1, 6)  # la cosecha del 15 de diciembre queda fuera
            m = Modelo(self.datos["dias"], 6, 25, (12, 15))
            self.assertIsNone(m.meta())
            self.assertEqual(m.adelanto(m.actual), (None, False))
            self.assertIsNone(m.proyectar([]))
        finally:
            I.fijar_ciclo(5, 4)

    def test_a_la_fecha(self):
        m, n = self.m, 200
        a = m.completas[-1]
        self.assertAlmostEqual(m.a_la_fecha(a, "pp", n), sum(d["pp"] for d in m.dias[a][:n]))
        v = {k: x for k, x, _, _ in m.comparar(a, PROM, n)}
        self.assertAlmostEqual(v["lluvia_primavera"], sum(d["pp"] for d in m.dias[a][:n] if d["f"][5:7] in ("09", "10", "11")))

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
