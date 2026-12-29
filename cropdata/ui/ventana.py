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
        self.sv.scroll_x = 0 if r <= 0 else max(0, min(1, x / r))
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
def icono(v):
    """(ícono, color) según lluvia, nubosidad y hora."""
    pp, nu = v["pp"] or 0, v["nu"]
    if pp >= 2:
        return "weather-pouring", AGUA
    if pp >= .2:
        return "weather-rainy", AGUA
    if nu is None or nu < 25:
        return ("weather-sunny", SOL) if v["dia"] else ("weather-night", hx("#5a6fa8"))
    if nu < 75:
        return ("weather-partly-cloudy", SOL) if v["dia"] else ("weather-night-partly-cloudy", hx("#5a6fa8"))
    return "weather-cloudy", NUBE


def tono_viento(v):
    """Fondo de rachas: claro hasta 15 km/h, celeste, verde, amarillo y naranjo sobre 50."""
    tr = [(0, "#ffffff"), (15, "#d8eef9"), (25, "#bfe8cf"), (35, "#f7e59a"), (50, "#f6b98a"), (75, "#ec8d8d")]
    for (a, c), (b, d) in zip(tr, tr[1:]):
        if v <= b:
            f = (v - a) / (b - a)
            return [x + (y - x) * f for x, y in zip(hx(c), hx(d))]
    return hx(tr[-1][1])


def tono_temp(t):
    tr = [(-5, "#9fc4f2"), (5, "#cfe3fa"), (15, "#fdf6d8"), (25, "#fbe0b0"), (32, "#f4b49a"), (40, "#e88b8b")]
    t = max(tr[0][0], min(tr[-1][0], t))
    for (a, c), (b, d) in zip(tr, tr[1:]):
        if t <= b:
            f = (t - a) / (b - a)
            return [x + (y - x) * f for x, y in zip(hx(c), hx(d))]


class TablaHoras(Ventana):
    """Pronóstico hora a hora: columnas que se deslizan y rótulos fijos a la izquierda."""

    izq = dp(80)
    FILAS = (("hora", "Hora", "", 30), ("icono", "", "", 34), ("t", "Temperatura", "°C", 46), ("st", "Sens. térmica", "°C", 24),
             ("pp", "Lluvia", "mm", 28), ("vv", "Viento", "km/h", 26), ("ra", "Rachas", "km/h", 26), ("dv", "Dirección", "", 28),
             ("hr", "Humedad", "%", 26), ("dpv", "DPV", "kPa", 26))
    CAB = 30

    def __init__(self, horas, ahora, paso, avisar=None, inicio=None, **k):
        self.horas, self.ahora, self.paso, self.avisar = horas, ahora, paso, avisar
        self.col = dp(44 if paso == 3 else 40)
        self._ini = inicio
        t = [h["t"] for h in horas]
        self.tmin, self.tmax = min(t), max(t)
        super().__init__(dp(self.CAB + sum(f[3] for f in self.FILAS)), **k)

    def ancho(self):
        return len(self.horas) * self.col

    def indice(self, f):
        return next((i for i, h in enumerate(self.horas) if h["hora"] >= f), 0)

    def ir_a(self, f):
        self._ini = f
        self.mostrar(self.indice(f) * self.col)

    def _ubicar(self, *_):
        super()._ubicar()
        if self._ini and self.width > dp(150):
            self.mostrar(self.indice(self._ini) * self.col)

    def primera(self):
        return self.horas[min(len(self.horas) - 1, int(self.corrido / self.col + .5))]["hora"]

    def al_mover(self):
        if self.avisar and self.width > dp(150):
            self.avisar(self.primera())

    def pintar(self, w):
        L, R, c = self.x + self.izq, self.right, self.col
        x0 = L - self.corrido
        i0, i1 = max(0, int(self.corrido / c)), min(len(self.horas), int((self.corrido + self.sv.width) / c) + 2)
        vis = [(i, self.horas[i], x0 + i * c) for i in range(i0, i1)]
        tope = self.top - dp(self.CAB)
        for i, h, x in vis:  # noche
            if not h["dia"]:
                Color(*hx("#eceef6"))
                a, b = max(L, x), min(R, x + c)
                Rectangle(pos=(a, self.y), size=(max(0, b - a), tope - self.y))
        f = (self.ahora - self.horas[0]["hora"]).total_seconds() / 3600 / self.paso
        x = x0 + f * c
        if L <= x <= R:
            Color(*G.PRIMARIO)
            G.guiones([x, self.y, x, tope], dp(4))
        y = tope
        for clave, _, _, alto in self.FILAS:
            y -= dp(alto)
            getattr(self, "_f_" + clave, self._f_num)(w, vis, y, dp(alto), clave, L, R)
        for i, h, x in vis:  # separación de días
            if h["hora"].hour == 0 and x >= L:
                Color(*G.GRIS)
                Rectangle(pos=(x, self.y), size=(1, self.height))
        # columna fija
        Color(*G.FONDO)
        Rectangle(pos=(self.x, self.y), size=(self.izq, self.height))
        y = tope
        for clave, nombre, un, alto in self.FILAS:
            y -= dp(alto)
            w.texto(nombre, self.x, y + dp(alto) / 2 + (dp(6) if un else 0), color=G.TINTA if clave == "t" else G.SUAVE, tam=11)
            if un:
                w.texto(un, self.x, y + dp(alto) / 2 - dp(6), tam=9)
        # rótulo del día: se queda pegado a la izquierda mientras dura
        vistos = {}
        for i, h, x in vis:
            vistos.setdefault(h["hora"].date(), []).append(x)
        for d, xs in vistos.items():
            x = max(L, xs[0]) + dp(4)
            fin = min(R, xs[-1] + c)
            rot = f"{DIA[d.weekday()]} {d.day} {MES[d.month - 1]}"
            if fin - x > dp(66):
                w.texto(rot, x, self.top - dp(self.CAB / 2), color=G.TINTA, tam=13, bold=True)

    def _dentro(self, x, L, R):
        return x + self.col * .25 >= L and x + self.col * .75 <= R + self.col * .5

    def _f_hora(self, w, vis, y, a, k, L, R):
        for _, h, x in vis:
            w.texto(str(h["hora"].hour), x + self.col / 2, y + a / 2, ax=.5, tam=14)

    def _f_icono(self, w, vis, y, a, k, L, R):
        for _, h, x in vis:
            n, col = icono(h)
            w.texto(md_icons[n], x + self.col / 2, y + a / 2, ax=.5, tam=23, color=col, fuente="Icons")

    def _f_t(self, w, vis, y, a, k, L, R):
        fy = lambda t: y + dp(2) + (t - self.tmin) / max(1, self.tmax - self.tmin) * (a - dp(6))
        n = len(self.horas)
        for i, h, x in vis:
            m = x + self.col / 2
            sig = self.horas[i + 1]["t"] if i + 1 < n else h["t"]
            Color(*tono_temp((h["t"] + sig) / 2))
            Quad(points=[m, y, m + self.col, y, m + self.col, fy(sig), m, fy(h["t"])])
        for _, h, x in vis:
            w.texto(f"{fmt(h['t'])}°", x + self.col / 2, y + a / 2, ax=.5, tam=16, color=G.TINTA, bold=True)

    def _f_num(self, w, vis, y, a, k, L, R):
        dec = {"dpv": 1}.get(k, 0)
        for _, h, x in vis:
            v = h[k]
            if v is not None:
                alto_dpv = k == "dpv" and v >= 1.5
                w.texto(fmt(v, dec) + ("°" if k == "st" else ""), x + self.col / 2, y + a / 2, ax=.5, tam=13,
                        color=G.TINTA if k in ("vv", "dpv") else G.SUAVE, bold=alto_dpv)

    def _f_pp(self, w, vis, y, a, k, L, R):
        for _, h, x in vis:
            v = h["pp"] or 0
            if v >= .1:
                Color(*AGUA[:3], .16 + min(v / 10, 1) * .45)
                Rectangle(pos=(x, y), size=(self.col, a))
                w.texto(fmt(v, 1), x + self.col / 2, y + a / 2, ax=.5, tam=13, color=G.TINTA, bold=True)

    def _f_ra(self, w, vis, y, a, k, L, R):
        for _, h, x in vis:
            if h["ra"] is not None:
                Color(*tono_viento(h["ra"]))
                Rectangle(pos=(x, y), size=(self.col + 1, a))
                w.texto(fmt(h["ra"]), x + self.col / 2, y + a / 2, ax=.5, tam=13, color=G.TINTA)

    def _f_dv(self, w, vis, y, a, k, L, R):
        from math import cos, radians, sin
        for _, h, x in vis:
            if h["dv"] is None:
                continue
            g = radians(h["dv"] + 180)  # hacia dónde va
            sx, sy = sin(g), cos(g)
            cx, cy, r = x + self.col / 2, y + a / 2, dp(8)
            Color(*hx("#4d7296"))
            Line(points=[cx - sx * r, cy - sy * r, cx + sx * r * .3, cy + sy * r * .3], width=dp(1.4), cap="none")
            Triangle(points=[cx + sx * r, cy + sy * r, cx + sy * r * .6, cy - sx * r * .6, cx - sy * r * .6, cy + sx * r * .6])


class TiraDias(Ventana):
    """Resumen por día sobre la tabla: ícono, mínima, máxima, lluvia y curva de temperatura."""

    def __init__(self, horas, elegir, extra=None, **k):
        self.elegir, self.sel, self.extra = elegir, horas[0]["hora"].date(), extra or {}
        g = {}
        for h in horas:
            g.setdefault(h["hora"].date(), []).append(h)
        self.dias = []
        for d, l in g.items():
            t = [h["t"] for h in l]
            luz = [h for h in l if h["dia"]] or l
            nu = [h["nu"] for h in luz if h["nu"] is not None]
            pp = sum(h["pp"] or 0 for h in l)
            ic = icono({"pp": 0 if pp < 1 else pp / 4, "nu": sum(nu) / len(nu) if nu else None, "dia": True})
            self.dias.append((d, min(t), max(t), pp, ic, t))
        ts = [x for d in self.dias for x in (d[1], d[2])]
        self.lo, self.hi = min(ts), max(ts)
        self.col = dp(74)
        super().__init__(dp(112), **k)

    def ancho(self):
        return len(self.dias) * self.col

    def tocar(self, x, y):
        i = int(x // self.col)
        if 0 <= i < len(self.dias):
            self.elegir(self.dias[i][0])

    def marcar(self, d):
        if d != self.sel:
            self.sel = d
            i = next((i for i, q in enumerate(self.dias) if q[0] == d), 0)
            if not self.corrido <= i * self.col <= self.corrido + self.sv.width - self.col:
                self.mostrar((i - .5) * self.col)
            self._ev()

    def pintar(self, w):
        c, x0 = self.col, self.x - self.corrido
        base, alto = self.y + dp(4), dp(28)
        fy = lambda t: base + (t - self.lo) / max(1, self.hi - self.lo) * alto
        for i, (d, tn, tx, pp, (ic, col), ts) in enumerate(self.dias):
            x = x0 + i * c
            if x + c < self.x or x > self.right:
                continue
            a, b = max(self.x, x), min(self.right, x + c)
            Color(*(G.PILDORA if d == self.sel else G.TINTE))
            Rectangle(pos=(a, self.y), size=(b - a, self.height))
            Color(*G.PRIMARIO[:3], .28)
            n = len(ts)
            for j in range(n - 1):
                p, q = x + c * j / n, x + c * (j + 1) / n
                if p >= self.x and q <= self.right:
                    Quad(points=[p, self.y, q, self.y, q, fy(ts[j + 1]), p, fy(ts[j])])
            if x >= self.x:
                Color(*G.FONDO)
                Rectangle(pos=(x, self.y), size=(dp(1.5), self.height))
            if x + c * .1 < self.x or x + c * .9 > self.right:
                continue
            m = x + c / 2
            w.texto(f"{DIA[d.weekday()]} {d.day}", m, self.top - dp(12), ax=.5, tam=12, color=G.TINTA, bold=d == self.sel)
            w.texto(md_icons[ic], m, self.top - dp(36), ax=.5, tam=24, color=col, fuente="Icons")
            w.texto(f"{fmt(tn)}°", m - dp(5), self.top - dp(60), ax=1, tam=12, color=G.SUAVE)
            w.texto(f"{fmt(tx)}°", m, self.top - dp(60), tam=15, color=G.TINTA, bold=True)
            pie = f"{fmt(pp, 1)} mm" if pp >= .2 else self.extra.get(d, "")
            w.texto(pie, m, self.top - dp(78), ax=.5, tam=11, color=G.TINTA)
