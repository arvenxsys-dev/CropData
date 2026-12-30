"""Mapa del tiempo al estilo de Windy: capa de color, partículas de viento, línea de tiempo y leyenda.

Los datos son una grilla de 9 × 9 puntos (fuentes.grilla). La capa se dibuja como una textura
interpolada sobre el mapa y las partículas se mueven con el viento interpolado, en pantalla.
No usa Fbo ni shaders propios: el controlador Adreno cierra la app con ellos (ver KivyMD #1900).
"""
import random
from datetime import datetime, timedelta
from math import cos, radians, sin, sqrt

from kivy.clock import Clock
from kivy.graphics import (Color, Line, Mesh, Rectangle, RoundedRectangle, StencilPop, StencilPush, StencilUnUse,
                           StencilUse, Triangle)
from kivy.graphics.texture import Texture
from kivy.metrics import dp
from kivy.uix.widget import Widget
from kivy_garden.mapview import MapLayer, MapSource
from kivy_garden.mapview.downloader import Downloader

from ..modelo import fmt
from . import graficos as G

# capa: (nombre, unidad, variable de la grilla, [(valor, rgb)])
# Viento: escala clásica de mapas de partículas, en km/h.
CAPAS = {
    "vv": ("Viento", "km/h", "vv", [(0, (98, 113, 183)), (4, (57, 97, 159)), (11, (74, 148, 169)), (18, (77, 141, 123)),
                                     (25, (83, 165, 83)), (32, (53, 159, 53)), (40, (167, 157, 81)), (47, (159, 127, 58)),
                                     (54, (161, 108, 92)), (61, (129, 58, 78)), (68, (175, 80, 136)), (76, (117, 74, 147)),
                                     (86, (109, 97, 163)), (100, (68, 105, 141)), (130, (125, 68, 165))]),
    "t": ("Temperatura", "°C", "t", [(-15, (115, 70, 155)), (-5, (85, 95, 190)), (0, (70, 130, 200)), (5, (75, 170, 190)),
                                     (10, (85, 175, 120)), (15, (160, 185, 75)), (20, (225, 185, 60)), (25, (235, 135, 55)),
                                     (30, (215, 75, 60)), (38, (160, 35, 80))]),
    "pp": ("Lluvia", "mm/h", "pp", [(0, (70, 75, 85)), (.1, (75, 95, 125)), (.5, (55, 120, 200)), (1.5, (40, 175, 215)),
                                    (3, (60, 200, 120)), (6, (225, 215, 60)), (10, (240, 125, 40)), (20, (200, 40, 50))]),
    "nu": ("Nubes", "%", "nu", [(0, (55, 80, 120)), (30, (95, 110, 135)), (60, (150, 155, 165)), (85, (200, 202, 206)),
                                (100, (235, 236, 238))]),
}
TICKS = {"vv": (0, 10, 20, 30, 40, 50, 60, 80), "t": (-5, 0, 5, 10, 15, 20, 25, 30), "pp": (.5, 1.5, 3, 6, 10, 20),
         "nu": (0, 25, 50, 75, 100)}
DIA = "DOM LUN MAR MIÉ JUE VIE SÁB".split()  # strftime %w
MESES = "ene feb mar abr may jun jul ago sep oct nov dic".split()


ESRI_SERV = "https://server.arcgisonline.com/ArcGIS/rest/services/%s/MapServer/tile/{z}/{y}/{x}"
# estilo: (nombre, mapa base, rótulos encima o None)
ESTILOS = {
    "oscuro": ("Oscuro", "Canvas/World_Dark_Gray_Base", "Canvas/World_Dark_Gray_Reference"),
    "relieve": ("Relieve", "Elevation/World_Hillshade_Dark", "Canvas/World_Dark_Gray_Reference"),
    "satelite": ("Satélite", "World_Imagery", "Reference/World_Boundaries_and_Places"),
    "atlas": ("Atlas", "NatGeo_World_Map", None),
    "calles": ("Calles", "World_Street_Map", None),
}


class FuenteNoche(MapSource):
    """Teselas de Esri armadas en una sola imagen: mapa base con los nombres y límites integrados.

    Un solo mapa: los nombres no pueden desalinearse al hacer zoom. La capa de color va encima, semitransparente.
    """

    def __init__(self, estilo="oscuro", **k):
        self.estilo = estilo if estilo in ESTILOS else "oscuro"
        _, self.base, self.rotulos = ESTILOS[self.estilo]
        super().__init__(url=ESRI_SERV % self.base, cache_key="cropdata_" + self.estilo + "3", image_ext="png", max_zoom=16,
                         attribution="", **k)

    def componer(self, z, x, y, archivo):
        import io
        import requests
        from PIL import Image
        bajar = lambda serv: Image.open(io.BytesIO(requests.get(
            (ESRI_SERV % serv).format(z=z, x=x, y=y), headers={"User-agent": "CropData"}, timeout=10).content))
        base = bajar(self.base).convert("RGBA")
        if self.rotulos:
            base.alpha_composite(bajar(self.rotulos).convert("RGBA"))
        import os
        tmp = f"{archivo}.{os.getpid()}.{id(base)}.png"  # se escribe aparte y se renombra: nadie lee un archivo a medias
        base.convert("RGB").save(tmp)
        os.replace(tmp, archivo)


_original = Downloader._load_tile


def _cargar(self, tile):
    """Igual que el de mapview, pero arma las teselas de FuenteNoche."""
    ms = tile.map_source
    if not hasattr(ms, "componer"):
        return _original(self, tile)
    import os
    if tile.state == "done":
        return
    if not os.path.exists(tile.cache_fn):
        try:
            ms.componer(tile.zoom, tile.tile_x, ms.get_row_count(tile.zoom) - tile.tile_y - 1, tile.cache_fn)
        except Exception as e:  # sin red o respuesta rara: la tesela se vuelve a pedir al mover el mapa
            print("Tesela no disponible:", repr(e))
            return
    try:
        from PIL import Image
        im = Image.open(tile.cache_fn).convert("RGBA")
        return _poner, (tile, im.size, im.tobytes())
    except Exception as e:  # archivo dañado: se borra y se vuelve a armar después
        print("Tesela dañada:", repr(e))
        try:
            os.remove(tile.cache_fn)
        except OSError:
            pass


def _poner(tile, size, datos):
    """Crea la textura a mano: en Android el cargador de imágenes pierde la transparencia de estas teselas."""
    from kivy.graphics.texture import Texture
    t = Texture.create(size=size, colorfmt="rgba")
    t.blit_buffer(datos, colorfmt="rgba", bufferfmt="ubyte")
    t.flip_vertical()
    tile.texture = t
    tile.state = "need-animation"


Downloader._load_tile = _cargar


def color_de(capa, v):
    tr = CAPAS[capa][3]
    if v <= tr[0][0]:
        return tr[0][1]
    for (a, c), (b, d) in zip(tr, tr[1:]):
        if v <= b:
            f = (v - a) / (b - a)
            return tuple(int(x + (y - x) * f) for x, y in zip(c, d))
    return tr[-1][1]


def bilineal(m, fy, fx):
    """Valor de la matriz m (filas sur a norte) en la fila fy y columna fx fraccionarias."""
    n, k = len(m) - 1, len(m[0]) - 1
    fy, fx = max(0, min(n, fy)), max(0, min(k, fx))
    i, j = min(int(fy), n - 1), min(int(fx), k - 1)
    a, b = fy - i, fx - j
    return (m[i][j] * (1 - a) * (1 - b) + m[i][j + 1] * (1 - a) * b + m[i + 1][j] * a * (1 - b) + m[i + 1][j + 1] * a * b)


def recortar(w):
    """Limita el dibujo de w a un rectángulo (lo que se asoma fuera del mapa taparía la barra de búsqueda)."""
    with w.canvas.before:
        StencilPush()
        a = Rectangle()
        StencilUse()
    with w.canvas.after:
        StencilUnUse()
        b = Rectangle()
        StencilPop()
    return a, b


ALFA = .6  # cuánto tapa la capa de color al mapa


class Particulas(Widget):
    """Lienzo de las partículas, encima del mapa."""

    def __init__(self, **k):
        super().__init__(**k)
        self.recorte = recortar(self)
        self.mallas = []
        for a in (.12, .25, .4, .58, .8):
            self.canvas.add(Color(1, 1, 1, a))
            m = Mesh(mode="triangles")
            self.canvas.add(m)
            self.mallas.append(m)


class CapaClima(MapLayer):
    """Capa de color dentro del mapa (encima de las teselas) y partículas en un widget aparte, encima de todo."""

    SUB = 8  # subdivisiones por celda de la grilla en la textura

    def __init__(self, mapa, **k):
        super().__init__(**k)
        self.parent_mapa = mapa
        self.grilla, self.capa, self.hora, self.particulas_on = None, "vv", 0, True
        self.rect, self._tex, self._clave, self._uv = None, None, None, None
        self.parts = []
        with self.canvas:
            self.c_fondo = Color(1, 1, 1, ALFA)
            self.g_fondo = Rectangle()
        self.encima = Particulas()
        self.mallas = self.encima.mallas
        self._ev = None
        mapa.bind(on_map_relocated=lambda *_: self.reposition(), size=lambda *_: self.reposition(),
                  pos=lambda *_: self.reposition())

    # --- datos ---------------------------------------------------------------
    def poner(self, grilla, capa=None, hora=None):
        self.grilla = grilla
        if capa:
            self.capa = capa
        if hora is not None:
            self.hora = max(0, min(self.n_horas - 1, hora)) if grilla else 0
        self._uv = None
        self.parts = []
        self.reposition()

    @property
    def n_horas(self):
        return len(self.grilla["horas"]["vv"]) if self.grilla else 0

    def campo(self, var, hora=None):
        return self.grilla["horas"][var][self.hora if hora is None else hora]

    def valor(self, lat, lon, capa=None):
        """Valor interpolado de la capa en un punto, o None si queda fuera de la grilla."""
        if not self.grilla:
            return None
        g = self.grilla
        fy = (lat - g["lats"][0]) / (g["lats"][-1] - g["lats"][0]) * (len(g["lats"]) - 1)
        fx = (lon - g["lons"][0]) / (g["lons"][-1] - g["lons"][0]) * (len(g["lons"]) - 1)
        if not (0 <= fy <= len(g["lats"]) - 1 and 0 <= fx <= len(g["lons"]) - 1):
            return None
        return bilineal(self.campo(CAPAS[capa or self.capa][2]), fy, fx)

    def viento(self):
        """Componentes (este, norte) en m/s, por celda, de la hora actual."""
        if self._uv is None:
            vv, dv = self.campo("vv"), self.campo("dv")
            u = [[-v / 3.6 * sin(radians(d)) for v, d in zip(a, b)] for a, b in zip(vv, dv)]
            w = [[-v / 3.6 * cos(radians(d)) for v, d in zip(a, b)] for a, b in zip(vv, dv)]
            self._uv = u, w
        return self._uv

    def textura(self):
        k = (self.capa, self.hora, id(self.grilla))
        if k != self._clave:
            m = self.campo(CAPAS[self.capa][2])
            n, c, s = len(m), len(m[0]), self.SUB
            H, W = (n - 1) * s + 1, (c - 1) * s + 1
            buf = bytearray()
            for y in range(H):
                for x in range(W):
                    buf += bytes(color_de(self.capa, bilineal(m, y / s, x / s)))
            if self._tex is None or self._tex.size != (W, H):
                self._tex = Texture.create(size=(W, H), colorfmt="rgb")
                self._tex.mag_filter = "linear"
            self._tex.blit_buffer(bytes(buf), colorfmt="rgb", bufferfmt="ubyte")
            self._clave = k
        return self._tex

    # --- dibujo --------------------------------------------------------------
    def reposition(self):
        mv = self.parent_mapa
        for r in self.encima.recorte:
            r.pos, r.size = mv.pos, mv.size
        if not self.grilla:
            self.g_fondo.size = (0, 0)
            for m in self.mallas:
                m.indices = []
            return
        g, z = self.grilla, mv.zoom
        # media celda más allá de los puntos extremos: cada punto pinta su cuadro
        la0, la1 = g["lats"][0], g["lats"][-1]
        lo0, lo1 = g["lons"][0], g["lons"][-1]
        x0, y0 = mv.get_window_xy_from(la0, lo0, z)
        x1, y1 = mv.get_window_xy_from(la1, lo1, z)
        viejo = self.rect
        self.rect = (x0, y0, x1 - x0, y1 - y0)
        self.g_fondo.texture = self.textura()
        # recorte a mano al área del mapa (sin stencil: en Android dejaba la capa sin dibujar)
        mx, my, mw, mh = mv.x, mv.y, mv.width, mv.height
        ax, bx = max(x0, mx), min(x1, mx + mw)
        ay, by = max(y0, my), min(y1, my + mh)
        if bx <= ax or by <= ay:
            self.g_fondo.size = (0, 0)
        else:
            w, h = x1 - x0, y1 - y0
            u0, u1, v0, v1 = (ax - x0) / w, (bx - x0) / w, (ay - y0) / h, (by - y0) / h
            self.g_fondo.pos, self.g_fondo.size = (ax, ay), (bx - ax, by - ay)
            self.g_fondo.tex_coords = (u0, v0, u1, v0, u1, v1, u0, v1)
        if viejo and viejo[2] and self.parts:  # mover las partículas con el mapa
            ax, ay = self.rect[2] / viejo[2], self.rect[3] / viejo[3]
            for p in self.parts:
                p[0] = [(x0 + (x - viejo[0]) * ax, y0 + (y - viejo[1]) * ay) for x, y in p[0]]

    def unload(self):
        pass

    def animar(self, si):
        if si and not self._ev:
            self._ev = Clock.schedule_interval(self._paso, 1 / 30)
        elif not si and self._ev:
            self._ev.cancel()
            self._ev = None
            for m in self.mallas:
                m.indices = []

    def _paso(self, dt):
        mv = self.parent_mapa
        if not (mv and self.rect and self.grilla and self.particulas_on and self.rect[2] > 1):
            for m in self.mallas:
                m.indices = []
            return
        x0, y0, w, h = self.rect
        vx0, vy0 = max(x0, mv.x), max(y0, mv.y)
        vx1, vy1 = min(x0 + w, mv.right), min(y0 + h, mv.top)
        if vx1 - vx0 < dp(20) or vy1 - vy0 < dp(20):
            return
        u, v = self.viento()
        nr, nc = len(u) - 1, len(u[0]) - 1
        cuantas = int(min(380, (vx1 - vx0) * (vy1 - vy0) / dp(24) ** 2))
        while len(self.parts) < cuantas:
            self.parts.append([[(random.uniform(vx0, vx1), random.uniform(vy0, vy1))], random.randint(20, 90)])
        del self.parts[cuantas:]
        k = dp(.55) * min(2.2, max(.6, w / dp(700)))  # píxeles por cuadro por m/s
        largo, ancho = 6, dp(.9)
        verts = [[] for _ in self.mallas]
        idx = [[] for _ in self.mallas]
        for p in self.parts:
            tr = p[0]
            x, y = tr[-1]
            fx, fy = (x - x0) / w * nc, (y - y0) / h * nr
            p[1] -= 1
            if p[1] <= 0 or not (vx0 <= x <= vx1 and vy0 <= y <= vy1):
                p[0], p[1] = [(random.uniform(vx0, vx1), random.uniform(vy0, vy1))], random.randint(30, 90)
                continue
            a, b = bilineal(u, fy, fx), bilineal(v, fy, fx)
            tr.append((x + a * k, y + b * k))
            if len(tr) > largo:
                del tr[0]
            off = 5 - (len(tr) - 1)
            for j in range(len(tr) - 1):
                (ax, ay), (bx, by) = tr[j], tr[j + 1]
                dx, dy = bx - ax, by - ay
                L = sqrt(dx * dx + dy * dy) or 1
                nx, ny = -dy / L * ancho, dx / L * ancho
                q = j + off
                vs, ix = verts[q], idx[q]
                n = len(vs) // 4
                vs += (ax + nx, ay + ny, 0, 0, ax - nx, ay - ny, 0, 0, bx - nx, by - ny, 0, 0, bx + nx, by + ny, 0, 0)
                ix += (n, n + 1, n + 2, n, n + 2, n + 3)
        for m, vs, ix in zip(self.mallas, verts, idx):
            if len(ix) and max(ix) < 65535:
                m.vertices, m.indices = vs, ix
            else:
                m.indices = []



class Leyenda(Widget):
    def __init__(self, **k):
        super().__init__(size_hint=(None, None), size=(dp(300), dp(18)), **k)
        self.capa = "vv"
        self.bind(pos=self.dibujar, size=self.dibujar)

    def poner(self, capa):
        self.capa = capa
        self.dibujar()

    def dibujar(self, *_):
        self.canvas.clear()
        tk = TICKS[self.capa]
        n, cy = len(tk), self.y + self.height / 2  # center_y puede llegar atrasado al mover el widget
        w = (self.width - dp(36)) / n
        with self.canvas:
            Color(0, 0, 0, .45)
            RoundedRectangle(pos=self.pos, size=self.size, radius=[dp(9)])
            t = G.textura(CAPAS[self.capa][1], 10, True)
            Color(1, 1, 1, 1)
            Rectangle(texture=t, pos=(self.x + dp(6), cy - t.height / 2), size=t.size)
            for i, v in enumerate(tk):
                x = self.x + dp(34) + i * w
                Color(*[c / 255 for c in color_de(self.capa, v)], 1)
                Rectangle(pos=(x, self.y + dp(3)), size=(w - dp(1), self.height - dp(6)))
                t = G.textura(fmt(v, 1 if v < 1 and v else 0), 10, True)
                Color(1, 1, 1, 1)
                Rectangle(texture=t, pos=(x + (w - t.width) / 2, cy - t.height / 2), size=t.size)


class LineaTiempo(Widget):
    """Línea de tiempo: botón de reproducir, días y una burbuja con la hora elegida que se arrastra."""

    def __init__(self, inicio, horas, hora, cambiar, **k):
        super().__init__(size_hint_y=None, height=dp(58), **k)
        self.inicio, self.horas, self.hora, self.cambiar = inicio, horas, hora, cambiar
        self._play = None
        self.bind(pos=self.dibujar, size=self.dibujar)

    @property
    def L(self):
        return self.x + dp(56)

    @property
    def R(self):
        return self.right - dp(14)

    def x_de(self, h):
        return self.L + h / max(1, self.horas - 1) * (self.R - self.L)

    def poner(self, h):
        self.hora = max(0, min(self.horas - 1, h))
        self.dibujar()

    def on_touch_down(self, t):
        if not self.collide_point(*t.pos):
            return False
        if t.x < self.L - dp(8):
            self.alternar()
            return True
        t.grab(self)
        self._mover(t)
        return True

    def on_touch_move(self, t):
        if t.grab_current is self:
            self._mover(t)
            return True
        return False

    def on_touch_up(self, t):
        if t.grab_current is self:
            t.ungrab(self)
            return True
        return False

    def _mover(self, t):
        h = round((t.x - self.L) / (self.R - self.L) * (self.horas - 1))
        if h != self.hora:
            self.detener()
            self.poner(h)
            self.cambiar(self.hora)

    def alternar(self):
        if self._play:
            return self.detener()
        self._play = Clock.schedule_interval(self._avanzar, .35)
        self.dibujar()

    def detener(self):
        if self._play:
            self._play.cancel()
            self._play = None
            self.dibujar()

    def _avanzar(self, dt):
        h = self.hora + 1 if self.hora + 1 < self.horas else 0
        self.poner(h)
        self.cambiar(h)

    def dibujar(self, *_):
        self.canvas.clear()
        if self.width < dp(100):
            return
        y = self.y + dp(14)
        with self.canvas:
            Color(0, 0, 0, .45)
            Rectangle(pos=self.pos, size=self.size)
            cx, cy, r = self.x + dp(26), y + dp(8), dp(15)  # reproducir
            Color(1, 1, 1, .95)
            Line(circle=(cx, cy, r), width=dp(1.4))
            if self._play:
                Rectangle(pos=(cx - dp(6), cy - dp(6)), size=(dp(4), dp(12)))
                Rectangle(pos=(cx + dp(2), cy - dp(6)), size=(dp(4), dp(12)))
            else:
                Triangle(points=[cx - dp(4), cy - dp(7), cx - dp(4), cy + dp(7), cx + dp(7), cy])
            Color(1, 1, 1, .3)
            RoundedRectangle(pos=(self.L, y + dp(6)), size=(self.R - self.L, dp(4)), radius=[dp(2)])
            Color(1, 1, 1, .9)
            RoundedRectangle(pos=(self.L, y + dp(6)), size=(self.x_de(self.hora) - self.L, dp(4)), radius=[dp(2)])
            for h in range(0, self.horas, 24):  # días
                f = self.inicio + timedelta(hours=h)
                x = self.x_de(h)
                Color(1, 1, 1, .6)
                Rectangle(pos=(x, y + dp(2)), size=(dp(1), dp(12)))
                if self.x_de(min(self.horas - 1, h + 24)) - x > dp(36):
                    t = G.textura(f"{DIA[int(f.strftime('%w'))]} {f.day}", 10.5)
                    Color(1, 1, 1, .9)
                    Rectangle(texture=t, pos=(x + dp(4), y - dp(13)), size=t.size)
            f = self.inicio + timedelta(hours=self.hora)  # burbuja
            t = G.textura(f"{DIA[int(f.strftime('%w'))]} {f.day} {MESES[f.month - 1]}  {f:%H}:00", 12, True)
            x = max(self.L, min(self.R - t.width - dp(16), self.x_de(self.hora) - t.width / 2 - dp(8)))
            Color(*G.PRIMARIO)
            RoundedRectangle(pos=(x, y + dp(18)), size=(t.width + dp(16), dp(22)), radius=[dp(11)])
            Color(1, 1, 1, 1)
            Rectangle(texture=t, pos=(x + dp(8), y + dp(29) - t.height / 2), size=t.size)
            Color(1, 1, 1, 1)
            px = self.x_de(self.hora)
            from kivy.graphics import Ellipse
            Ellipse(pos=(px - dp(6), y + dp(2)), size=(dp(12), dp(12)))


def hora_inicio(grilla):
    return datetime.fromisoformat(grilla["inicio"])
