"""Datos y comparaciones que consumen las pantallas (sin dependencias de Kivy).

Una "serie" es una temporada (año entero) o PROM, el promedio de las últimas cinco completas.
"""
from datetime import date, timedelta
from math import sqrt

from . import indicadores as I

PROM = "prom"
# clave: (nombre, unidad, decimales)
INFO = {
    "gdd": ("Suma térmica", "GD", 0),
    "horas_frio": ("Horas frío may–ago", "h", 0),
    "heladas_primavera": ("Heladas sep–nov", "d", 0),
    "lluvia_primavera": ("Lluvia sep–nov", "mm", 0),
    "tmax_cosecha": ("T° máxima media dic–mar", "°C", 1),
    "dias_calor": ("Días sobre 30 °C dic–mar", "d", 0),
    "horas_vpd": ("Horas con DPV > 1,5 kPa", "h", 0),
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


def con_temporada(registros):
    """Cosechas con la temporada calculada desde su fecha, según la temporada elegida ahora.

    La guardada puede venir de otra elección de meses; las que caen fuera de la temporada se omiten.
    """
    out = []
    for r in registros:
        f = date.fromisoformat(r["inicio"])
        if I.en_ciclo(f.month):
            out.append({**r, "temporada": I.temporada_de(f)})
    return out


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


def primera(ac, meta):
    return next((i for i, v in ac if v >= meta), None)


class Modelo:
    def __init__(self, dias, tb, tu, ref):
        self.dias = {}
        for d in dias:
            f = date.fromisoformat(d["f"])
            if I.en_ciclo(f.month):
                self.dias.setdefault(I.temporada_de(f), []).append(d)
        self.L = I.largo_ciclo()
        # la suma térmica parte el 1 de agosto si agosto está en la temporada; si no, al inicio
        self.ini_gdd = I.dia_temporada(date(2001 + (8 < I.MES_INICIO), 8, 1)) if I.en_ciclo(8) else 0
        self.anios = sorted(a for a in self.dias if len(self.dias[a]) > self.ini_gdd + 1)
        self.completas = [a for a in self.anios if len(self.dias[a]) >= self.L][-5:]
        self.actual = self.anios[-1]
        self._ind = {}
        self.fijar_cultivo(tb, tu, ref)

    def fijar_cultivo(self, tb, tu, ref):
        self.tb, self.tu = tb, tu
        r = I.dia_temporada(date(2001 + (ref[0] < I.MES_INICIO), *ref))  # posición de la fecha de referencia
        self.ref = r if I.en_ciclo(ref[0]) and self.ini_gdd < r < self.L else None
        self.ac = {}
        for a in self.anios:
            t, out = 0.0, []
            for i, d in enumerate(self.dias[a][self.ini_gdd:], self.ini_gdd):
                t += I.gdd_dia(d["h"], tb, tu)
                out.append((i, t))
            self.ac[a] = out
        cs = [self.ac[a][:self.L - self.ini_gdd] for a in self.completas]
        self.ac[PROM] = [(z[0][0], sum(v for _, v in z) / len(z)) for z in zip(*cs)] if cs else []

    def nombre(self, s):
        return f"promedio de {len(self.completas)} temporadas" if s == PROM else I.nombre(s)

    def en_curso(self, a):
        return a not in self.completas

    # --- precocidad térmica ----------------------------------------------
    def meta(self, contra=PROM):
        """GD que la serie de comparación lleva en la fecha de referencia."""
        if self.ref is None:
            return None
        return next((v for i, v in self.ac[contra] if i == self.ref), None)

    def adelanto(self, a, contra=PROM):
        """(días, alcanzó): negativo = a va antes que contra. Si aún no llega a la meta, compara al último día."""
        m, x, y = self.meta(contra), self.ac[a], self.ac[contra]
        if not x or not y or m is None:
            return None, False
        i = primera(x, m) if m is not None else None
        if i is not None:
            return i - self.ref, True
        fin, v = min(x[-1], y[-1])
        if x[-1][0] <= y[-1][0]:
            j = primera(y, v)
            return (None if j is None else fin - j), False
        j = primera(x, v)
        return (None if j is None else j - fin), False

    # --- indicadores ------------------------------------------------------
    def indicadores(self, s, n=None):
        """Indicadores de la serie usando solo sus primeros n días."""
        k = s, n
        if s == PROM:
            l = [self.indicadores(a, n) for a in self.completas]
            return {q: None if any(x[q] is None for x in l) else sum(x[q] for x in l) / len(l) for q in INFO}
        if k not in self._ind:
            self._ind[k] = I.indicadores(self.dias[s][:n])
        g = [v for i, v in self.ac[s] if n is None or i < n]
        return {**self._ind[k], "gdd": g[-1] if g else None}

    def hoy(self):
        """Días que lleva la temporada en curso."""
        return len(self.dias[self.actual])

    def comparar(self, a, contra, hasta=None):
        """[(clave, valor, referencia, desvío en DE)] al mismo largo de temporada, o hasta el día indicado."""
        n = min(len(self.dias[a]), self.L if contra == PROM else len(self.dias[contra]), hasta or self.L)
        n = None if n >= self.L else n
        x, y = self.indicadores(a, n), self.indicadores(contra, n)
        todas = [self.indicadores(c, n) for c in self.completas]
        out = []
        for k in INFO:
            if x[k] is None or y[k] is None:
                continue
            v = [t[k] for t in todas]
            m = sum(v) / len(v)
            de = sqrt(sum((q - m) ** 2 for q in v) / (len(v) - 1))
            out.append((k, x[k], y[k], (x[k] - y[k]) / de if de else 0))
        return out

    def acumulada(self, s, var):
        """[(día, suma desde el inicio de la temporada)]; en PROM, media de las cinco temporadas."""
        if s == PROM:
            l = [self.acumulada(a, var) for a in self.completas]
            return [(z[0][0], sum(v for _, v in z) / len(z)) for z in zip(*(x[:self.L] for x in l))] if l else []
        t, out = 0.0, []
        for i, d in enumerate(self.dias[s]):
            t += d.get(var, 0)
            out.append((i, t))
        return out

    def a_la_fecha(self, s, var, n):
        """Suma de var en los primeros n días de la serie."""
        l = self.acumulada(s, var)
        return l[min(n, len(l)) - 1][1] if l else None

    def diaria(self, s, var):
        """[(día de temporada, valor)] día a día; en PROM, media de las cinco temporadas suavizada a 7 días."""
        if var == "gdd":
            return self.ac[s]
        if s != PROM:
            return [(i, d[var]) for i, d in enumerate(self.dias[s]) if var in d]
        k = PROM, var
        if k not in self._ind:
            z = [sum(d[var] for d in f) / len(f) for f in zip(*(self.dias[a][:self.L] for a in self.completas))]
            self._ind[k] = [(i, sum(z[max(0, i - 3):i + 4]) / len(z[max(0, i - 3):i + 4])) for i in range(len(z))]
        return self._ind[k]

    # --- pronóstico -------------------------------------------------------
    def proyectar(self, pron):
        """Fecha en que la temporada en curso llega a la meta: observado + pronóstico + ritmo promedio.

        Devuelve (fecha, origen) con origen 'observado', 'pronóstico' o 'promedio'; None si no llega.
        """
        meta, ac = self.meta(), self.ac[self.actual]
        if meta is None:
            return None
        i = primera(ac, meta)
        ini = date(self.actual, I.MES_INICIO, 1)
        if i is not None:
            return ini + timedelta(i), "observado"
        pos, t = ac[-1] if ac else (self.ini_gdd - 1, 0.0)
        for d in pron:
            q = I.dia_temporada(date.fromisoformat(d["f"]))
            if q == pos + 1 and I.temporada_de(date.fromisoformat(d["f"])) == self.actual:
                pos, t = q, t + I.gdd_dia(d["h"], self.tb, self.tu)
                if t >= meta:
                    return ini + timedelta(pos), "pronóstico"
        prom = dict(self.ac[PROM])
        while pos + 1 in prom:
            pos += 1
            t += prom[pos] - prom.get(pos - 1, 0)
            if t >= meta:
                return ini + timedelta(pos), "promedio"
        return None

    # --- contraste con cosecha -------------------------------------------
    def contraste(self, registros, respuesta):
        """[(r, clave)] de cada indicador con 'kg' o 'inicio', mayor |r| primero, y número de pares."""
        reg = [r for r in con_temporada(registros) if r["temporada"] in self.completas]
        y = [r["kg"] if respuesta == "kg" else I.dia_temporada(date.fromisoformat(r["inicio"])) for r in reg]
        ind = [self.indicadores(r["temporada"]) for r in reg]
        cols = [("adelanto", [self.adelanto(r["temporada"])[0] for r in reg])] + [(k, [i[k] for i in ind]) for k in INFO]
        res = [(pearson(x, y), k) for k, x in cols if None not in x]
        return sorted([t for t in res if t[0] is not None], key=lambda t: -abs(t[0])), len(reg)
