"""Interfaz KivyMD de CropData."""
import json
import threading
from datetime import date
from pathlib import Path

from kivy.base import ExceptionHandler, ExceptionManager
from kivy.clock import mainthread
from kivy.core.clipboard import Clipboard
from kivy.core.window import Window
from kivy.metrics import dp
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.image import Image
from kivy.uix.modalview import ModalView
from kivy.uix.screenmanager import NoTransition
from kivy.uix.scrollview import ScrollView
from kivy_garden.mapview import MapMarker, MapSource, MapView
from kivymd.app import MDApp
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.label import MDIcon, MDLabel
from kivymd.uix.screen import MDScreen
from kivymd.uix.screenmanager import MDScreenManager
from kivymd.uix.textfield import MDTextField, MDTextFieldHintText

from .. import diagnostico, fuentes, indicadores as I
from ..cultivos import CULTIVOS, cultivo
from ..modelo import EJEMPLO, INFO, PROM, Modelo, fmt, r_critico
from . import graficos as G

DATA = Path(__file__).resolve().parents[1] / "data"
VARIABLES = {
    "Suma térmica": "gdd", "Temperatura": "tm", "Lluvia": "pp", "DPV": "vpd", "Humedad": "hr", "Suelo": "hs",
}
ROTULO = {"tm": ("Temperatura media, °C", 0), "vpd": ("DPV diurno medio, kPa", 1),
          "hr": ("Humedad relativa media, %", 0), "hs": ("Humedad de suelo 7–28 cm, % vol.", 0)}
ESRI = "https://server.arcgisonline.com/ArcGIS/rest/services/%s/MapServer/tile/{z}/{y}/{x}"
CAPAS = {"Mapa": ("World_Topo_Map", "topo"), "Satélite": ("World_Imagery", "sat")}
DIAS = "lun mar mié jue vie sáb dom".split()


def fecha(f, sem=False):
    return (f"{DIAS[f.weekday()]} " if sem else "") + f"{f.day} {'ene feb mar abr may jun jul ago sep oct nov dic'.split()[f.month - 1]}"


def texto(s, tam=14, color=G.TINTA, bold=False, **k):
    l = MDLabel(text=s, theme_font_size="Custom", font_size=f"{tam}sp", theme_text_color="Custom",
                text_color=color, bold=bold, adaptive_height=True, **k)
    return l


def caja(*hijos, orient="vertical", sep=8, **k):
    b = MDBoxLayout(orientation=orient, spacing=dp(sep), adaptive_height=True, **k)
    for h in hijos:
        b.add_widget(h)
    return b


def tarjeta(*hijos, color=G.FONDO):
    # MDCard no sirve: crea el FBO del efecto de onda, que cierra la app en GPU Adreno (KivyMD #1900).
    return caja(*hijos, padding=dp(16), md_bg_color=color, radius=[dp(16)] * 4)


class Boton(ButtonBehavior, MDBoxLayout):
    """Botón plano, sin el efecto de onda de KivyMD (cierra la app en GPU Adreno, KivyMD #1900)."""


class Pestana(Boton):
    """Una pestaña de la barra inferior: ícono con píldora y nombre."""

    def __init__(self, nombre, icono, **k):
        super().__init__(orientation="vertical", padding=(0, dp(10), 0, dp(10)), spacing=dp(4), **k)
        self.nombre = nombre
        self.pildora = MDBoxLayout(size_hint=(None, None), size=(dp(56), dp(32)), radius=[dp(16)] * 4,
                                   padding=(dp(16), 0), pos_hint={"center_x": .5})
        self.icono = MDIcon(icon=icono, theme_text_color="Custom", text_color=G.SUAVE, pos_hint={"center_y": .5})
        self.pildora.add_widget(self.icono)
        self.rotulo = MDLabel(text=nombre, halign="center", theme_font_size="Custom", font_size="12sp",
                              theme_text_color="Custom", text_color=G.SUAVE, size_hint_y=None, height=dp(18))
        self.add_widget(self.pildora)
        self.add_widget(self.rotulo)

    def marcar(self, activa):
        self.pildora.md_bg_color = G.PILDORA if activa else (0, 0, 0, 0)
        self.icono.text_color = G.PRIMARIO if activa else G.SUAVE
        self.rotulo.text_color = G.TINTA if activa else G.SUAVE
        self.rotulo.bold = activa


class Selector(ModalView):
    """Lista a pantalla casi completa: opciones = [(valor, título, detalle)]. muestras: {valor: color}."""

    def __init__(self, titulo, opciones, actual, elegir, muestras=None, **k):
        super().__init__(size_hint=(.94, .86), background_color=(0, 0, 0, .5), background="", **k)
        col = caja(texto(titulo, 20, bold=True), sep=6, padding=dp(16))
        for v, t, d in opciones:
            f = Boton(orientation="vertical", adaptive_height=True, padding=(dp(12), dp(10)), spacing=dp(2),
                      radius=[dp(12)] * 4, md_bg_color=G.TINTE if v == actual else G.CLARO)
            if muestras:
                m = MDBoxLayout(md_bg_color=muestras[v], radius=[dp(8)] * 4, size_hint=(None, None), size=(dp(64), dp(28)))
                f.add_widget(caja(m, texto(t + (" (en uso)" if v == actual else ""), 16, bold=True,
                                           pos_hint={"center_y": .5}), orient="horizontal", sep=14))
            else:
                f.add_widget(texto(t, 16, bold=True))
            if d:
                f.add_widget(texto(d, 12, G.SUAVE))
            f.bind(on_release=lambda _, v=v: (self.dismiss(), elegir(v)))
            col.add_widget(f)
        sv = ScrollView(do_scroll_x=False)
        sv.add_widget(col)
        fondo = MDBoxLayout(md_bg_color=G.FONDO, radius=[dp(20)] * 4)
        fondo.add_widget(sv)
        self.add_widget(fondo)


class Mapa(MapView):
    """MapView que avisa el toque simple con la coordenada."""

    def __init__(self, tocar, **k):
        super().__init__(**k)
        self.tocar = tocar
        self.paneles = []  # widgets encima del mapa: sus toques no son del mapa

    def on_touch_down(self, t):
        if any(p.collide_point(*t.pos) for p in self.paneles):
            return False
        if self.collide_point(*t.pos):
            t.ud["en_mapa"] = True
        return super().on_touch_down(t)

    def on_touch_up(self, t):
        quieto = abs(t.x - t.ox) + abs(t.y - t.oy) < dp(8)
        if t.ud.get("en_mapa") and quieto and not t.is_mouse_scrolling:
            c = self.get_latlon_at(t.x - self.x, t.y - self.y)
            self.tocar(c.lat, c.lon)
        return super().on_touch_up(t)


class Resguardo(ExceptionHandler):
    """Un error en una pantalla se anota y la app sigue; si se repite sin parar, la deja cerrar."""

    veces = 0

    def handle_exception(self, inst):
        self.veces += 1
        diagnostico.anotar((type(inst), inst, inst.__traceback__))
        return ExceptionManager.PASS if self.veces <= 20 else ExceptionManager.RAISE


class CropDataApp(MDApp):
    title = "CropData"

    def build(self):
        self.theme_cls.theme_style = "Light"
        self.dir = Path(self.user_data_dir)
        self.informe = diagnostico.iniciar(self.dir)
        ExceptionManager.add_handler(Resguardo())
        self.cambio, self.pintado = 0, {}  # evita rehacer una pestaña si nada cambió
        self.guardado = self.leer("estado.json", {})
        self.registros = self.leer("cosechas.json", {})
        if not isinstance(self.registros, dict):
            self.registros = {}
        self.tema = self.guardado.get("tema", "hoja")
        if self.tema not in G.TEMAS:
            self.tema = "hoja"
        G.usar_tema(self.tema)
        self.theme_cls.primary_palette = G.TEMAS[self.tema][2]
        Window.clearcolor = G.CLARO
        self.clave = self.guardado.get("cultivo", "frambuesa")
        if self.clave not in CULTIVOS:
            self.clave = "frambuesa"
        self.bases = self.guardado.get("bases", {})
        self.var, self.resp, self.modelo_pron, self.capa = "gdd", "inicio", "ecmwf_ifs025", "Mapa"
        self.contra, self.aviso, self.estado, self.hallados = PROM, "", "", []
        self.demo = json.loads((DATA / "malalhue.json").read_text(encoding="utf-8"))
        self.ndvi = json.loads((DATA / "ndvi.json").read_text())
        self.sm = MDScreenManager(transition=NoTransition())
        self.vistas = {"Resumen": self.resumen, "Clima": self.clima, "Pronóstico": self.pronostico,
                       "NDVI": self.satelite, "Cosecha": self.cosecha}
        self.cont = {}
        for n in self.vistas:
            sc = MDScreen(name=n)
            sv = ScrollView(do_scroll_x=False, bar_width=dp(3))
            self.cont[n] = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(12),
                                       padding=(dp(14), dp(14), dp(14), dp(20)))
            sv.add_widget(self.cont[n])
            sc.add_widget(sv)
            self.sm.add_widget(sc)
        self.barra = MDBoxLayout(size_hint_y=None, height=dp(76), md_bg_color=G.TINTE)
        for n, ic in (("Resumen", "view-dashboard-outline"), ("Clima", "chart-line"),
                      ("Pronóstico", "weather-partly-rainy"), ("NDVI", "satellite-variant"),
                      ("Cosecha", "fruit-cherries")):
            t = Pestana(n, ic)
            t.bind(on_release=lambda t: self.ir(t.nombre))
            self.barra.add_widget(t)
        self.raiz = raiz = MDBoxLayout(orientation="vertical", md_bg_color=G.CLARO)
        self.cab = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(8),
                               padding=(dp(14), dp(14), dp(14), dp(12)), md_bg_color=G.PRIMARIO)
        for w in (self.cab, self.sm, self.barra):
            raiz.add_widget(w)
        self.crear_mapa()
        self.usar_lugar(self.demo, json.loads((DATA / "pronostico.json").read_text()))
        return raiz

    # --- datos guardados --------------------------------------------------
    def leer(self, n, defecto):
        try:
            return json.loads((self.dir / n).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return defecto

    def escribir(self, n, d):
        (self.dir / n).write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")

    @property
    def llave(self):
        return f"{self.lugar['lat']:.3f},{self.lugar['lon']:.3f}/{self.clave}"

    @property
    def es_demo(self):
        return self.lugar["nombre"] == self.demo["nombre"] and self.lugar["lat"] == self.demo["lat"]

    # --- lugar, cultivo y series -------------------------------------------
    def usar_lugar(self, lugar, pron=None):
        self.lugar = lugar
        self.pron, self.pron_fecha, self.pron_muestra = {}, None, bool(pron)
        if pron:
            self.pron = fuentes.leer_pronostico(pron, lugar["lat"])
            self.pron_fecha = pron.get("emitido")
        c = self.cultivo()
        self.m = Modelo(lugar["dias"], c["tb"], c["tu"], c["ref"])
        self.sel, self.contra = self.m.completas[-1], PROM
        self.pintar()

    def cultivo(self):
        c = cultivo(self.clave)
        c["tb"] = self.bases.get(self.clave, c["tb"])
        return c

    def elegir_cultivo(self, k):
        self.clave = k
        self.recalcular()

    def mover_base(self, d):
        b = self.cultivo()["tb"] + d
        if 0 <= b <= 15:
            self.bases[self.clave] = b
            self.recalcular()

    def recalcular(self):
        c = self.cultivo()
        self.m.fijar_cultivo(c["tb"], c["tu"], c["ref"])
        self.guardar_estado()
        self.pintar()

    def guardar_estado(self):
        self.escribir("estado.json", {"cultivo": self.clave, "bases": self.bases, "tema": self.tema})

    def elegir_tema(self, t):
        self.tema = t
        G.usar_tema(t)
        self.theme_cls.primary_palette = G.TEMAS[t][2]
        Window.clearcolor = self.raiz.md_bg_color = G.CLARO
        self.cab.md_bg_color = G.PRIMARIO
        self.barra.md_bg_color = G.TINTE
        self.guardar_estado()
        self.pintar()

    def elegir_serie(self, a):
        self.sel = a
        if self.contra == a:
            self.contra = PROM
        self.pintar()

    # --- navegación --------------------------------------------------------
    def ir(self, nombre):
        self.sm.current = nombre
        self.marcar_pestana()
        if self.pintado.get(nombre) != self.cambio:
            self.pintar_vista()

    def elegir(self, attr, valor):
        setattr(self, attr, valor)
        self.pintar()

    def boton(self, s, activo, accion, claro=False, icono=None, **k):
        fondo = (G.FONDO if claro else G.PRIMARIO) if activo else (G.FICHA if claro else G.BOTON)
        tinta = (G.PRIMARIO if claro else G.FONDO) if activo else (G.FONDO if claro else G.TINTA)
        b = Boton(md_bg_color=fondo, radius=[dp(12)] * 4, size_hint_y=None, height=dp(44), padding=(dp(6), 0), **k)
        if icono:
            b.add_widget(MDIcon(icon=icono, theme_text_color="Custom", text_color=tinta, size_hint_x=None, width=dp(26),
                                pos_hint={"center_y": .5}))
        b.add_widget(MDLabel(text=s, halign="center", theme_font_size="Custom", font_size="13sp", bold=activo,
                             theme_text_color="Custom", text_color=tinta, shorten=True, shorten_from="right"))
        b.bind(on_release=lambda *_: accion())
        return b

    def boton_icono(self, icono, accion):
        b = Boton(md_bg_color=G.FICHA, radius=[dp(12)] * 4, size_hint=(None, None), size=(dp(44), dp(44)),
                  padding=(dp(10), 0))
        b.add_widget(MDIcon(icon=icono, halign="center", theme_text_color="Custom", text_color=G.FONDO,
                            pos_hint={"center_y": .5}, size_hint_x=1))
        b.bind(on_release=lambda *_: accion())
        return b

    def fila(self, botones):
        return caja(*botones, orient="horizontal", sep=6)

    def abrir_cultivos(self):
        Selector("Elige el cultivo", [
            (k, f"{v[0]}: base {fmt(self.bases.get(k, v[1]), 1)} °C" + (f", tope {fmt(v[2], 1)} °C" if v[2] else ""),
             f"{v[4]}. {v[5]}") for k, v in CULTIVOS.items()], self.clave, self.elegir_cultivo).open()

    def abrir_temas(self):
        Selector("Color de la app", [(k, n, "") for k, (n, _, _) in G.TEMAS.items()], self.tema, self.elegir_tema,
                 {k: G.hx(c) for k, (_, c, _) in G.TEMAS.items()}).open()

    def abrir_contra(self):
        op = [(PROM, "Promedio de las últimas 5 temporadas",
               f"{I.nombre(self.m.completas[0])} a {I.nombre(self.m.completas[-1])}")]
        op += [(a, I.nombre(a), "en curso" if self.m.en_curso(a) else "") for a in reversed(self.m.anios) if a != self.sel]
        Selector(f"Comparar {I.nombre(self.sel)} con", op, self.contra, lambda v: self.elegir("contra", v)).open()

    def abrir_modelos(self):
        falta = ("No está en la muestra incluida: toca Actualizar." if self.pron_muestra
                 else "No entregó datos completos para este lugar.")
        op = [(k, n, d if k in self.pron else f"{d}. {falta}")
              for k, (n, d) in fuentes.MODELOS.items()]
        op.append(("meteoblue", "meteoblue", "Servicio propietario: requiere una clave propia. Aún no conectado."))
        Selector("Modelo de pronóstico", op, self.modelo_pron,
                 lambda v: v != "meteoblue" and self.elegir("modelo_pron", v)).open()

    def pintar(self):
        """Algo cambió: rehace la cabecera y la pestaña visible; las demás, al abrirlas."""
        self.cambio += 1
        self.pintar_cabecera()
        self.pintar_vista()

    def marcar_pestana(self):
        for t in self.barra.children:
            t.marcar(t.nombre == self.sm.current)

    def pintar_cabecera(self):
        self.marcar_pestana()
        self.cab.clear_widgets()
        self.cab.add_widget(self.fila([
            self.boton(self.lugar["nombre"], True, self.abrir_mapa, True, "map-marker", size_hint_x=1.15),
            self.boton(self.cultivo()["nombre"], True, self.abrir_cultivos, True, "fruit-cherries"),
            self.boton_icono("palette-outline", self.abrir_temas)]))
        self.cab.add_widget(self.fila([
            self.boton(I.nombre(a)[2:], a == self.sel, lambda a=a: self.elegir_serie(a), True) for a in self.m.anios]))
        self.cab.add_widget(self.boton(f"Comparar con: {self.m.nombre(self.contra)}", False, self.abrir_contra, True,
                                       "compare-horizontal"))

    def pintar_vista(self):
        n = self.sm.current
        self.pintado[n] = self.cambio
        self.cont[n].clear_widgets()
        for w in self.vistas[n]():
            self.cont[n].add_widget(w)

    # --- mapa ----------------------------------------------------------------
    def crear_mapa(self):
        self.mv = ModalView(size_hint=(1, 1), background_color=(0, 0, 0, 0), background="", auto_dismiss=True)
        fl = FloatLayout()
        self.mapa = Mapa(self.marcar, lat=self.demo["lat"], lon=self.demo["lon"], zoom=10,
                         cache_dir=str(self.dir / "mapas"), size_hint=(1, 1))
        self.pin = MapMarker(lat=self.demo["lat"], lon=self.demo["lon"])
        self.mapa.add_marker(self.pin)
        fl.add_widget(self.mapa)
        self.arriba = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(6), padding=dp(12),
                                  md_bg_color=G.FONDO, radius=[0, 0, dp(18), dp(18)], pos_hint={"top": 1})
        self.abajo = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(8), padding=dp(14),
                                 md_bg_color=G.FONDO, radius=[dp(18), dp(18), 0, 0], pos_hint={"y": 0})
        fl.add_widget(self.arriba)
        fl.add_widget(self.abajo)
        self.mapa.paneles = [self.arriba, self.abajo]
        self.mv.add_widget(fl)
        self.campo = MDTextField(MDTextFieldHintText(text="Buscar ciudad, pueblo o sector"), mode="outlined")
        self.campo.bind(on_text_validate=lambda *_: self.buscar())
        self.punto = {k: self.demo[k] for k in ("nombre", "detalle", "lat", "lon")}
        self.poner_capa("Mapa")

    def poner_capa(self, n):
        self.capa = n
        serv, clave = CAPAS[n]
        self.mapa.map_source = MapSource(url=ESRI % serv, cache_key="esri_" + clave, image_ext="jpg", max_zoom=17,
                                         cache_dir=str(self.dir / "mapas"),
                                         attribution="Mapas © Esri y colaboradores")
        self.pintar_mapa()

    def abrir_mapa(self):
        self.estado, self.hallados = "", []
        self.pintar_mapa()
        self.mv.open()

    def pintar_mapa(self):
        self.arriba.clear_widgets()
        self.arriba.add_widget(self.fila([
            self.boton("Volver", False, self.mv.dismiss, icono="arrow-left"),
            *[self.boton(c, c == self.capa, lambda c=c: self.poner_capa(c)) for c in CAPAS]]))
        if self.campo.parent:
            self.campo.parent.remove_widget(self.campo)
        self.arriba.add_widget(self.campo)
        self.arriba.add_widget(self.boton("Buscar", True, self.buscar, icono="magnify"))
        for h in self.hallados[:5]:
            f = Boton(orientation="vertical", adaptive_height=True, padding=(dp(12), dp(8)), radius=[dp(10)] * 4,
                      md_bg_color=G.CLARO)
            f.add_widget(texto(h["nombre"], 15, bold=True))
            f.add_widget(texto(h["detalle"], 12, G.SUAVE))
            f.bind(on_release=lambda _, h=h: self.ir_a(h))
            self.arriba.add_widget(f)
        self.abajo.clear_widgets()
        p = self.punto
        self.abajo.add_widget(texto(p["nombre"], 18, bold=True))
        self.abajo.add_widget(texto(f"{p['detalle']}  {fmt(p['lat'], 3)}, {fmt(p['lon'], 3)}".strip(), 13, G.SUAVE))
        if self.estado:
            self.abajo.add_widget(texto(self.estado, 14, G.PRIMARIO))
        self.abajo.add_widget(self.boton("Analizar este lugar", True, self.analizar))

    def marcar(self, lat, lon, nombre="Punto elegido", detalle=""):
        self.punto = {"nombre": nombre, "detalle": detalle, "lat": round(lat, 4), "lon": round(lon, 4)}
        self.pin.lat, self.pin.lon = lat, lon
        self.mapa.trigger_update(True)
        self.estado = "" if lat < 0 else "Las temporadas mayo–abril están pensadas para el hemisferio sur."
        self.pintar_mapa()

    def ir_a(self, h):
        self.hallados = []
        self.mapa.center_on(h["lat"], h["lon"])
        self.mapa.zoom = 12
        self.marcar(h["lat"], h["lon"], h["nombre"], h["detalle"])

    def en_hilo(self, trabajo, listo):
        """Ejecuta trabajo() fuera de la interfaz y entrega listo(resultado, error) en ella."""
        fin = mainthread(listo)

        def correr():
            try:
                r, e = trabajo(), None
            except fuentes.ErrorFuente as x:
                r, e = None, str(x)
            except Exception as x:  # respuesta inesperada: no dejar la pantalla esperando
                r, e = None, f"No se pudo leer la respuesta ({type(x).__name__})."
            fin(r, e)
        threading.Thread(target=correr, daemon=True).start()

    def buscar(self):
        q = self.campo.text.strip()
        if len(q) < 2:
            return

        def listo(r, e):
            self.hallados = r or []
            self.estado = e or ("" if r else "Sin resultados. Prueba otro nombre o toca el mapa.")
            self.pintar_mapa()
        self.en_hilo(lambda: fuentes.buscar(q), listo)

    def analizar(self):
        p = dict(self.punto)
        if (p["nombre"], p["lat"]) == (self.demo["nombre"], self.demo["lat"]):
            self.mv.dismiss()
            return self.usar_lugar(self.demo, json.loads((DATA / "pronostico.json").read_text()))
        n = f"lugar_{p['lat']:.3f}_{p['lon']:.3f}.json"
        self.estado = "Descargando cinco temporadas de clima…"
        self.pintar_mapa()

        def listo(r, e):
            if e:
                viejo = self.leer(n, None)  # sin señal: usa la última copia de este punto
                if not viejo:
                    self.estado = e
                    return self.pintar_mapa()
                r = viejo
            else:
                r = {**p, **r}
                self.escribir(n, r)
            self.mv.dismiss()
            self.usar_lugar(r)
            self.actualizar_pron()
        self.en_hilo(lambda: fuentes.clima(p["lat"], p["lon"]), listo)

    def actualizar_pron(self):
        lugar = self.lugar
        self.aviso_pron = "Descargando pronóstico…"
        self.pintar()

        def listo(r, e):
            if lugar is not self.lugar:
                return
            self.aviso_pron = e or ""
            if r:
                self.pron, self.pron_fecha, self.pron_muestra = r, date.today().isoformat(), False
            self.pintar()
        self.en_hilo(lambda: fuentes.pronostico(lugar["lat"], lugar["lon"]), listo)

    aviso_pron = ""

    # --- pantallas -------------------------------------------------------------
    def frase(self, a, contra):
        d, meta = self.m.adelanto(a, contra)
        if d is None or (not meta and not self.m.en_curso(a)):
            return "No alcanza la suma térmica"
        return "A la par" if d == 0 else f"{abs(d)} días {'antes' if d < 0 else 'después'}"

    def resumen(self):
        m, a, b = self.m, self.sel, self.contra
        c = self.cultivo()
        if self.informe:
            yield tarjeta(texto("La app se cerró la última vez", 15, bold=True),
                          texto("Copia el informe y envíalo a quien mantiene la app para corregirlo. "
                                "Incluye el modelo del teléfono y el error, no tus cosechas.", 13),
                          self.fila([self.boton("Copiar informe", True, lambda: Clipboard.copy(self.informe)),
                                     self.boton("Ocultar", False, lambda: self.elegir("informe", ""))]),
                          color=G.hx("#ffe9b8"))
        yield tarjeta(texto(f"{c['nombre']}: calor {I.nombre(a)} contra {m.nombre(b)}", 13, G.SUAVE),
                      texto(self.frase(a, b), 26, bold=True), texto(m.lectura(a, b), 14))
        dias = m.proyectar(self.pron.get(self.modelo_pron, []))
        if dias:
            f, origen = dias
            prom = date(m.actual + (c["ref"][0] < I.MES_INICIO), *c["ref"])
            como = {"observado": "ya se alcanzó el", "pronóstico": "se alcanzaría, según el pronóstico, el",
                    "promedio": "se alcanzaría, siguiendo el ritmo promedio, el"}[origen]
            yield tarjeta(texto(f"Temporada en curso {I.nombre(m.actual)}", 13, G.SUAVE),
                          texto(f"La suma térmica de cosecha {como} {fecha(f)}.", 16, bold=True),
                          texto(f"{fmt(m.meta())} GD, lo que el promedio junta al {fecha(prom)} "
                                "(inicio aproximado de cosecha).", 12, G.SUAVE), color=G.TINTE)
        filas = [texto(f"{I.nombre(a)} contra {m.nombre(b)}", 15, bold=True),
                 texto("Naranja: más alto. Azul: más bajo." +
                       (" Solo hasta el último día con datos." if m.en_curso(a) or b != PROM and m.en_curso(b) else ""),
                       12, G.SUAVE)]
        for k, v, ref, z in m.comparar(a, b):
            n, u, d = INFO[k]
            val = texto(f"{fmt(v, d)} {u}", 14, bold=True, halign="right", size_hint_x=.42)
            filas.append(caja(caja(texto(n, 13), val, orient="horizontal"), G.Desvio(z),
                              texto(f"contra {fmt(ref, 1 if abs(ref) < 10 else d)} {u}", 11, G.SUAVE), sep=2))
        yield tarjeta(*filas)

    def clima(self):
        m, a, b = self.m, self.sel, self.contra
        ks = list(VARIABLES.items())
        yield caja(*[self.fila([self.boton(n, v == self.var, lambda v=v: self.elegir("var", v)) for n, v in g])
                     for g in (ks[:3], ks[3:])], sep=6)
        otras = [x for x in m.anios if x not in (a, b)]
        ley = texto(f"Línea de color: {I.nombre(a)}. Negro cortado: {m.nombre(b)}. Gris: otras temporadas.", 12, G.SUAVE)
        barras = lambda f: [(I.nombre(x), f(x), x) for x in m.anios]
        if self.var == "gdd":
            c = self.cultivo()
            s = [(m.ac[x], "otra") for x in otras] + [(m.ac[b], "normal"), (m.ac[a], "sel")]
            yield tarjeta(texto(f"Suma térmica de {c['nombre'].lower()}", 16, bold=True),
                          G.Lineas(s, "Grados día desde el 1 de agosto", 0, (92, 365), meta=m.meta(b)), ley)

            def dif(x):
                d, meta = m.adelanto(x)
                return d if meta or m.en_curso(x) else None
            yield tarjeta(texto("Adelanto o atraso contra el promedio", 16, bold=True),
                          texto(f"Días en llegar a la suma que el promedio junta al {fecha(date(2001, *c['ref']))}. "
                                "Negativo: más precoz.", 12, G.SUAVE), G.BarrasTemporada(barras(dif), a, " d"))
            orig = cultivo(self.clave)["tb"]
            yield tarjeta(texto(f"Temperatura base: {fmt(c['tb'], 1)} °C", 16, bold=True),
                          self.fila([self.boton("− 0,5", False, lambda: self.mover_base(-.5)),
                                     self.boton("+ 0,5", False, lambda: self.mover_base(.5))]),
                          texto(f"Publicada: {fmt(orig, 1)} °C. {c['fuente']}. {c['nota']}", 12, G.SUAVE))
        elif self.var == "pp":
            yield tarjeta(texto(f"Lluvia mensual {I.nombre(a)}", 16, bold=True),
                          G.BarrasMes(m.mensual(a, "pp"), m.mensual(b, "pp"), "mm por mes"),
                          texto(f"Raya negra: {m.nombre(b)}.", 12, G.SUAVE))
            yield self.tarjeta_barras("lluvia_cosecha", barras)
        else:
            pts = lambda x: [(d + 15, v) for d, v in zip(G.INICIO_MES, m.mensual(x, self.var)) if v is not None]
            s = [(pts(x), "otra") for x in otras] + [(pts(b), "normal"), (pts(a), "sel")]
            r, dec = ROTULO[self.var]
            yield tarjeta(texto(r.split(",")[0], 16, bold=True), G.Lineas(s, r, dec=dec), ley)
            yield self.tarjeta_barras({"tm": "dias_calor", "vpd": "horas_vpd", "hr": "horas_botrytis",
                                       "hs": "balance_cosecha"}[self.var], barras)

    def tarjeta_barras(self, k, barras):
        m, (n, u, d) = self.m, INFO[k]
        ref = m.indicadores(PROM)[k]
        nota = f"Promedio 5 temporadas: {fmt(ref, 1 if abs(ref) < 10 else d)} {u}."
        if m.en_curso(m.actual):
            nota += f" {I.nombre(m.actual)} va en curso."
        return tarjeta(texto(n, 16, bold=True),
                       G.BarrasTemporada(barras(lambda x: m.indicadores(x)[k]), self.sel, " " + u), texto(nota, 12, G.SUAVE))

    def pronostico(self):
        nom, centro = fuentes.MODELOS[self.modelo_pron]
        yield self.fila([self.boton(f"Modelo: {nom}", True, self.abrir_modelos, icono="tune", size_hint_x=1.6),
                         self.boton("Actualizar", False, self.actualizar_pron, icono="refresh")])
        if self.aviso_pron:
            yield tarjeta(texto(self.aviso_pron, 14), color=G.hx("#ffe9b8"))
        if not self.pron:
            yield tarjeta(texto("Aún no hay pronóstico para este lugar.", 15))
            return
        emit = date.fromisoformat(self.pron_fecha)
        futuro = {k: [d for d in v if d["f"] >= self.pron_fecha] for k, v in self.pron.items()}
        ds = futuro.get(self.modelo_pron)
        if ds:
            yield tarjeta(texto(f"{nom}, próximos {len(ds)} días", 16, bold=True),
                          G.Pronostico([(fecha(date.fromisoformat(d["f"]), True), d["tn"], d["tx"], d["pp"]) for d in ds]),
                          texto(f"{centro}. Descargado el {fecha(emit)}. Después del día 7 es solo una tendencia.", 12, G.SUAVE))
        else:
            yield tarjeta(texto(f"{nom} no está en la muestra incluida. Toca Actualizar para bajarlo." if self.pron_muestra
                                else f"{nom} no entregó datos completos para este lugar.", 14))
        c = self.cultivo()
        filas = [texto("Los modelos, lado a lado", 16, bold=True),
                 texto(f"Próximos 7 días. GD con base {fmt(c['tb'], 1)} °C de {c['nombre'].lower()}.", 12, G.SUAVE)]
        celda = lambda *t: caja(*[texto(x, 13, bold=i == 0, halign="left" if i == 0 else "right",
                                        size_hint_x=1.5 if i == 0 else 1) for i, x in enumerate(t)], orient="horizontal")
        filas.append(celda("Modelo", "Lluvia", "Máxima", "Mínima", "GD"))
        corto = False
        for k, v in futuro.items():
            v = v[:7]
            if not v:
                continue
            corto |= len(v) < 7
            filas.append(celda(fuentes.MODELOS[k][0] + (f" ({len(v)} d)" if len(v) < 7 else ""),
                               f"{fmt(sum(d['pp'] for d in v), 1)} mm",
                               f"{fmt(max(d['tx'] for d in v))} °C", f"{fmt(min(d['tn'] for d in v))} °C",
                               fmt(sum(I.gdd_dia(d["h"], c["tb"], c["tu"]) for d in v))))
        if corto:
            filas.append(texto("Entre paréntesis, los modelos que pronostican menos de 7 días: su lluvia y sus GD "
                               "no son comparables con el resto.", 12, G.SUAVE))
        yield tarjeta(*filas)

    def satelite(self):
        m, a = self.m, self.sel
        if not self.es_demo:
            yield tarjeta(texto("NDVI disponible solo en Malalhue", 18, bold=True),
                          texto("Para cualquier otro punto hace falta procesar las imágenes Sentinel-2 en un servicio "
                                "aparte. Queda para la versión 1.", 14))
            return
        ruta = DATA / "ndvi" / f"{a}.png"
        if ruta.exists():
            yield tarjeta(texto(f"NDVI de enero y febrero, {I.nombre(a)}", 16, bold=True),
                          Image(source=str(ruta), size_hint_y=None, height=dp(300), fit_mode="contain"),
                          texto("Cuadro de 6 × 6 km alrededor de Malalhue, píxel de 20 m. "
                                "Verde oscuro: más vigor. Beige: poca cubierta o pradera seca.", 12, G.SUAVE))
        s = {x: [] for x in m.anios}
        for f, v in self.ndvi:
            d = date.fromisoformat(f)
            if I.temporada_de(d) in s:
                s[I.temporada_de(d)].append((I.dia_temporada(d), v))
        ser = [(v, "sel" if x == a else "normal" if x == self.contra else "otra") for x, v in s.items()]
        yield tarjeta(texto("Vigor durante la temporada", 16, bold=True),
                      G.Lineas(ser, "NDVI, mediana de campo abierto", puntos=True, dec=1),
                      texto("Cada punto es una imagen Sentinel-2 despejada. Incluye praderas y cultivos: "
                            "para un huerto hay que dibujar el cuartel.", 12, G.SUAVE))

    def cosecha(self):
        m = self.m
        reg = self.registros.get(self.llave, [])
        ejemplo = not reg and self.es_demo and self.clave == "frambuesa"
        if ejemplo:
            reg = EJEMPLO
            yield tarjeta(texto("Datos de ejemplo", 15, bold=True),
                          texto("Estas cosechas son inventadas para mostrar la pantalla. "
                                "Se reemplazan al guardar tu primer registro.", 13), color=G.hx("#ffe9b8"))
        yield self.fila([self.boton("Precocidad", self.resp == "inicio", lambda: self.elegir("resp", "inicio")),
                         self.boton("Rendimiento", self.resp == "kg", lambda: self.elegir("resp", "kg"))])
        orden = sorted(reg, key=lambda r: r["temporada"])
        if not orden:
            yield tarjeta(texto(f"Aún no hay cosechas de {self.cultivo()['nombre'].lower()} en este lugar.", 15))
        else:
            if self.resp == "kg":
                f, t, u = [r["kg"] for r in orden], "Rendimiento por temporada", " kg/ha"
            else:
                f = [I.dia_temporada(date.fromisoformat(r["inicio"])) for r in orden]
                med = sum(f) / len(f)
                f, t, u = [round(x - med) for x in f], "Primera cosecha, días contra tu promedio", " d"
            yield tarjeta(texto(t, 16, bold=True), G.BarrasTemporada(
                [(I.nombre(r["temporada"]), v, r["temporada"]) for r, v in zip(orden, f)], self.sel, u))
            rs, n = m.contraste(reg, self.resp)
            if rs:
                filas = [texto("Qué clima acompaña el cambio", 16, bold=True)]
                for r, k in rs[:5]:
                    nom = "Fecha de suma térmica" if k == "adelanto" else INFO[k][0]
                    filas.append(caja(caja(texto(nom, 13), texto(f"r = {fmt(r, 2, True)}", 13, bold=True, halign="right",
                                                                size_hint_x=.4), orient="horizontal"),
                                      G.Desvio(r * 3), sep=2))
                filas.append(texto(f"Con {n} registros, solo un |r| sobre {fmt(r_critico(n), 2)} es distinguible del "
                                   "azar, y se prueban 12 indicadores a la vez. Es una pista, no una prueba.", 12, G.SUAVE))
                yield tarjeta(*filas)
            else:
                yield tarjeta(texto("Con tres o más temporadas aparece el contraste con el clima.", 14))
        campos = {}
        for k, h in (("temporada", "Año de inicio (ej. 2025)"), ("inicio", "Primera cosecha (AAAA-MM-DD)"),
                     ("kg", "Rendimiento (kg/ha)")):
            campos[k] = MDTextField(MDTextFieldHintText(text=h), mode="outlined")
        yield tarjeta(texto(f"Agregar cosecha de {self.cultivo()['nombre'].lower()}", 16, bold=True), *campos.values(),
                      *([texto(self.aviso, 13, G.PRIMARIO)] if self.aviso else []),
                      self.fila([self.boton("Guardar cosecha", True, lambda: self.guardar(campos))]))

    def guardar(self, c):
        try:
            t, kg = int(c["temporada"].text), float(c["kg"].text.replace(",", "."))
            f = date.fromisoformat(c["inicio"].text.strip())
            if t not in self.m.completas or I.temporada_de(f) != t or not 0 < kg < 1e6:
                raise ValueError
        except ValueError:
            self.aviso = "Revisa los datos: la fecha debe caer en la temporada (mayo a abril) y ser una de las cinco."
        else:
            self.aviso = ""
            reg = [r for r in self.registros.get(self.llave, []) if r["temporada"] != t]
            self.registros[self.llave] = reg + [{"temporada": t, "inicio": f.isoformat(), "kg": kg}]
            self.escribir("cosechas.json", self.registros)
        self.pintar()
