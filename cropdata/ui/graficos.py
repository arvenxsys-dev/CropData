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
# clave: (nombre, color principal, paleta de KivyMD, serie A, serie B)
# Los pares A/B pasan la prueba de separación para daltonismo y contraste sobre blanco.
TEMAS = {
    "hoja": ("Verde hoja", "#1f6b43", "Green", "#127a45", "#e0457b"),
    "frambuesa": ("Frambuesa", "#b3124a", "Crimson", "#b3124a", "#0089a8"),
    "lluvia": ("Azul lluvia", "#1d5c8a", "Steelblue", "#1668a8", "#d96a00"),
    "arandano": ("Arándano", "#4b3f8f", "Slateblue", "#5b45b8", "#c97a00"),
    "tierra": ("Tierra", "#7a4a2b", "Sienna", "#9a4f1c", "#1f7fd1"),
}


def usar_tema(clave):
    """Fija los colores que dependen del tema: principal, mezclas con blanco y las dos series comparadas."""
    global PRIMARIO, FICHA, PILDORA, TINTE, BOTON, CLARO, SERIE_A, SERIE_B
    PRIMARIO, SERIE_A, SERIE_B = hx(TEMAS[clave][1]), hx(TEMAS[clave][3]), hx(TEMAS[clave][4])
    mezcla = lambda f: [c * f + 1 - f for c in PRIMARIO[:3]] + [1]
    FICHA, PILDORA, TINTE, BOTON, CLARO = mezcla(.84), mezcla(.28), mezcla(.13), mezcla(.10), mezcla(.04)


_texturas = {}


def textura(s, tam, bold=False, fuente=None):
    """Textura de un texto, reutilizada: las vistas deslizables se redibujan en cada cuadro."""
    k = s, tam, bold, fuente
    if k not in _texturas:
        if len(_texturas) > 1500:
            _texturas.clear()
        t = Texto(text=s, font_size=sp(tam), bold=bold, **({"font_name": fuente} if fuente else {}))
        t.refresh()
        _texturas[k] = t.texture
    return _texturas[k]


usar_tema("hoja")


def guiones(p, largo=dp(6)):
    """Línea cortada con grosor: Kivy solo dibuja guiones con width=1."""
    falta, on, seg = largo, True, [p[0], p[1]]
    for i in range(2, len(p), 2):
        x, y, X, Y = *p[i - 2:i], *p[i:i + 2]
        d = ((X - x) ** 2 + (Y - y) ** 2) ** .5
        while d > falta:
            x, y = x + (X - x) * falta / d, y + (Y - y) * falta / d
            d -= falta
            if on:
                Line(points=seg + [x, y], width=dp(1.1))
            on, seg, falta = not on, [x, y], largo * (.6 if on else 1)
        falta -= d
        seg += [X, Y]
    if on and len(seg) >= 4:
        Line(points=seg, width=dp(1.1))


class Lienzo(Widget):
    def __init__(self, **k):
        super().__init__(**k)
        self.size_hint_y = None
        self.bind(pos=self.dibujar, size=self.dibujar)

    def texto(self, s, x, y, color=SUAVE, tam=11, ax=0, ay=.5, bold=False, fuente=None):
        t = textura(s, tam, bold, fuente)
        w, h = t.size
        Color(*color)
        Rectangle(texture=t, pos=(round(x - w * ax), round(y - h * ay)), size=(w, h))
        return w

    def dibujar(self, *_):
        self.canvas.clear()
        if self.width > dp(60):
            with self.canvas:
                self.pintar()

    def pintar(self):
        raise NotImplementedError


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

    def __init__(self, filas, a, b=None, unidad="", **k):
        self.d = filas, a, b, unidad
        super().__init__(height=dp(26) * len(filas) + dp(6), **k)

    def pintar(self):
        from ..modelo import fmt
        filas, a, b, unidad = self.d
        nums = [v for _, v, _ in filas if v is not None]
        tope = max(map(abs, nums), default=1) or 1
        neg = any(v < 0 for v in nums)
        L, R = self.x + dp(66) + (dp(44) if neg else 0), self.right - dp(74)
        c = (L + R) / 2 if neg else L
        esc = (R - c) / tope
        for i, (nom, v, s) in enumerate(filas):
            y = self.top - dp(16) - i * dp(26)
            self.texto(nom, self.x, y, color=TINTA if s in (a, b) else SUAVE, tam=12, bold=s in (a, b))
            if v is None:
                self.texto("sin dato", c + dp(6), y, tam=12)
                continue
            w = v * esc
            Color(*(SERIE_A if s == a else SERIE_B if s == b else GRIS))
            r = min(dp(4), abs(w))
            RoundedRectangle(pos=(c if w >= 0 else c + w, y - dp(6)), size=(abs(w), dp(12)),
                             radius=[0, r, r, 0] if w >= 0 else [r, 0, 0, r])
            self.texto(fmt(v, 0, neg) + unidad, c + w + (dp(6) if w >= 0 else -dp(6)), y,
                       color=TINTA, tam=12, ax=0 if w >= 0 else 1)
        Color(*NORMAL)
        Line(points=[c, self.y, c, self.top], width=1)


class Franja(Lienzo):
    """Todas las temporadas sobre una línea: A y B en color, el resto en gris y el promedio como raya."""

    def __init__(self, otras, prom, a, b=None, **k):
        self.d = otras, prom, a, b
        super().__init__(height=dp(20), **k)

    def pintar(self):
        otras, prom, a, b = self.d
        v = [x for x in (*otras, prom, a, b) if x is not None]
        lo, hi = min(v), max(v)
        m = dp(8)
        fx = lambda x: self.x + m + (.5 if hi == lo else (x - lo) / (hi - lo)) * (self.width - 2 * m)
        y = self.center_y
        Color(*REJA)
        RoundedRectangle(pos=(self.x, y - dp(1)), size=(self.width, dp(2)), radius=[dp(1)])
        punto = lambda x, r, c: (Color(*FONDO), Ellipse(pos=(fx(x) - r - dp(1.5), y - r - dp(1.5)), size=(2 * r + dp(3),) * 2),
                                 Color(*c), Ellipse(pos=(fx(x) - r, y - r), size=(2 * r, 2 * r)))
        for x in otras:
            punto(x, dp(3), GRIS)
        Color(*NORMAL)
        Rectangle(pos=(fx(prom) - dp(1), self.y + dp(2)), size=(dp(2), self.height - dp(4)))
        if b is not None:
            punto(b, dp(5.5), SERIE_B)
        punto(a, dp(5.5), SERIE_A)
