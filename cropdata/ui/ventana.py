"""Vistas que se deslizan de lado: el gráfico de temporadas con zoom y el pronóstico por horas.

Un ScrollView transparente aporta el arrastre y la inercia; debajo, un lienzo del tamaño de la pantalla
dibuja solo lo visible. Así un año de días o 16 días por hora cuestan lo mismo que una pantalla.
"""
from bisect import bisect_left
from datetime import date, timedelta

from kivy.clock import Clock
from kivy.effects.scroll import ScrollEffect
from kivy.graphics import (Color, Ellipse, Line, Quad, Rectangle, RoundedRectangle, StencilPop, StencilPush,
                           StencilUnUse, StencilUse, Triangle)
from kivy.metrics import dp
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.scrollview import ScrollView
from kivy.uix.widget import Widget
from kivy.utils import get_color_from_hex as hx
from kivymd.icon_definitions import md_icons

from ..modelo import fmt
from . import graficos as G

MES = "ene feb mar abr may jun jul ago sep oct nov dic".split()
DIA = "LUN MAR MIÉ JUE VIE SÁB DOM".split()
SOL, NUBE, AGUA = hx("#e08a00"), hx("#8d979c"), hx("#257de0")


class _Pintor(G.Lienzo):
    def __init__(self, vista, **k):
        self.vista = vista
        super().__init__(size_hint=(1, 1), **k)
        self.size_hint, self.pos_hint = (1, 1), {"x": 0, "y": 0}

    def pintar(self):
        StencilPush()  # recorta lo que se asoma por los lados
        Rectangle(pos=self.pos, size=self.size)
        StencilUse()
        self.vista.pintar(self)
        StencilUnUse()
        Rectangle(pos=self.pos, size=self.size)
        StencilPop()


class _Hoja(Widget):
    """Contenido invisible del ScrollView: solo detecta toques quietos."""

    def __init__(self, vista, **k):
        super().__init__(size_hint=(None, 1), **k)
        self.vista = vista

    def on_touch_down(self, t):
        if self.collide_point(*t.pos):
            t.ud[self] = t.pos
        return False

    def on_touch_up(self, t):
        ini = t.ud.pop(self, None)
        if ini and abs(ini[0] - t.x) < dp(8) and abs(ini[1] - t.y) < dp(8):
            self.vista.tocar(t.x - self.x, t.y - self.y)
        return False


class Deslizador(ScrollView):
    """ScrollView horizontal que cede el dedo a la página si el movimiento es más bien vertical.

    El de Kivy, dentro de otro vertical, retiene el toque aunque no pueda moverse en ese sentido.
    """

    def on_scroll_start(self, t, check_children=True):
        if self.collide_point(*t.pos):
            t.ud["ventana"] = [0, 0, False]  # recorrido en x, en y, y si ya se decidió
        return super().on_scroll_start(t, check_children)

    def on_scroll_move(self, t):
        d = t.ud.get("ventana")
        if d and not d[2] and self._touch is t:
            d[0] += t.dx
            d[1] += t.dy
            if max(abs(d[0]), abs(d[1])) < dp(8):
                return True
            d[2] = True
            if abs(d[1]) > abs(d[0]):
                t.ud[self._get_uid("svavoid")] = True
                self._touch = None
                return False
        return super().on_scroll_move(t)


class Ventana(FloatLayout):
    izq = 0  # ancho de la columna fija

    def __init__(self, alto, **k):
        super().__init__(size_hint_y=None, height=alto, **k)
        self.pintor = _Pintor(self)
        self.sv = Deslizador(do_scroll_y=False, bar_width=dp(3), effect_cls=ScrollEffect, size_hint=(None, None),
                             scroll_timeout=10 ** 6, scroll_distance=dp(8))
        self.hoja = _Hoja(self)
        self.sv.add_widget(self.hoja)
        self.add_widget(self.pintor)
        self.add_widget(self.sv)
        self._ev = Clock.create_trigger(self.pintor.dibujar, -1)
        self.sv.bind(scroll_x=lambda *_: (self._ev(), self.al_mover()))
        self.bind(pos=self._ubicar, size=self._ubicar)

    def _ubicar(self, *_):
        self.sv.pos = self.x + self.izq, self.y
        self.sv.size = max(1, self.width - self.izq), self.height
        self.ajustar()

    def ajustar(self):
        self.hoja.width = max(self.ancho(), self.sv.width)
        self._ev()

    @property
    def corrido(self):
        """Píxeles ocultos a la izquierda."""
        return max(0, min(1, self.sv.scroll_x)) * (self.hoja.width - self.sv.width)

    def mostrar(self, x, suave=False):
        """Lleva el píxel x del contenido al borde izquierdo."""
        r = self.hoja.width - self.sv.width
        if self.sv.effect_x:  # si venía deslizándose, la inercia ganaría
            self.sv.effect_x.velocity = 0
            self.sv.effect_x.is_manual = False
        self.sv.scroll_x = 0 if r <= 0 else max(0, min(1, x / r))
        if self.sv.effect_x:
            self.sv._update_effect_bounds()
        self._ev()

    def ancho(self):
        raise NotImplementedError

    def tocar(self, x, y):
        pass

    def al_mover(self):
        pass


class GraficoTiempo(Ventana):
    """Series diarias de una temporada (día 0 = 1 de mayo) con zoom por días visibles.

    series: [dict(nombre, estilo 'a'|'b'|'prom'|'otra', puntos=[(día, valor)])]
    modo: 'acumulado', 'media' (promedia por semana al alejar) o 'suma' (barras; suma por semana al alejar)
    """

    izq = dp(40)

    def __init__(self, series, unidad, modo="media", rango=(0, 365), meta=None, dec=0, dias=None, marca=None,
                 centro=None, puntos=False, avisar=None, **k):
        self.series = [s for s in series if s["puntos"]]
        self.unidad, self.modo, self.rango, self.meta, self.dec = unidad, modo, rango, meta, dec
        self.dias = min(dias or 999, rango[1] - rango[0])
        self.marca, self.puntos, self.avisar = marca, puntos, avisar
        self._centro = centro
        self._sem = [self._semanal(s["puntos"]) for s in self.series] if modo != "acumulado" else None
        super().__init__(dp(262), **k)

    def _semanal(self, p):
        g = {}
        for i, v in p:
            g.setdefault(i // 7, []).append(v)
        if self.modo == "suma":
            return [(q * 7 + 3, sum(v)) for q, v in sorted(g.items()) if len(v) == 7]
        return [(q * 7 + 3, sum(v) / len(v)) for q, v in sorted(g.items())]

    @property
    def semanal(self):
        return self._sem is not None and not self.puntos and self.dias > 100

    def ppd(self):
        return self.sv.width / self.dias

    def ancho(self):
        return (self.rango[1] - self.rango[0]) * self.ppd()

    def _ubicar(self, *_):
        super()._ubicar()
        if self._centro is not None and self.width > dp(120):
            self.centrar(self._centro)

    def centrar(self, dia):
        self._centro = dia
        self.mostrar((dia - self.rango[0] - self.dias / 2) * self.ppd())

    def visible(self):
        a = self.rango[0] + self.corrido / self.ppd()
        return a, a + self.dias

    def zoom(self, dias, centro=None):
        a, b = self.visible()
        c = centro if centro is not None else self.marca if self.marca is not None and a <= self.marca <= b else (a + b) / 2
        self.dias = max(7, min(self.rango[1] - self.rango[0], dias))
        self.ajustar()
        self.centrar(c)
        self.al_mover()

    def al_mover(self):
        if self.width > dp(120) and self.sv.width > dp(60):
            a, b = self.visible()
            if self.avisar:
                self.avisar(self.dias, (a + b) / 2, self.marca)

    def tocar(self, x, y):
        self.marca = int(self.rango[0] + x / self.ppd())
        self._ev()
        self.al_mover()

    @staticmethod
    def _recorte(p, a, b):
        """Tramo de p entre a y b, interpolando los bordes."""
        i, j = bisect_left(p, (a,)), bisect_left(p, (b,))
        out = list(p[i:j])
        corte = lambda x, q, r: (x, q[1] + (r[1] - q[1]) * (x - q[0]) / (r[0] - q[0]))
        if 0 < i < len(p):
            out.insert(0, corte(a, p[i - 1], p[i]))
        if 0 < j < len(p):
            out.append(corte(b, p[j - 1], p[j]))
        return out

    @staticmethod
    def fecha(i):
        return date(2001, 5, 1) + timedelta(int(i))

    def _color(self, e):
        return {"a": G.SERIE_A, "b": G.SERIE_B, "prom": G.NORMAL, "otra": G.GRIS}[e]

    def pintar(self, w):
        a, b = self.visible()
        L, R, B, T = self.x + self.izq, self.right, self.y + dp(26), self.top - dp(46)
        barras = self.modo == "suma"
        datos = [(s, self._recorte(p, a, b) if not barras else [q for q in p if a - 7 <= q[0] <= b + 7])
                 for s, p in zip(self.series, self._sem if self.semanal else [s["puntos"] for s in self.series])]
        ys = [v for _, p in datos for _, v in p]
        if not ys:
            w.texto("Sin datos en este tramo", (L + R) / 2, (B + T) / 2, ax=.5, tam=13)
            ys = [0, 1]
        lo, hi = (0 if barras else min(ys)), max(ys)
        if hi - lo < 1e-6:
            hi = lo + 1
        pasos = (.02, .05, .1, .2, .5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000)
        paso = next((q for q in pasos if (hi - lo) / q <= 5), 5000)
        lo, hi = int(lo // paso) * paso, -int(-hi // paso) * paso
        fx = lambda x: L + (x - a) / (b - a) * (R - L)
        fy = lambda y: B + (y - lo) / (hi - lo) * (T - B)
        dec = max(self.dec, 2 if paso < .1 else 1 if paso < 1 else 0)
        for i in range(round((hi - lo) / paso) + 1):
            v = lo + i * paso
            Color(*G.REJA)
            Rectangle(pos=(L, fy(v)), size=(R - L, 1))
            w.texto(fmt(v, dec), L - dp(6), fy(v), ax=1)
        self._eje(w, a, b, fx, B)
        if self.meta and lo <= self.meta <= hi:
            Color(*G.SUAVE)
            Line(points=[L, fy(self.meta), R, fy(self.meta)], width=1, dash_length=6, dash_offset=5)
            w.texto(f"suma de cosecha {fmt(self.meta)}", L + dp(4), fy(self.meta) + dp(9))
        orden = {"otra": 0, "prom": 1, "b": 2, "a": 3}
        n = sum(s["estilo"] in "ab" for s, _ in datos) or 1
        for s, p in sorted(datos, key=lambda q: orden[q[0]["estilo"]]):
            e = s["estilo"]
            if barras and e in "ab":
                cw = (7 if self.semanal else 1) * (R - L) / (b - a) * .8 / n
                k = 0 if e == "a" else 1
                Color(*self._color(e))
                for i, v in p:
                    x0 = fx(i + .5) - cw * n / 2 + k * cw
                    x1, x0 = min(R, x0 + max(1, cw - dp(1))), max(L, x0)
                    if v > 0 and x1 > x0:
                        r = min(dp(3), (x1 - x0) / 2, fy(v) - B)
                        RoundedRectangle(pos=(x0, B), size=(x1 - x0, fy(v) - B), radius=[r, r, 0, 0])
                continue
            if barras and e == "prom":  # escalón a escalón: es una suma por barra
                p = [q for q in p if a <= q[0] <= b]
            if barras and e == "otra" or len(p) < 2:
                continue
            Color(*self._color(e))
            q = [c for x, y in p for c in (fx(x), fy(y))]
            if e == "prom":
                G.guiones(q)
            else:
                Line(points=q, width=dp(.8 if e == "otra" else 1.5), joint="round")
            if e in "ab" and (self.puntos or self.dias <= 20 and not self.semanal):
                r = dp(3.5)
                for x, y in s["puntos"]:
                    if a <= x <= b:
                        Ellipse(pos=(fx(x) - r, fy(y) - r), size=(2 * r, 2 * r))
        self._lectura(w, a, b, fx, fy, B, T, barras)

    def _eje(self, w, a, b, fx, B):
        y = B - dp(14)
        d0 = int(a)
        for i in range(d0, int(b) + 1):
            f = self.fecha(i)
            if self.dias > 100:
                if f.day == 15:
                    w.texto(MES[f.month - 1], fx(i), y, ax=.5, tam=10)
                continue
            cada = 1 if self.dias <= 9 else 2 if self.dias <= 18 else 5 if self.dias <= 45 else 10
            if (f.day == 1 or f.day % cada == 0 and f.day != 30 or cada == 1) and a + self.dias * .03 < i + .5 < b - self.dias * .03:
                w.texto(f"{f.day} {MES[f.month - 1]}" if cada > 1 or f.day == 1 or i <= a + 1.5 else str(f.day),
                        fx(i + (.5 if self.modo == "suma" else 0)), y, ax=.5, tam=10)

    def _lectura(self, w, a, b, fx, fy, B, T, barras):
        """Encabezado con los valores del día marcado, y su raya en el gráfico."""
        m = self.marca
        if m is None or not a <= m <= b:
            w.texto("Toca el gráfico para ver los valores de un día", self.x, self.top - dp(9))
            w.texto(self._detalle(), self.x, self.top - dp(27))
            return
        Color(*G.SUAVE)
        x = fx(m + (.5 if barras else 0))
        Rectangle(pos=(x, B), size=(1, T - B))
        f = self.fecha(m)
        titulo = f"{f.day} {MES[f.month - 1]}"
        if self.semanal:
            g, h = self.fecha(m // 7 * 7), self.fecha(m // 7 * 7 + 6)
            titulo = f"Semana del {g.day} {MES[g.month - 1]} al {h.day} {MES[h.month - 1]}"
        w.texto(titulo, self.x, self.top - dp(9), color=G.TINTA, tam=12, bold=True)
        w.texto(self.unidad, self.right, self.top - dp(9), ax=1)
        cx = self.x
        for i, s in enumerate(self.series):
            if s["estilo"] == "otra":
                continue
            p = self._sem[i] if self.semanal else s["puntos"]
            q = m // 7 * 7 + 3 if self.semanal else m
            j = bisect_left(p, (q,))
            v = p[j][1] if j < len(p) and p[j][0] == q else None
            if v is None and self.puntos and p:
                v = min(p, key=lambda z: abs(z[0] - q))[1]
            Color(*self._color(s["estilo"]))
            RoundedRectangle(pos=(cx, self.top - dp(32)), size=(dp(9), dp(9)), radius=[dp(2)])
            cx += dp(13)
            t = f"{s['nombre']}: {'sin dato' if v is None else fmt(v, max(self.dec, 0 if abs(v) >= 100 else 1))}"
            cx += w.texto(t, cx, self.top - dp(27), color=G.TINTA, tam=12) + dp(12)

    def _detalle(self):
        como = {"acumulado": "acumulado día a día", "media": "promedio por semana" if self.semanal else "día a día",
                "suma": "suma por semana" if self.semanal else "por día"}[self.modo]
        return f"{self.unidad}, {'una imagen por punto' if self.puntos else como}"


# --- pronóstico ---------------------------------------------------------------
OSCURO, SOLV, LUNA = hx("#4b4b4b"), hx("#f8b400"), hx("#8cc9ea")
DIAS_LARGOS = "LUNES MARTES MIÉRCOLES JUEVES VIERNES SÁBADO DOMINGO".split()


def cielo(v):
    """Tipo de cielo según lluvia, nubosidad y hora."""
    pp, nu = v["pp"] or 0, v["nu"]
    if pp >= .2:
        return "lluvia"
    if nu is not None and nu >= 80:
        return "nublado"
    if nu is not None and nu >= 25:
        return "parcial" if v["dia"] else "parcial noche"
    return "sol" if v["dia"] else "luna"


def dibujar_cielo(w, tipo, x, y, r, oscuro=False):
    """Ícono relleno centrado en (x, y) con radio r (dp ya aplicados)."""
    from math import cos, pi, sin
    gris = hx("#c9c9c9" if oscuro else "#a9a9a9")
    glifo = lambda n, gx, gy, t, c: w.texto(md_icons[n], gx, gy, ax=.5, tam=t, color=c, fuente="Icons")
    pt = r / dp(1)

    def sol(cx, cy, q):
        Color(*SOLV)
        Ellipse(pos=(cx - q * .56, cy - q * .56), size=(q * 1.12, q * 1.12))
        for k in range(8):
            a = k * pi / 4
            c, s_ = cos(a), sin(a)
            Triangle(points=[cx + c * q * 1.05, cy + s_ * q * 1.05, cx + c * q * .7 - s_ * q * .17, cy + s_ * q * .7 + c * q * .17,
                             cx + c * q * .7 + s_ * q * .17, cy + s_ * q * .7 - c * q * .17])
    if tipo == "sol":
        sol(x, y, r)
    elif tipo == "luna":
        glifo("moon-waning-crescent", x, y, pt * 1.7, LUNA)
    elif tipo == "nublado":
        glifo("cloud", x - r * .35, y + r * .3, pt * 1.3, hx("#e2e2e2" if oscuro else "#c6c6c6"))
        glifo("cloud", x + r * .2, y - r * .15, pt * 1.8, gris)
    elif tipo == "lluvia":
        glifo("cloud", x, y + r * .2, pt * 1.9, gris)
        Color(*hx("#6cb8f5" if oscuro else "#257de0"))
        for k in (-1, 0, 1):
            Line(points=[x + k * r * .4 + r * .08, y - r * .5, x + k * r * .4 - r * .1, y - r * 1.02], width=dp(1.1))
    else:
        if tipo == "parcial":
            sol(x - r * .4, y + r * .3, r * .72)
        else:
            glifo("moon-waning-crescent", x - r * .4, y + r * .35, pt * 1.15, LUNA)
        glifo("cloud", x + r * .22, y - r * .22, pt * 1.75, gris)


def _mezclar(tramos, v):
    v = max(tramos[0][0], min(tramos[-1][0], v))
    for (a, c), (b, d) in zip(tramos, tramos[1:]):
        if v <= b:
            f = (v - a) / (b - a)
            return [x + (y - x) * f for x, y in zip(hx(c), hx(d))]


VIENTO = [(0, "#ffffff"), (11, "#ffffff"), (15, "#4fd5f3"), (21, "#17e07a"), (30, "#3ddc1c"), (38, "#c9d400"), (50, "#f59a16"), (75, "#e84040")]
TEMPER = [(-5, "#a9c9f5"), (5, "#d5e6fb"), (14, "#fdf8dc"), (24, "#fbdcae"), (32, "#f4ab94"), (40, "#e88b8b")]
_degradado = None


def degradado():
    """Textura vertical crema a rosa: el fondo de la curva de temperatura."""
    global _degradado
    if _degradado is None:
        from kivy.graphics.texture import Texture
        tr = [(0, "#f1fbe6"), (35, "#fcfadd"), (70, "#fbead0"), (100, "#f3c6b8")]
        _degradado = Texture.create(size=(1, 64), colorfmt="rgb")
        _degradado.blit_buffer(bytes(int(255 * c) for i in range(64) for c in _mezclar(tr, i / .63)[:3]), colorfmt="rgb", bufferfmt="ubyte")
        _degradado.wrap = "clamp_to_edge"
    return _degradado


class TablaHoras(Ventana):
    """Pronóstico por horas a todo el ancho: ocho columnas visibles y rótulos fijos a la izquierda."""

    izq = dp(112)
    COL = 34
    CAB = 25
    FIJAS = [("hora", "Hora", "h", 25), ("icono", "", "", 27)]
    OPCIONALES = [("t", "Temperatura", "°C", 25), ("st", "Sens. térmica", "°C", 20), ("pp", "Lluvia", "mm", 20),
                  ("vv", "Viento", "km/h", 20), ("ra", "Rachas", "km/h", 17), ("dv", "Dir. viento", "", 20),
                  ("hr", "Humedad", "%", 19), ("dpv", "DPV", "kPa", 19)]

    def __init__(self, horas, ahora, paso, modo="basico", modelos=None, notas=None, avisar=None, inicio=None, filas=None, **k):
        """filas: claves de OPCIONALES que se muestran."""
        """modelos: {nombre: {hora: (temperatura, lluvia)}} para el modo 'comparar'. notas: {día: texto}."""
        self.horas, self.ahora, self.paso, self.avisar, self._ini = horas, ahora, paso, avisar, inicio
        self.notas, self.modelos = notas or {}, modelos or {}
        self.col = dp(self.COL)
        if modo == "comparar":
            self.filas = self.FIJAS + [(("mod", n), n, "°C", 23) for n in self.modelos]
        else:
            ver = set(filas if filas is not None else ("t", "st", "pp", "vv", "ra", "dv"))
            self.filas = self.FIJAS + [f for f in self.OPCIONALES if f[0] in ver]
        t = [h["t"] for h in horas]
        self.tmin, self.tmax = min(t), max(t)
        super().__init__(dp(self.CAB + sum(f[3] for f in self.filas) + 5), **k)

    def ancho(self):
        return len(self.horas) * self.col

    def indice(self, f):
        return next((i for i, h in enumerate(self.horas) if h["hora"] >= f), 0)

    def ir_a(self, f):
        self._ini = f
        self.mostrar(self.indice(f) * self.col)

    def _ubicar(self, *_):
        super()._ubicar()
        if self._ini and self.width > dp(200):
            self.mostrar(self.indice(self._ini) * self.col)

    def primera(self):
        return self.horas[min(len(self.horas) - 1, int(self.corrido / self.col + .5))]["hora"]

    def tramo(self):
        """Fracción visible del total, para el indicador de la tira de días."""
        return self.corrido / self.hoja.width, (self.corrido + self.sv.width) / self.hoja.width

    def al_mover(self):
        if self.avisar and self.width > dp(200):
            self.avisar()

    def pintar(self, w):
        L, R, c = self.x + self.izq, self.right, self.col
        x0 = L - self.corrido
        i0, i1 = max(0, int(self.corrido / c)), min(len(self.horas), int((self.corrido + self.sv.width) / c) + 2)
        vis = [(i, self.horas[i], x0 + i * c) for i in range(i0, i1)]
        tope = self.top - dp(self.CAB)
        Color(*G.FONDO)
        Rectangle(pos=self.pos, size=self.size)
        for i, h, x in vis:
            if not h["dia"]:
                Color(*hx("#e9e9f4"))
                Rectangle(pos=(x, self.y), size=(c + 1, tope - self.y))
        if "t" in [f[0] for f in self.filas]:
            self._curva(vis, tope)
        y = tope
        for clave, _, _, alto in self.filas:
            y -= dp(alto)
            if isinstance(clave, tuple):
                self._f_modelo(w, vis, y, dp(alto), clave[1])
            else:
                getattr(self, "_f_" + clave, self._f_num)(w, vis, y, dp(alto), clave)
        for i, h, x in vis:
            if h["hora"].hour == 0 and i:
                Color(*hx("#b9b9c2"))
                Rectangle(pos=(x, self.y), size=(1, self.height))
        x = x0 + (self.ahora - self.horas[0]["hora"]).total_seconds() / 3600 / self.paso * c
        if L <= x <= R:
            Color(*G.SERIE_B[:3], .75)
            Line(points=[x, self.y, x, self.top], width=1, dash_length=6, dash_offset=5)
        vistos = {}
        for i, h, x in vis:
            vistos.setdefault(h["hora"].date(), []).append(x)
        for d, xs in vistos.items():  # el nombre del día queda a la vista mientras dura
            x, fin = max(L, xs[0]) + dp(9), min(R, xs[-1] + c)
            rot = f"{DIAS_LARGOS[d.weekday()]} {d.day}"
            nota = self.notas.get(d, "")
            if fin - x > dp(84):
                an = w.texto(rot, x, self.top - dp(self.CAB / 2), color=hx("#555555"), tam=13)
                if nota and fin - x > an + dp(92):
                    w.texto(nota, x + an + dp(10), self.top - dp(self.CAB / 2), color=G.PRIMARIO, tam=11, bold=True)
        Color(*hx("#ececec"))
        Rectangle(pos=(self.x, self.y), size=(self.izq, self.height))
        y = tope
        for clave, nombre, un, alto in self.filas:
            y -= dp(alto)
            m = y + dp(alto) / 2
            w.texto(nombre, L - dp(39), m, ax=1, tam=11 if len(nombre) < 15 else 9.5, color=hx("#7d7d7d"))
            if clave == "hora":
                w.texto(md_icons["clock-outline"], L - dp(19), m, ax=.5, tam=13, color=G.TINTA, fuente="Icons")
            elif clave == "dv":
                w.texto(md_icons["windsock"], L - dp(19), m, ax=.5, tam=14, color=G.TINTA, fuente="Icons")
            elif un:
                w.texto(un, L - dp(19), m, ax=.5, tam=11.5, color=G.TINTA)

    def _curva(self, vis, tope):
        """Relleno de temperatura detrás de las filas de temperatura, sensación y lluvia."""
        alto = {f[0]: dp(f[3]) for f in self.filas}
        arriba = tope - alto["hora"] - alto["icono"] * .75
        # la curva baja hasta la última fila seguida de temperatura, sensación y lluvia que esté visible
        claves = [f[0] for f in self.filas]
        i = claves.index("t")
        while i + 1 < len(claves) and claves[i + 1] in ("st", "pp"):
            i += 1
        base = tope - sum(alto[k] for k in claves[:i + 1])
        n = len(self.horas)
        f = lambda t: .28 + .72 * (t - self.tmin) / max(1, self.tmax - self.tmin)
        tex = degradado()
        Color(1, 1, 1, .85)
        for i, h, x in vis:
            a, b = f(h["t"]), f(self.horas[i + 1]["t"] if i + 1 < n else h["t"])
            m = x + self.col / 2
            if i == 0:
                Rectangle(pos=(x, base), size=(self.col / 2, a * (arriba - base)), texture=tex, tex_coords=(0, 0, 1, 0, 1, a, 0, a))
            Quad(points=[m, base, m + self.col, base, m + self.col, base + b * (arriba - base), m, base + a * (arriba - base)],
                 texture=tex, tex_coords=(0, 0, 1, 0, 1, b, 0, a))

    def _f_hora(self, w, vis, y, a, k):
        for _, h, x in vis:
            w.texto(str(h["hora"].hour), x + self.col / 2, y + a / 2, ax=.5, tam=13, color=hx("#8a8a8a"))

    def _f_icono(self, w, vis, y, a, k):
        for _, h, x in vis:
            dibujar_cielo(w, cielo(h), x + self.col / 2, y + a / 2, dp(11))

    def _f_t(self, w, vis, y, a, k):
        for _, h, x in vis:
            w.texto(f"{fmt(h['t'])}°", x + self.col / 2 + dp(1), y + a / 2, ax=.5, tam=15, color=hx("#111111"))

    def _f_num(self, w, vis, y, a, k):
        for _, h, x in vis:
            v = h[k]
            if v is not None:
                w.texto(fmt(v, 1 if k == "dpv" else 0) + ("°" if k == "st" else ""), x + self.col / 2, y + a / 2, ax=.5,
                        tam=14 if k == "vv" else 12.5, color=hx("#222222") if k != "st" else hx("#8a8a8a"),
                        bold=k == "dpv" and v >= 1.5)

    def _f_pp(self, w, vis, y, a, k):
        for _, h, x in vis:
            v = h["pp"] or 0
            if v >= .1:
                Color(*AGUA[:3], .22 + min(v / 10, 1) * .45)
                Rectangle(pos=(x, y), size=(self.col, a))
                w.texto(fmt(v, 1), x + self.col / 2, y + a / 2, ax=.5, tam=12, color=hx("#111111"))

    def _f_ra(self, w, vis, y, a, k):
        n = len(self.horas)
        for i, h, x in vis:
            if h["ra"] is None:
                continue
            sig = self.horas[i + 1]["ra"] if i + 1 < n and self.horas[i + 1]["ra"] is not None else h["ra"]
            ini = -.5 if i == 0 else 0
            for q in range(int(ini * 4), 4):  # de centro a centro, para que el color pase suave
                Color(*_mezclar(VIENTO, h["ra"] + (sig - h["ra"]) * max(0, q + .5) / 4))
                Rectangle(pos=(x + self.col * (.5 + q / 4), y), size=(self.col / 4 + 1, a))
        for _, h, x in vis:
            if h["ra"] is not None:
                w.texto(fmt(h["ra"]), x + self.col / 2, y + a / 2, ax=.5, tam=11, color=hx("#111111"))

    def _f_modelo(self, w, vis, y, a, nombre):
        d = self.modelos[nombre]
        for _, h, x in vis:
            v = d.get(h["hora"])
            if v is None:
                continue
            Color(*_mezclar(TEMPER, v[0]))
            Rectangle(pos=(x, y + 1), size=(self.col + 1, a - 1))
            if (v[1] or 0) >= .2:  # raya azul: ese modelo ve lluvia
                Color(*AGUA)
                Rectangle(pos=(x + dp(5), y + 1), size=(self.col - dp(10), dp(2.5)))
            w.texto(f"{fmt(v[0])}°", x + self.col / 2 + dp(1), y + a / 2 + dp(1), ax=.5, tam=13, color=hx("#111111"))

    def _f_dv(self, w, vis, y, a, k):
        from math import cos, radians, sin
        Color(*hx("#54769c"))
        for _, h, x in vis:
            if h["dv"] is None:
                continue
            g = radians(h["dv"] + 180)  # hacia dónde va
            sx, sy = sin(g), cos(g)
            cx, cy, r = x + self.col / 2, y + a / 2, dp(7.5)
            Line(points=[cx - sx * r, cy - sy * r, cx, cy], width=dp(1.7), cap="none")
            Triangle(points=[cx + sx * r, cy + sy * r, cx - sx * r * .1 + sy * r * .72, cy - sy * r * .1 - sx * r * .72,
                             cx - sx * r * .1 - sy * r * .72, cy - sy * r * .1 + sx * r * .72])


class TiraDias(Ventana):
    """Franja oscura con un resumen por día y, abajo, qué parte de la tabla se está viendo."""

    def __init__(self, horas, elegir, **k):
        self.elegir, self.visto = elegir, (0, .1)
        g = {}
        for h in horas:
            g.setdefault(h["hora"].date(), []).append(h)
        self.dias = []
        for d, l in g.items():
            t = [h["t"] for h in l]
            luz = [h for h in l if h["dia"]] or l
            nu = [h["nu"] for h in luz if h["nu"] is not None]
            pp = sum(h["pp"] or 0 for h in l)
            self.dias.append((d, min(t), max(t), cielo({"pp": pp / 5, "nu": sum(nu) / len(nu) if nu else None, "dia": True}), t))
        self.lo, self.hi = min(d[1] for d in self.dias), max(d[2] for d in self.dias)
        self.col = dp(64)
        super().__init__(dp(98), **k)

    def ancho(self):
        return len(self.dias) * self.col

    def tocar(self, x, y):
        i = int(x // self.col)
        if 0 <= i < len(self.dias):
            self.elegir(self.dias[i][0])

    def seguir(self, a, b):
        """La tabla muestra de la fracción a la b: mueve el indicador y, si hace falta, la tira."""
        self.visto = a, b
        x, r = a * self.hoja.width, self.hoja.width - self.sv.width
        if r > 0 and not self.corrido - 1 <= x <= self.corrido + self.sv.width - self.col * 1.5:
            self.mostrar(x - self.col * .5)
        self._ev()

    def pintar(self, w):
        c, x0 = self.col, self.x - self.corrido
        Color(*OSCURO)
        Rectangle(pos=self.pos, size=self.size)
        base, alto = self.y + dp(18), dp(62)
        fy = lambda t: base + (.08 + .92 * (t - self.lo) / max(1, self.hi - self.lo)) * alto
        puntos = [(x0 + (i + (j + .5) / len(d[4])) * c, t) for i, d in enumerate(self.dias) for j, t in enumerate(d[4])]
        for (p, a), (q, b) in zip(puntos, puntos[1:]):
            if q >= self.x and p <= self.right:
                Color(*_mezclar([(5, "#8f8a84"), (18, "#a8938a"), (28, "#c4a2b4"), (36, "#d08fa8")], (a + b) / 2)[:3], .55)
                Quad(points=[p, base, q, base, q, fy(b), p, fy(a)])
        for i, (d, tn, tx, ci, _) in enumerate(self.dias):
            x = x0 + i * c
            if x + c < self.x or x > self.right:
                continue
            if i:
                Color(1, 1, 1, .45)
                Rectangle(pos=(x, base + dp(4)), size=(1, dp(62)))
            m = x + c / 2
            w.texto(DIA[d.weekday()], m, self.top - dp(14), ax=.5, tam=11.5, color=G.FONDO)
            dibujar_cielo(w, ci, m, self.top - dp(35), dp(11), oscuro=True)
            tx_, tn_ = f"{fmt(tx)}°", f"{fmt(tn)}° / "
            wa, wb = G.textura(tn_, 11).width, G.textura(tx_, 13, True).width
            w.texto(tn_, m - (wa + wb) / 2, self.top - dp(60), tam=11, color=G.FONDO)
            w.texto(tx_, m - (wa + wb) / 2 + wa, self.top - dp(60), tam=13, color=G.FONDO, bold=True)
        # indicador de avance
        X, W, y = self.x + dp(10), self.width - dp(20), self.y + dp(5)
        Color(*hx("#efefef"))
        RoundedRectangle(pos=(X, y), size=(W, dp(8)), radius=[dp(4)])
        a, b = self.visto
        Color(*G.PRIMARIO)
        Line(rounded_rectangle=(X + a * W, y, max(dp(20), (b - a) * W), dp(8), dp(4)), width=dp(1.4))
