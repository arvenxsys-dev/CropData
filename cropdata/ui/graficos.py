"""Gráficos dibujados sobre el canvas de Kivy (evita empaquetar matplotlib)."""
from kivy.core.text import Label as Texto
from kivy.graphics import Color, Ellipse, Line, Rectangle, RoundedRectangle
from kivy.metrics import dp, sp
from kivy.uix.widget import Widget
from kivy.utils import get_color_from_hex as hx

FONDO, TINTA, SUAVE = hx("#ffffff"), hx("#231a1e"), hx("#6b5d63")
REJA, GRIS = hx("#ece6e8"), hx("#c9bfc3")
NORMAL = hx("#3d3438")
SOBRE, BAJO = hx("#d9622b"), hx("#257de0")
MESES = ["may", "jun", "jul", "ago", "sep", "oct", "nov", "dic", "ene", "feb", "mar", "abr"]
# clave: (nombre, color principal, paleta de KivyMD para la barra inferior)
TEMAS = {
    "hoja": ("Verde hoja", "#1f6b43", "Green"),
    "frambuesa": ("Frambuesa", "#b3124a", "Crimson"),
    "lluvia": ("Azul lluvia", "#1d5c8a", "Steelblue"),
    "arandano": ("Arándano", "#4b3f8f", "Slateblue"),
    "tierra": ("Tierra", "#7a4a2b", "Sienna"),
}


def usar_tema(clave):
    """Fija los colores que dependen del tema: principal y sus mezclas con blanco."""
    global PRIMARIO, FICHA, PILDORA, TINTE, BOTON, CLARO
    PRIMARIO = hx(TEMAS[clave][1])
    mezcla = lambda f: [c * f + 1 - f for c in PRIMARIO[:3]] + [1]
    FICHA, PILDORA, TINTE, BOTON, CLARO = mezcla(.84), mezcla(.28), mezcla(.13), mezcla(.10), mezcla(.04)


usar_tema("hoja")
INICIO_MES = [0, 31, 61, 92, 123, 153, 184, 214, 245, 276, 304, 335]


class Lienzo(Widget):
    def __init__(self, **k):
        super().__init__(**k)
        self.size_hint_y = None
        self.bind(pos=self.dibujar, size=self.dibujar)

    def texto(self, s, x, y, color=SUAVE, tam=11, ax=0, ay=.5, bold=False):
        t = Texto(text=s, font_size=sp(tam), bold=bold)
        t.refresh()
        w, h = t.texture.size
        Color(*color)
        Rectangle(texture=t.texture, pos=(x - w * ax, y - h * ay), size=(w, h))
        return w

    def dibujar(self, *_):
        self.canvas.clear()
        if self.width > dp(60):
            with self.canvas:
                self.pintar()

    def pintar(self):
        raise NotImplementedError


class Lineas(Lienzo):
    """series: [(puntos, 'normal'|'otra'|'sel')], eje x en días desde el 1 de mayo."""

    def __init__(self, series, etiqueta, ymin=None, xr=(0, 365), puntos=False, meta=None, dec=0, **k):
        self.d = series, etiqueta, ymin, xr, puntos, meta, dec
        super().__init__(height=dp(230), **k)

    def pintar(self):
        series, etiqueta, ymin, (x0, x1), puntos, meta, dec = self.d
        from ..modelo import fmt
        series = [([q for q in s if x0 <= q[0] <= x1], t) for s, t in series]
        ys = [y for s, _ in series for _, y in s]
        lo = min(ys) if ymin is None else ymin
        hi = max(ys)
        paso = next(p for p in (.05, .1, .2, .5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000) if (hi - lo) / p <= 5)
        lo = int(lo // paso) * paso
        hi = -int(-hi // paso) * paso
        L, R, B, T = self.x + dp(38), self.right - dp(12), self.y + dp(24), self.top - dp(24)
        fx = lambda x: L + (x - x0) / (x1 - x0) * (R - L)
        fy = lambda y: B + (y - lo) / (hi - lo) * (T - B)
        self.texto(etiqueta, self.x, self.top - dp(8))
        for i in range(round((hi - lo) / paso) + 1):
            v = lo + i * paso
            Color(*REJA)
            Line(points=[L, fy(v), R, fy(v)], width=1)
            self.texto(fmt(v, dec), L - dp(6), fy(v), ax=1)
        for m, d in zip(MESES, INICIO_MES):
            if x0 <= d < x1:
                self.texto(m, fx(d + 15), self.y + dp(9), ax=.5, tam=10)
        if meta:
            Color(*SUAVE)
            Line(points=[L, fy(meta), R, fy(meta)], width=1, dash_length=6, dash_offset=5)
            self.texto(f"meta {fmt(meta)}", L + dp(4), fy(meta) + dp(9))
        for tipo in ("otra", "normal", "sel"):
            for s, t in series:
                if t != tipo or not s:
                    continue
                Color(*{"otra": GRIS, "normal": NORMAL, "sel": PRIMARIO}[t])
                p = [c for x, y in s for c in (fx(x), fy(y))]
                if t == "normal":
                    self._guiones(p)
                else:
                    Line(points=p, width=dp(1.3 if t == "sel" else .8), joint="round")
                if puntos and t == "sel":
                    for x, y in s:
                        Ellipse(pos=(fx(x) - dp(3.5), fy(y) - dp(3.5)), size=(dp(7), dp(7)))

    @staticmethod
    def _guiones(p, largo=dp(5)):
        """Kivy solo dibuja guiones con width=1; esto respeta el grosor."""
        falta, on, seg = largo, True, [p[0], p[1]]
        for i in range(2, len(p), 2):
            x, y, X, Y = *p[i - 2:i], *p[i:i + 2]
            d = ((X - x) ** 2 + (Y - y) ** 2) ** .5
            while d > falta:
                x, y = x + (X - x) * falta / d, y + (Y - y) * falta / d
                d -= falta
                if on:
                    Line(points=seg + [x, y], width=dp(1))
                on, seg, falta = not on, [x, y], largo
            falta -= d
            seg += [X, Y]
        if on and len(seg) >= 4:
            Line(points=seg, width=dp(1))


class BarrasMes(Lienzo):
    """Barras mensuales de la temporada con la comparación como marca horizontal."""

    def __init__(self, valores, normal, etiqueta, **k):
        self.d = valores, normal, etiqueta
        super().__init__(height=dp(230), **k)

    def pintar(self):
        v, n, etiqueta = self.d
        hi = max(100, -int(-max([x or 0 for x in v + n]) // 100) * 100)
        L, R, B, T = self.x + dp(38), self.right - dp(6), self.y + dp(24), self.top - dp(24)
        self.texto(etiqueta, self.x, self.top - dp(8))
        for i in range(hi // 100 + 1):
            y = B + i * 100 / hi * (T - B)
            Color(*REJA)
            Line(points=[L, y, R, y], width=1)
            self.texto(str(i * 100), L - dp(6), y, ax=1)
        w = (R - L) / 12
        for i in range(12):
            if v[i]:
                Color(*PRIMARIO)
                h, r = v[i] / hi * (T - B), min(dp(4), v[i] / hi * (T - B))
                RoundedRectangle(pos=(L + i * w + dp(4), B), size=(w - dp(8), h), radius=[r, r, 0, 0])
            if n[i] is not None:
                Color(*NORMAL)
                y = B + n[i] / hi * (T - B)
                Line(points=[L + i * w + dp(1), y, L + (i + 1) * w - dp(1), y], width=dp(1.2))
            self.texto(MESES[i], L + (i + .5) * w, self.y + dp(9), ax=.5, tam=10)


class Desvio(Lienzo):
    """Desviación respecto de la comparación en desviaciones estándar, acotada a ±3."""

    def __init__(self, z, **k):
        self.z = z
        super().__init__(height=dp(14), **k)

    def pintar(self):
        c, m = self.center_x, self.width / 2
        Color(*REJA)
        RoundedRectangle(pos=(self.x, self.center_y - dp(1)), size=(self.width, dp(2)), radius=[dp(1)])
        w = max(-3, min(3, self.z)) / 3 * m
        Color(*(SOBRE if w > 0 else BAJO))
        r = min(dp(4), abs(w))
        RoundedRectangle(pos=(c if w > 0 else c + w, self.center_y - dp(4)), size=(abs(w), dp(8)),
                         radius=[0, r, r, 0] if w > 0 else [r, 0, 0, r])
        Color(*NORMAL)
        Rectangle(pos=(c - dp(.75), self.y), size=(dp(1.5), self.height))


class BarrasTemporada(Lienzo):
    """Una fila por temporada, desde cero hacia ambos lados."""

    def __init__(self, filas, sel, unidad="", **k):
        self.d = filas, sel, unidad
        super().__init__(height=dp(26) * len(filas) + dp(6), **k)

    def pintar(self):
        from ..modelo import fmt
        filas, sel, unidad = self.d
        nums = [v for _, v, _ in filas if v is not None]
        tope = max(map(abs, nums), default=1) or 1
        neg = any(v < 0 for v in nums)
        L, R = self.x + dp(66) + (dp(44) if neg else 0), self.right - dp(74)
        c = (L + R) / 2 if neg else L
        esc = (R - c) / tope
        for i, (nom, v, s) in enumerate(filas):
            y = self.top - dp(16) - i * dp(26)
            self.texto(nom, self.x, y, color=TINTA if s == sel else SUAVE, tam=12, bold=s == sel)
            if v is None:
                self.texto("sin dato", c + dp(6), y, tam=12)
                continue
            w = v * esc
            Color(*(PRIMARIO if s == sel else GRIS))
            r = min(dp(4), abs(w))
            RoundedRectangle(pos=(c if w >= 0 else c + w, y - dp(6)), size=(abs(w), dp(12)),
                             radius=[0, r, r, 0] if w >= 0 else [r, 0, 0, r])
            self.texto(fmt(v, 0, neg) + unidad, c + w + (dp(6) if w >= 0 else -dp(6)), y,
                       color=TINTA, tam=12, ax=0 if w >= 0 else 1)
        Color(*NORMAL)
        Line(points=[c, self.y, c, self.top], width=1)


class Pronostico(Lienzo):
    """Una fila por día: rango de temperatura y lluvia."""

    FILA = 27

    def __init__(self, filas, **k):
        self.d = filas  # (rótulo, tmin, tmax, lluvia)
        super().__init__(height=dp(self.FILA) * len(filas) + dp(22), **k)

    def pintar(self):
        from ..modelo import fmt
        filas = self.d
        lo, hi = min(f[1] for f in filas), max(f[2] for f in filas)
        L, R = self.x + dp(88), self.right - dp(92)
        fx = lambda t: L + (t - lo) / max(hi - lo, 1) * (R - L)
        self.texto("mín a máx, °C", L - dp(22), self.top - dp(8))
        self.texto("lluvia, mm", self.right, self.top - dp(8), ax=1)
        for i, (rot, a, b, pp) in enumerate(filas):
            y = self.top - dp(22) - dp(self.FILA) * (i + .5)
            Color(*REJA)
            Line(points=[self.x, y - dp(self.FILA / 2), self.right, y - dp(self.FILA / 2)], width=1)
            self.texto(rot, self.x, y, color=TINTA, tam=12)
            Color(*PRIMARIO)
            RoundedRectangle(pos=(fx(a), y - dp(4)), size=(max(fx(b) - fx(a), dp(8)), dp(8)), radius=[dp(4)])
            self.texto(fmt(a), fx(a) - dp(5), y, ax=1, tam=11)
            self.texto(fmt(b), fx(b) + dp(5), y, color=TINTA, tam=12)
            if pp >= .1:
                self.texto(fmt(pp, 1), self.right, y, color=TINTA, tam=12, ax=1, bold=True)
                Color(*BAJO)
                w = min(pp / 20, 1) * dp(24)
                RoundedRectangle(pos=(self.right - dp(34) - w, y - dp(4)), size=(max(w, dp(2)), dp(8)), radius=[dp(2)])
            else:
                self.texto("0", self.right, y, tam=12, ax=1)
