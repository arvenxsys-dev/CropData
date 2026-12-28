"""Datos y comparaciones que consumen las pantallas (sin dependencias de Kivy)."""
import json
from datetime import date
from math import sqrt
from pathlib import Path
from . import indicadores as I

DATA = Path(__file__).parent / "data"
# clave: (nombre, unidad, decimales)
INFO = {
    "gdd_ago_mar": ("Suma térmica ago–mar", "GD", 0),
    "horas_frio": ("Horas frío may–ago", "h", 0),
    "heladas_primavera": ("Heladas sep–nov", "d", 0),
    "tmax_cosecha": ("T° máxima media dic–mar", "°C", 1),
    "dias_calor": ("Días sobre 30 °C dic–mar", "d", 0),
    "horas_vpd": ("Horas con DPV > 1,5 kPa", "h", 0),
    "lluvia_primavera": ("Lluvia sep–nov", "mm", 0),
    "lluvia_cosecha": ("Lluvia dic–mar", "mm", 0),
    "horas_botrytis": ("Horas favorables a botrytis", "h", 0),
    "balance_cosecha": ("Balance lluvia − ET0 dic–mar", "mm", 0),
    "radiacion_cosecha": ("Radiación dic–mar", "MJ/m²", 1),
}
# Registros ficticios para mostrar la pantalla de contraste mientras no hay datos reales.
EJEMPLO = [
    {"temporada": 2021, "inicio": "2021-12-20", "kg": 8200}, {"temporada": 2022, "inicio": "2022-12-17", "kg": 9100},
    {"temporada": 2023, "inicio": "2024-01-04", "kg": 7900}, {"temporada": 2024, "inicio": "2024-12-27", "kg": 9400},
    {"temporada": 2025, "inicio": "2025-12-14", "kg": 6800},
]


def fmt(v, dec=0, signo=False):
    s = f"{v:{'+' if signo else ''},.{dec}f}"
    return s.replace(",", "_").replace(".", ",").replace("_", ".").replace("-", "−")


def pearson(x, y):
    n = len(x)
    if n < 3:
        return None
    mx, my = sum(x) / n, sum(y) / n
    a = sum((p - mx) ** 2 for p in x)
    b = sum((q - my) ** 2 for q in y)
    return sum((p - mx) * (q - my) for p, q in zip(x, y)) / sqrt(a * b) if a and b else None


# |r| mínimo para p < 0,05 (dos colas) según número de pares
R_CRITICO = {3: .997, 4: .950, 5: .878, 6: .811, 7: .754, 8: .707, 9: .666, 10: .632, 12: .576, 15: .514, 20: .444, 30: .361}


def r_critico(n):
    k = [i for i in R_CRITICO if i <= n]
    return R_CRITICO[max(k)] if k else 1.0


class Modelo:
    def __init__(self):
        c = json.loads((DATA / "clima.json").read_text())
        self.normal, self.normal_dia = c["normal"], c["normal_diaria"]
        self.dias = {int(k): v for k, v in c["temporadas"].items()}
        self.anios = sorted(self.dias)
        self.completas = [a for a in self.anios if len(self.dias[a]) >= 365]
        self.ndvi = json.loads((DATA / "ndvi.json").read_text())["puntos"]
        self.ind = {a: I.indicadores(self.dias[a]) for a in self.completas}
        # La meta térmica es lo que la normal acumula al 15-dic (inicio nominal de cosecha)
        ac = 0
        for d in self.normal_dia[92:]:
            ac += d["gdd"]
            if d["f"] == "12-15":
                break
        self.meta = ac
        self.actual = self.anios[-1]

    def adelanto(self, a):
        """Días respecto del 15-dic en alcanzar la meta térmica (negativo = antes)."""
        f = I.fecha_gdd(self.dias[a], self.meta)
        return (f - date(a, 12, 15)).days if f else None

    def z(self, a, k):
        n = self.normal[k]
        return (self.ind[a][k] - n["media"]) / n["de"] if n["de"] else 0

    def mensual(self, a, var):
        """12 valores mayo-abril; suma para lluvia, media para el resto. a=None: normal."""
        dias = self.normal_dia if a is None else self.dias[a]
        out = []
        for i in range(12):
            m = f"{(i + 4) % 12 + 1:02d}"
            v = [d[var] for d in dias if d["f"][-5:-3] == m]
            completo = len(v) >= 28
            out.append((sum(v) if var in ("pp", "et0") else sum(v) / len(v)) if completo else None)
        return out

    def acumulado(self, a):
        dias = self.normal_dia if a is None else self.dias[a]
        ac, out = 0, []
        for i, d in enumerate(dias):
            if i >= 92:
                ac += d["gdd"]
                out.append((i, ac))
        return out

    def serie_ndvi(self, a):
        out = []
        for f, m, lo, hi in self.ndvi:
            d = date.fromisoformat(f)
            if I.temporada_de(d) == a:
                out.append((I.dia_temporada(d), m))
        return out

    def lectura(self, a):
        """Frase automática con las dos desviaciones mayores de la temporada."""
        ks = sorted(INFO, key=lambda k: -abs(self.z(a, k)))[:2]
        p = []
        for k in ks:
            n, u, d = INFO[k]
            p.append(f"{n.lower()} {fmt(self.ind[a][k], d)} {u} (normal {fmt(self.normal[k]['media'], d)})")
        return "Lo más distinto de lo normal: " + "; ".join(p) + "."

    def contraste(self, registros, respuesta):
        """Correlación de cada indicador con 'kg' o 'inicio'; lista (r, clave), mayor |r| primero."""
        reg = [r for r in registros if r["temporada"] in self.ind]
        y = [r["kg"] if respuesta == "kg" else I.dia_temporada(date.fromisoformat(r["inicio"])) for r in reg]
        out = [("adelanto", [self.adelanto(r["temporada"]) for r in reg])]
        out += [(k, [self.ind[r["temporada"]][k] for r in reg]) for k in INFO]
        res = [(pearson(x, y), k) for k, x in out]
        return sorted([t for t in res if t[0] is not None], key=lambda t: -abs(t[0])), len(reg)
