"""Mapa del tiempo al estilo de Windy: capa de color, partículas de viento, línea de tiempo y leyenda.

Los datos son una grilla de 9 × 9 puntos (fuentes.grilla). La capa se dibuja como una textura
interpolada sobre el mapa y las partículas se mueven con el viento interpolado, en pantalla.
No usa Fbo ni shaders propios: el controlador Adreno cierra la app con ellos (ver KivyMD #1900).
"""
import random
import time
from datetime import datetime, timedelta
from math import cos, radians, sin, sqrt

from kivy.clock import Clock
from kivy.graphics import (Color, InstructionGroup, Line, MatrixInstruction, Mesh, PopMatrix, PushMatrix, Rectangle,
                           RoundedRectangle, StencilPop, StencilPush, StencilUnUse, StencilUse, Triangle)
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
    """Mapa base de Esri. Los nombres y límites van aparte, en Rotulos, para que queden nítidos sobre los colores."""

    def __init__(self, estilo="oscuro", **k):
        self.estilo = estilo if estilo in ESTILOS else "oscuro"
        _, self.base, self.rotulos = ESTILOS[self.estilo]
        super().__init__(url=ESRI_SERV % self.base, cache_key="cropdata_" + self.estilo + "4", image_ext="png", max_zoom=16,
                         attribution="", **k)

    def componer(self, z, x, y, archivo):
        import io
        import requests
        from PIL import Image
        bajar = lambda serv: Image.open(io.BytesIO(requests.get(
            (ESRI_SERV % serv).format(z=z, x=x, y=y), headers={"User-agent": "CropData"}, timeout=10).content))
        base = bajar(self.base)  # los nombres van en otra capa, encima de los colores (Rotulos)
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
Downloader.MAX_WORKERS = 10  # Esri responde bien en paralelo; con 5 el mapa tardaba al alejar el zoom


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
        self.amplia = None  # grilla gruesa de toda la región, debajo de la fina: se ve al alejar el zoom
        self.rect, self.rect_a, self._uv, self._uv_a = None, None, None, None
        self._tex, self._clave = {}, {}
        self.parts = []
        with self.canvas:
            self.c_amplia = Color(1, 1, 1, 0)
            self.g_amplia = Rectangle()
            self.c_fondo = Color(1, 1, 1, ALFA)
            self.g_fondo = Rectangle()
        self.encima = Particulas()
        self.mallas = self.encima.mallas
        self._ev = None
        mapa.bind(on_map_relocated=lambda *_: self.reposition(), size=lambda *_: self.reposition(),
                  pos=lambda *_: self.reposition())

    # --- datos ---------------------------------------------------------------
    def poner_amplia(self, g):
        self.amplia = g if g and g.get("horas", {}).get("vv") else None
        self.c_amplia.a = ALFA if self.amplia else 0
        self._uv_a = None
        self.reposition()

    def hora_amplia(self):
        """Hora de la grilla amplia que corresponde a la hora mostrada."""
        if not (self.amplia and self.grilla):
            return None
        from datetime import datetime
        d = int((datetime.fromisoformat(self.grilla["inicio"]) - datetime.fromisoformat(self.amplia["inicio"])).total_seconds() // 3600)
        h = self.hora + d
        return h if 0 <= h < len(self.amplia["horas"]["vv"]) else None

    def poner(self, grilla, capa=None, hora=None):
        self.grilla = grilla
        if capa:
            self.capa = capa
        if hora is not None:
            self.hora = max(0, min(self.n_horas - 1, hora)) if grilla else 0
        self._uv = self._uv_a = None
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

    @staticmethod
    def _uv_de(g, h):
        vv, dv = g["horas"]["vv"][h], g["horas"]["dv"][h]
        u = [[-v / 3.6 * sin(radians(d)) for v, d in zip(a, b)] for a, b in zip(vv, dv)]
        w = [[-v / 3.6 * cos(radians(d)) for v, d in zip(a, b)] for a, b in zip(vv, dv)]
        return u, w

    def viento(self):
        """Componentes (este, norte) en m/s, por celda, de la hora actual."""
        if self._uv is None:
            self._uv = self._uv_de(self.grilla, self.hora)
        return self._uv

    def viento_amplio(self):
        h = self.hora_amplia()
        if h is None:
            return None
        if self._uv_a is None:
            self._uv_a = self._uv_de(self.amplia, h)
        return self._uv_a

    def textura(self, cual="fina"):
        """Textura de colores. Con las dos grillas, la fina se desvanece en su orilla y la amplia deja un hueco
        debajo de ella, así no se nota el recuadro de la zona fina."""
        g, h = (self.grilla, self.hora) if cual == "fina" else (self.amplia, self.hora_amplia())
        doble = bool(self.grilla and self.amplia and self.hora_amplia() is not None)
        k = (self.capa, h, id(g), doble)
        if k != self._clave.get(cual):
            m = g["horas"][CAPAS[self.capa][2]][h]
            n, c, s = len(m), len(m[0]), self.SUB
            H, W = (n - 1) * s + 1, (c - 1) * s + 1
            alfa = self._alfa_fina(W, H, s) if cual == "fina" and doble else \
                self._alfa_amplia(W, H, s) if cual == "amplia" and doble else None
            buf = bytearray()
            for y in range(H):
                for x in range(W):
                    buf += bytes(color_de(self.capa, bilineal(m, y / s, x / s)))
                    buf.append(255 if alfa is None else alfa(x, y))
            t = self._tex.get(cual)
            if t is None or t.size != (W, H):
                t = self._tex[cual] = Texture.create(size=(W, H), colorfmt="rgba")
                t.mag_filter = "linear"
            t.blit_buffer(bytes(buf), colorfmt="rgba", bufferfmt="ubyte")
            self._clave[cual] = k
        return self._tex[cual]

    @staticmethod
    def _rampa(d, ancho):
        return int(255 * max(0.0, min(1.0, d / ancho)))

    def _alfa_fina(self, W, H, s):
        ancho = 1.5 * s  # una celda y media de transición
        return lambda x, y: self._rampa(min(x, W - 1 - x, y, H - 1 - y), ancho)

    def _alfa_amplia(self, W, H, s):
        """Transparente bajo la zona fina, opaca fuera, con la misma transición."""
        a, f = self.amplia, self.grilla
        dla = (a["lats"][-1] - a["lats"][0]) / (len(a["lats"]) - 1)
        dlo = (a["lons"][-1] - a["lons"][0]) / (len(a["lons"]) - 1)
        px = lambda lo: (lo - a["lons"][0]) / dlo * s
        py = lambda la: (la - a["lats"][0]) / dla * s
        x0, x1, y0, y1 = px(f["lons"][0]), px(f["lons"][-1]), py(f["lats"][0]), py(f["lats"][-1])
        ancho = 1.5 * s * (f["lons"][1] - f["lons"][0]) / dlo  # la transición de la fina, medida en la amplia
        return lambda x, y: 255 - self._rampa(min(x - x0, x1 - x, y - y0, y1 - y), ancho)

    @staticmethod
    def _pintar(r, tex, x0, y0, x1, y1, mv):
        """Rectángulo con la textura, recortado a mano al área del mapa (sin stencil: en Android fallaba)."""
        r.texture = tex
        mx, my, mw, mh = mv.x, mv.y, mv.width, mv.height
        ax, bx = max(x0, mx), min(x1, mx + mw)
        ay, by = max(y0, my), min(y1, my + mh)
        if bx <= ax or by <= ay:
            r.size = (0, 0)
            return
        w, h = x1 - x0, y1 - y0
        u0, u1, v0, v1 = (ax - x0) / w, (bx - x0) / w, (ay - y0) / h, (by - y0) / h
        r.pos, r.size = (ax, ay), (bx - ax, by - ay)
        r.tex_coords = (u0, v0, u1, v0, u1, v1, u0, v1)

    # --- dibujo --------------------------------------------------------------
    def reposition(self):
        mv = self.parent_mapa
        for r in self.encima.recorte:
            r.pos, r.size = mv.pos, mv.size
        z = mv.zoom
        rect_de = lambda g: (lambda a, b: (a[0], a[1], b[0] - a[0], b[1] - a[1]))(
            mv.get_window_xy_from(g["lats"][0], g["lons"][0], z), mv.get_window_xy_from(g["lats"][-1], g["lons"][-1], z))
        if self.amplia and self.hora_amplia() is not None:
            x0, y0, w, h = self.rect_a = rect_de(self.amplia)
            self._pintar(self.g_amplia, self.textura("amplia"), x0, y0, x0 + w, y0 + h, mv)
        else:
            self.rect_a, self.g_amplia.size = None, (0, 0)
        if not self.grilla:
            self.g_fondo.size = (0, 0)
            for m in self.mallas:
                m.indices = []
            return
        viejo = self.rect
        x0, y0, w, h = self.rect = rect_de(self.grilla)
        x1, y1 = x0 + w, y0 + h
        self._pintar(self.g_fondo, self.textura(), x0, y0, x1, y1, mv)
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
        ua = self.viento_amplio() if self.rect_a else None
        zx0, zy0, zw, zh = self.rect_a if ua else self.rect  # zona donde nacen partículas
        vx0, vy0 = max(zx0, mv.x), max(zy0, mv.y)
        vx1, vy1 = min(zx0 + zw, mv.right), min(zy0 + zh, mv.top)
        if vx1 - vx0 < dp(20) or vy1 - vy0 < dp(20):
            return
        u, v = self.viento()
        nr, nc = len(u) - 1, len(u[0]) - 1
        if ua:
            ax0, ay0, aw, ah = self.rect_a
            anr, anc = len(ua[0]) - 1, len(ua[0][0]) - 1

        def muestra(x, y):  # viento en el punto: grilla fina si cae dentro, si no la amplia
            if x0 <= x <= x0 + w and y0 <= y <= y0 + h:
                fx, fy = (x - x0) / w * nc, (y - y0) / h * nr
                return bilineal(u, fy, fx), bilineal(v, fy, fx)
            fx, fy = (x - ax0) / aw * anc, (y - ay0) / ah * anr
            return bilineal(ua[0], fy, fx), bilineal(ua[1], fy, fx)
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
            p[1] -= 1
            if p[1] <= 0 or not (vx0 <= x <= vx1 and vy0 <= y <= vy1):
                p[0], p[1] = [(random.uniform(vx0, vx1), random.uniform(vy0, vy1))], random.randint(30, 90)
                continue
            if not ua and not (x0 <= x <= x0 + w and y0 <= y <= y0 + h):
                continue
            a, b = muestra(x, y)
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



class Rotulos(MapLayer):
    """Nombres y límites encima de la capa de color, alineados con las teselas del mapa.

    Copia la transformación del mapa (el mismo zoom y desplazamiento), así no puede quedar desfasada.
    """

    def __init__(self, mapa, carpeta, **k):
        super().__init__(**k)
        self.mv, self.carpeta, self.serv = mapa, carpeta, None
        self.tex, self.rects, self.pend = {}, {}, set()  # rects: clave -> (Color, Rectangle)
        self.fallos = {}  # clave -> hora del último fallo: sin señal no se reintenta en cada cuadro
        with self.canvas:
            PushMatrix()
            self.mat = MatrixInstruction()
            self.grupo = InstructionGroup()
            PopMatrix()
        self._previa = None

    def usar(self, serv):
        """serv: servicio de rótulos de Esri, o None para no mostrar."""
        if serv == self.serv:
            return
        self.serv = serv
        self.grupo.clear()
        self.tex, self.rects, self.pend, self.fallos = {}, {}, set(), {}
        self.reposition()

    def archivo(self, z, x, y):
        import os
        return os.path.join(self.carpeta, "rot_%s_%d_%d_%d.png" % (self.serv.split("/")[-1], z, x, y))

    def reposition(self):
        mv = self.mv
        self.mat.matrix = mv._scatter.transform
        if not self.serv:
            return
        vivas = set()
        for t in mv._tiles:
            k = (t.zoom, t.tile_x, t.tile_y)
            vivas.add(k)
            if k in self.rects:
                r = self.rects[k][1]
                if tuple(r.pos) != tuple(t.pos) or tuple(r.size) != tuple(t.size):
                    r.pos, r.size = t.pos, t.size
            elif k in self.tex:
                c = Color(1, 1, 1, 1)
                r = Rectangle(texture=self.tex[k], pos=t.pos, size=t.size)
                self.grupo.add(c)
                self.grupo.add(r)
                self.rects[k] = (c, r)
            elif k not in self.pend and time.time() - self.fallos.get(k, 0) > 30:
                self.pedir(k, t.map_source.get_row_count(t.zoom) - t.tile_y - 1)
        for k in [k for k in self.rects if k not in vivas]:
            c, r = self.rects.pop(k)
            self.grupo.remove(c)
            self.grupo.remove(r)
        if self._previa:
            self._previa.cancel()
        self._previa = Clock.schedule_once(lambda *_: precargar(mv, self), 1.2)

    def pedir(self, k, fila):
        self.pend.add(k)
        serv, ruta = self.serv, self.archivo(k[0], k[1], fila)
        Downloader.instance(self.mv.cache_dir).submit(_bajar_rotulo, self, serv, k, fila, ruta)

    def recibir(self, serv, k, tam, datos):
        self.pend.discard(k)
        if serv != self.serv:
            return
        if datos is None:
            self.fallos[k] = time.time()
            return
        from kivy.graphics.texture import Texture
        t = Texture.create(size=tam, colorfmt="rgba")
        t.blit_buffer(datos, colorfmt="rgba", bufferfmt="ubyte")
        t.flip_vertical()
        self.tex[k] = t
        if len(self.tex) > 60:  # memoria: cada una ocupa unos 260 KB; se olvidan las que no están a la vista
            for v in [v for v in self.tex if v not in self.rects][:20]:
                del self.tex[v]
        self.reposition()

    def unload(self):
        pass


def _bajar_rotulo(capa, serv, k, fila, ruta):
    from PIL import Image
    try:
        _guardar_rotulo(serv, k[0], k[1], fila, ruta)
        im = Image.open(ruta).convert("RGBA")
        return capa.recibir, (serv, k, im.size, im.tobytes())
    except Exception as e:
        print("Rótulo no disponible:", repr(e))
        return capa.recibir, (serv, k, None, None)


def precargar(mv, rotulos=None):
    """Con el mapa quieto, deja guardadas las teselas de 1 y 2 niveles más lejos, para alejar el zoom sin esperas."""
    import os
    ms = mv.map_source
    if not hasattr(ms, "componer"):
        return
    dl = Downloader.instance(mv.cache_dir)
    if len(dl._futures) > 6:  # todavía bajando lo que está a la vista
        return
    lat, lon = mv.lat, mv.lon
    for dz in (1, 2):
        z = mv.zoom - dz
        if z < 3:
            break
        cx, cy = ms.get_x(z, lon), ms.get_y(z, lat)
        for x in range(int(cx) - 2, int(cx) + 3):
            for y in range(int(cy) - 2, int(cy) + 3):
                if not (0 <= x < 2 ** z and 0 <= y < 2 ** z):
                    continue
                fila = ms.get_row_count(z) - y - 1
                f = os.path.join(mv.cache_dir, ms.cache_fmt.format(image_ext=ms.image_ext, cache_key=ms.cache_key,
                                                                   zoom=z, tile_x=x, tile_y=y))
                if not os.path.exists(f):
                    dl.submit(_guardar_tesela, ms, z, x, fila, f)
                if rotulos and rotulos.serv:
                    r = rotulos.archivo(z, x, fila)
                    if not os.path.exists(r):
                        dl.submit(_precargar_rotulo, rotulos.serv, z, x, fila, r)


def _guardar_tesela(ms, z, x, fila, f):
    try:
        ms.componer(z, x, fila, f)
    except Exception:
        pass


def _precargar_rotulo(*a):
    try:
        _guardar_rotulo(*a)
    except Exception:
        pass  # la precarga es un extra: si falla, se baja cuando se mire


def _guardar_rotulo(serv, z, x, fila, ruta):
    """Baja el rótulo si no está guardado. Lanza el error: quien llama decide si le importa."""
    import os
    if os.path.exists(ruta):
        return
    import requests
    r = requests.get((ESRI_SERV % serv).format(z=z, x=x, y=fila), headers={"User-agent": "CropData"}, timeout=10)
    r.raise_for_status()
    tmp = f"{ruta}.{os.getpid()}.{id(r)}"  # se escribe aparte y se renombra: nadie lee un archivo a medias
    with open(tmp, "wb") as fh:
        fh.write(r.content)
    os.replace(tmp, ruta)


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
