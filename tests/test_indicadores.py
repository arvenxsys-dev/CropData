import unittest
from datetime import date
from cropdata import indicadores as I
from cropdata.modelo import Modelo, fmt, pearson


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
        self.assertEqual((d["hf"], d["pp"], d["gdd"]), (12, 12, 5))


class DatosDemo(unittest.TestCase):
    def test_modelo(self):
        m = Modelo()
        self.assertEqual(m.completas, [2021, 2022, 2023, 2024, 2025])
        for a in m.completas:
            self.assertIn(len(m.dias[a]), (365, 366))
            self.assertAlmostEqual(sum(m.mensual(a, "pp")), m.ind[a]["lluvia_anual"], 3)
        self.assertLess(m.adelanto(2025), m.adelanto(2023))

    def test_utiles(self):
        self.assertEqual(fmt(-1234.5, 1), "−1.234,5")
        self.assertAlmostEqual(pearson([1, 2, 3], [2, 4, 6]), 1)


if __name__ == "__main__":
    unittest.main()
