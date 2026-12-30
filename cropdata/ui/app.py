"""Interfaz KivyMD de CropData."""
import json
import threading
from datetime import date, datetime, timedelta
from pathlib import Path

from kivy.base import ExceptionHandler, ExceptionManager
from kivy.clock import Clock, mainthread
from kivy.core.clipboard import Clipboard
from kivy.core.window import Window
from kivy.metrics import dp
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.floatlayout import FloatLayout
from kivy.uix.image import Image
from kivy.uix.modalview import ModalView
from kivy.uix.relativelayout import RelativeLayout
from kivy.uix.screenmanager import NoTransition
from kivy.uix.scrollview import ScrollView
from kivy_garden.mapview import MapMarker, MapSource, MapView
from kivymd.app import MDApp
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.label import MDIcon, MDLabel
from kivymd.uix.screen import MDScreen
from kivymd.uix.screenmanager import MDScreenManager
from kivymd.uix.textfield import MDTextField, MDTextFieldHintText

from .. import diagnostico, widget, fuentes, indicadores as I
from ..cultivos import CULTIVOS, VARIEDADES, cultivo
from ..modelo import EJEMPLO, INFO, PROM, Modelo, fmt, r_critico
from . import graficos as G
from .clima_mapa import ALFA, CAPAS as CAPAS_CLIMA, ESTILOS, CapaClima, FuenteNoche, Rotulos, Leyenda, LineaTiempo, hora_inicio
from .ventana import OSCURO, Deslizador, GraficoTiempo, TablaHoras, TiraDias

DATA = Path(__file__).resolve().parents[1] / "data"
VARIABLES = {
    "Suma térmica": "gdd", "Temperatura": "tm", "Lluvia": "pp", "DPV": "vpd", "Humedad aire": "hr", "Suelo (est.)": "hs",
}
# variable: (título, unidad, decimales, de dónde sale, indicador asociado)
FICHA = {
    "gdd": ("Suma térmica", "grados día", 0, "cálculo de la app con temperatura horaria de ERA5-Land", None),
    "tm": ("Temperatura media", "°C", 1, "ERA5-Land, modelo de 9 km. No es una estación", "dias_calor"),
    "pp": ("Lluvia", "mm", 0, "ERA5, modelo de 25 km. No es un pluviómetro", "lluvia_cosecha"),
    "vpd": ("Déficit de presión de vapor diurno", "kPa", 1, "cálculo de la app con temperatura y humedad de ERA5-Land", "horas_vpd"),
    "hr": ("Humedad relativa del aire", "%", 0, "ERA5-Land, modelo de 9 km. No es una estación", "horas_botrytis"),
    "hs": ("Humedad de suelo estimada, 7–28 cm", "% del volumen", 0,
           "estimación de ERA5-Land; aquí nadie la mide con sensores", "balance_cosecha"),
}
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
    return caja(*hijos, padding=dp(12), md_bg_color=color, radius=[dp(12)] * 4)


def cifra(s, color):
    """Texto con una marca de color delante."""
    m = MDBoxLayout(md_bg_color=color, radius=[dp(3)] * 4, size_hint=(None, None), size=(dp(11), dp(11)), pos_hint={"center_y": .5})
    return caja(m, texto(s, 14, bold=True, pos_hint={"center_y": .5}), orient="horizontal", sep=6)


class Boton(ButtonBehavior, MDBoxLayout):
    """Botón plano, sin el efecto de onda de KivyMD (cierra la app en GPU Adreno, KivyMD #1900)."""


class Pestana(Boton):
    """Una pestaña de la barra inferior: ícono con píldora y nombre."""

    def __init__(self, nombre, icono, **k):
        super().__init__(orientation="vertical", padding=(0, dp(5), 0, dp(5)), spacing=dp(1), **k)
        self.nombre = nombre
        self.pildora = MDBoxLayout(size_hint=(None, None), size=(dp(50), dp(27)), radius=[dp(13)] * 4,
                                   padding=(dp(13), 0), pos_hint={"center_x": .5})
        self.icono = MDIcon(icon=icono, theme_text_color="Custom", text_color=G.SUAVE, pos_hint={"center_y": .5})
        self.pildora.add_widget(self.icono)
        self.rotulo = MDLabel(text=nombre, halign="center", theme_font_size="Custom", font_size="11sp",
                              theme_text_color="Custom", text_color=G.SUAVE, size_hint_y=None, height=dp(16))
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


class Hoja(ModalView):
    """Panel con contenido libre y botón de cierre."""

    def __init__(self, titulo, hijos, **k):
        super().__init__(size_hint=(.94, .88), background_color=(0, 0, 0, .5), background="", **k)
        self.cuerpo = caja(texto(titulo, 20, bold=True), *hijos, sep=14, padding=(dp(18), dp(18), dp(18), dp(8)))
        sv = ScrollView(do_scroll_x=False)
        sv.add_widget(self.cuerpo)
        cerrar = Boton(md_bg_color=G.BOTON, radius=[dp(12)] * 4, size_hint_y=None, height=dp(46))
        cerrar.add_widget(MDLabel(text="Cerrar", halign="center", bold=True))
        cerrar.bind(on_release=lambda *_: self.dismiss())
        fondo = MDBoxLayout(orientation="vertical", md_bg_color=G.FONDO, radius=[dp(20)] * 4, padding=(0, 0, 0, dp(12)))
        pie = MDBoxLayout(adaptive_height=True, padding=(dp(18), dp(6)))
        pie.add_widget(cerrar)
        fondo.add_widget(sv)
        fondo.add_widget(pie)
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
        Clock.schedule_once(lambda *_: widget.probar(str(self.dir)), 25)  # solo actúa en la prueba del emulador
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
        self.variedad = self.guardado.get("variedad", "")
        self.propias = self.guardado.get("propias", {})  # {cultivo: [{nombre, tb, tu, ref}]}
        # ajustes a mano por cultivo o variedad; las versiones hasta 0.1.3 guardaban solo la base
        self.ajustes = {k: v if isinstance(v, dict) else {"tb": v} for k, v in
                        (self.guardado.get("ajustes") or self.guardado.get("bases") or {}).items()}
        self.ver_prom, self.ver_otras = self.guardado.get("ver", [True, False])
        self.ciclo = self.guardado.get("ciclo", [5, 4])
        I.fijar_ciclo(*self.ciclo)
        self.alcance, self.acum_lluvia = self.guardado.get("alcance", "fecha"), self.guardado.get("acum_lluvia", True)
        self.capa_mapa, self.particulas = self.guardado.get("capa", "vv"), self.guardado.get("particulas", True)
        self.filas_tabla = self.guardado.get("filas", ["t", "st", "pp", "vv", "ra", "dv"])
        self.capas_abiertas = self.guardado.get("capas_abiertas", True)
        self.estilo_p = self.guardado.get("estilo_p", "oscuro")
        # temperatura a la altura del terreno del modelo (como Windy) salvo que el usuario elija la del lugar
        self.altura = self.guardado.get("altura", "modelo") if self.guardado.get("altura_elegida") else "modelo"
        self.detalle, self.grilla, self.hora_mapa, self.intento_grilla = True, None, None, None
        self.panel, self.modo_tabla, self.ver_hora = False, self.guardado.get("modo", "basico"), None
        self.zoom, self.paso, self.intento_pron = (999, None, None), self.guardado.get("paso", 3), None
        self.var, self.resp, self.modelo_pron, self.estilo = "gdd", "inicio", "ecmwf_ifs", "Mapa"
        self.contra, self.aviso, self.estado, self.hallados = PROM, "", "", []
        self.demo = json.loads((DATA / "malalhue.json").read_text(encoding="utf-8"))
        self.ndvi = json.loads((DATA / "ndvi.json").read_text())
        self.estaciones = json.loads((DATA / "estaciones.json").read_text(encoding="utf-8"))
        self.sm = MDScreenManager(transition=NoTransition())
        self.vistas = {"Resumen": self.resumen, "Clima": self.clima, "Pronóstico": self.pintar_pronostico,
                       "NDVI": self.satelite, "Cosecha": self.cosecha}
        self.cont = {}
        for n in self.vistas:
            sc = MDScreen(name=n)
            if n == "Pronóstico":  # ocupa la pantalla completa, sin desplazarse hacia abajo
                self.cont[n] = MDBoxLayout(orientation="vertical")
                sc.add_widget(self.cont[n])
                self.sm.add_widget(sc)
                continue
            sv = ScrollView(do_scroll_x=False, bar_width=dp(3))
            self.cont[n] = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(8),
                                       padding=(dp(8), dp(8), dp(8), dp(14)))
            sv.add_widget(self.cont[n])
            sc.add_widget(sv)
            self.sm.add_widget(sc)
        self.barra = MDBoxLayout(size_hint_y=None, height=dp(56), md_bg_color=G.TINTE)
        for n, ic in (("Resumen", "view-dashboard-outline"), ("Clima", "chart-line"),
                      ("Pronóstico", "weather-partly-rainy"), ("NDVI", "satellite-variant"),
                      ("Cosecha", "fruit-cherries")):
            t = Pestana(n, ic)
            t.bind(on_release=lambda t: self.ir(t.nombre))
            self.barra.add_widget(t)
        self.raiz = raiz = MDBoxLayout(orientation="vertical", md_bg_color=G.CLARO)
        self.cab = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(6),
                               padding=(dp(8), dp(8), dp(8), dp(8)), md_bg_color=G.PRIMARIO)
        for w in (self.cab, self.sm, self.barra):
            raiz.add_widget(w)
        self.crear_mapa()
        self.crear_pronostico()
        self.lugares = self.leer("lugares.json", None)
        if self.lugares is None:  # versiones anteriores no llevaban índice
            self.lugares = [{k: self.demo[k] for k in ("nombre", "detalle", "lat", "lon")}]
            for f in self.dir.glob("lugar_*.json"):
                x = self.leer(f.name, {})
                if x.get("dias") and self.archivo("lugar", x) != self.archivo("lugar", self.demo):
                    self.lugares.append({k: x.get(k, "") for k in ("nombre", "detalle", "lat", "lon")})
        guardado = self.leer(str(self.guardado.get("lugar") or "-"), None)
        self.usar_lugar(guardado if guardado and guardado.get("dias") else self.demo)
        Clock.schedule_once(lambda *_: self.actualizar_clima(), 2)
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
        return f"{self.lugar['lat']:.3f},{self.lugar['lon']:.3f}/{self.clave}" + (f"/{self.variedad}" if self.variedad else "")

    @property
    def es_demo(self):
        return self.lugar["nombre"] == self.demo["nombre"] and self.lugar["lat"] == self.demo["lat"]

    @staticmethod
    def archivo(tipo, p):
        return f"{tipo}_{p['lat']:.3f}_{p['lon']:.3f}.json"

    # --- lugar, cultivo y series -------------------------------------------
    def usar_lugar(self, lugar):
        self.lugar = lugar
        self.punto = {k: lugar.get(k, "") for k in ("nombre", "detalle", "lat", "lon")}
        if not any(self.archivo("lugar", x) == self.archivo("lugar", lugar) for x in self.lugares):
            self.lugares.append(dict(self.punto))
            self.escribir("lugares.json", self.lugares)
        self.pendiente, self.estado, self.ver_hora = False, "", None
        for m, p in ((self.mapa, self.pin), (self.mapa_p, self.pin_p)):
            p.lat, p.lon = lugar["lat"], lugar["lon"]
        self.mapa.center_on(lugar["lat"], lugar["lon"])
        self.centrar_mapa(lugar)
        self.mapa.trigger_update(True)
        self.mapa_p.trigger_update(True)
        self.aviso_pron, self.intento_pron = "", None
        self.poner_pron(self.leer(self.archivo("pron", lugar), None) or
                        (json.loads((DATA / "pronostico.json").read_text()) if self.es_demo else None))
        c = self.cultivo()
        self.m = Modelo(lugar["dias"], c["tb"], c["tu"], c["ref"])
        self.sel, self.contra = self.m.actual, PROM
        self.grilla = None
        self.refrescar_grilla()
        self.guardar_estado()
        self.pintar()

    def poner_pron(self, p):
        p = fuentes.normalizar(p)
        self.pron = p if p and p.get("modelos") else None
        self.pron_dias = fuentes.dias_pronostico(self.pron) if self.pron else {}

    def actualizar_clima(self):
        """Si la copia del lugar quedó atrás, la renueva sin interrumpir."""
        lugar = self.lugar
        ultimo = date.fromisoformat(lugar["dias"][-1]["f"])
        cubre = date.fromisoformat(lugar["dias"][0]["f"]) <= fuentes.inicio_datos(ultimo)  # alcanza para la temporada elegida
        if cubre and (date.today() - ultimo).days <= fuentes.REZAGO + 2:
            return

        def listo(r, e):
            if r and lugar is self.lugar and len(r["dias"]) > 2000:
                nuevo = {**{k: lugar[k] for k in ("nombre", "detalle", "lat", "lon")}, **r}
                self.escribir(self.archivo("lugar", nuevo), nuevo)
                sel, contra = self.sel, self.contra
                self.usar_lugar(nuevo)
                if sel in self.m.anios:
                    self.sel, self.contra = sel, contra if contra in self.m.anios else PROM
                    self.pintar()
        self.en_hilo(lambda: fuentes.clima(lugar["lat"], lugar["lon"]), listo)

    @property
    def llave_cultivo(self):
        return f"{self.clave}/{self.variedad}" if self.variedad else self.clave

    def cultivo(self):
        c = cultivo(self.clave, self.variedad, self.propias.get(self.clave, []), self.ajustes.get(self.llave_cultivo))
        self.variedad = c["variedad"]  # por si la variedad guardada ya no existe
        return c

    @staticmethod
    def rotulo(c):
        return f"{c['especie']} {c['variedad']}".strip()

    def elegir_cultivo(self, k, variedad=""):
        self.clave, self.variedad = k, variedad
        self.recalcular()

    def ajustar(self, campo, d):
        """Cambia a mano la base, el tope o la fecha de cosecha del cultivo o variedad en uso."""
        c, a = self.cultivo(), self.ajustes.setdefault(self.llave_cultivo, {})
        if campo == "ref":
            f = date(2001, *c["ref"]) + timedelta(d)
            a["ref"] = [f.month, f.day]
        elif campo == "tu" and c["tu"] is None:
            a["tu"] = 30.0
        else:
            v = c[campo] + d
            if campo == "tb" and not 0 <= v <= 15 or campo == "tu" and not c["tb"] + 5 <= v <= 45:
                return
            a[campo] = v
        self.recalcular()

    def restablecer(self):
        self.ajustes.pop(self.llave_cultivo, None)
        self.recalcular()

    def recalcular(self):
        c = self.cultivo()
        self.m.fijar_cultivo(c["tb"], c["tu"], c["ref"])
        self.guardar_estado()
        self.pintar()

    def guardar_estado(self):
        self.escribir("estado.json", {
            "cultivo": self.clave, "variedad": self.variedad, "propias": self.propias, "ajustes": self.ajustes,
            "tema": self.tema, "ver": [self.ver_prom, self.ver_otras], "paso": self.paso, "modo": self.modo_tabla, "capa": self.capa_mapa, "particulas": self.particulas,
            "filas": self.filas_tabla, "capas_abiertas": self.capas_abiertas,
            "estilo_p": self.estilo_p, "altura": self.altura, "altura_elegida": True,
            "ciclo": self.ciclo, "alcance": self.alcance, "acum_lluvia": self.acum_lluvia,
            "lugar": self.archivo("lugar", self.lugar)})
        self.avisar_widget()

    def avisar_widget(self, siempre=False):
        """El widget de Android se actualiza si cambió el lugar, el modelo, la altura o el paso (o si llegó pronóstico)."""
        l = getattr(self, "lugar", None)
        if not l:
            return
        k = (round(l["lat"], 4), round(l["lon"], 4), self.modelo_pron, self.altura, self.paso)
        if siempre or k != getattr(self, "_widget", None):
            self._widget = k
            widget.avisar(l, self.modelo_pron, fuentes.MODELOS.get(self.modelo_pron, ("",))[0], self.altura, self.paso)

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
        self.pintar_cabecera()
        if nombre == "Pronóstico":
            self.refrescar_pron()
            self.refrescar_grilla()
        self.capa.animar(nombre == "Pronóstico")
        if self.pintado.get(nombre) != self.cambio:
            self.pintar_vista()

    def elegir(self, attr, valor):
        setattr(self, attr, valor)
        self.pintar()

    def boton(self, s, activo, accion, claro=False, icono=None, **k):
        fondo = (G.FONDO if claro else G.PRIMARIO) if activo else (G.FICHA if claro else G.BOTON)
        tinta = (G.PRIMARIO if claro else G.FONDO) if activo else (G.FONDO if claro else G.TINTA)
        b = Boton(md_bg_color=fondo, radius=[dp(9)] * 4, size_hint_y=None, height=dp(34), padding=(dp(6), 0), **k)
        if icono:
            b.add_widget(MDIcon(icon=icono, theme_text_color="Custom", text_color=tinta, size_hint=(None, None), size=(dp(22), dp(22)), theme_font_size="Custom", font_size="18sp",
                                pos_hint={"center_y": .5}))
        b.add_widget(MDLabel(text=s, halign="center", theme_font_size="Custom", font_size="12.5sp", bold=activo,
                             theme_text_color="Custom", text_color=tinta, shorten=True, shorten_from="right"))
        b.bind(on_release=lambda *_: accion())
        return b

    def boton_icono(self, icono, accion):
        b = Boton(md_bg_color=G.FICHA, radius=[dp(9)] * 4, size_hint=(None, None), size=(dp(36), dp(34)),
                  padding=(dp(8), 0))
        b.add_widget(MDIcon(icon=icono, halign="center", theme_font_size="Custom", font_size="20sp", theme_text_color="Custom", text_color=G.FONDO,
                            pos_hint={"center_y": .5}, size_hint_x=1))
        b.bind(on_release=lambda *_: accion())
        return b

    def fila(self, botones):
        return caja(*botones, orient="horizontal", sep=6)

    def abrir_cultivos(self):
        def elegir(k):
            self.elegir_cultivo(k)
            self.abrir_variedades()
        Selector("Elige el cultivo", [
            (k, v[0], f"Base {fmt(v[1], 1)} °C" + (f", tope {fmt(v[2], 1)} °C" if v[2] else "") +
             f". {len(VARIEDADES.get(k, [])) + len(self.propias.get(k, []))} variedades") for k, v in CULTIVOS.items()],
            self.clave, elegir).open()

    def abrir_variedades(self):
        def detalle(v):
            c = cultivo(self.clave, v, self.propias.get(self.clave, []), self.ajustes.get(f"{self.clave}/{v}" if v else self.clave))
            return (f"Base {fmt(c['tb'], 1)} °C" + (f", tope {fmt(c['tu'], 1)} °C" if c["tu"] else "") +
                    (" (ajustada por ti)" if c["ajustado"] else "") + f". {c['nota']}")
        esp = CULTIVOS[self.clave][0]
        op = [("", f"{esp}, sin variedad", detalle(""))]
        op += [(v[0], v[0], detalle(v[0])) for v in VARIEDADES.get(self.clave, [])]
        op += [(v["nombre"], v["nombre"], detalle(v["nombre"])) for v in self.propias.get(self.clave, [])]
        op.append((None, "Agregar otra variedad", "Con la temperatura base y el tope que tú definas."))
        Selector(f"Variedad de {esp.lower()}", op, self.variedad,
                 lambda v: self.abrir_propia() if v is None else self.elegir_cultivo(self.clave, v)).open()

    def abrir_propia(self):
        c = cultivo(self.clave)
        campos = {k: MDTextField(MDTextFieldHintText(text=h), mode="outlined", text=t) for k, h, t in (
            ("nombre", "Nombre de la variedad", ""), ("tb", "Temperatura base, °C", fmt(c["tb"], 1)),
            ("tu", "Tope, °C (vacío si no usas)", fmt(c["tu"], 1) if c["tu"] else ""),
            ("ref", "Inicio de cosecha (DD-MM)", f"{c['ref'][1]:02d}-{c['ref'][0]:02d}"))}
        aviso = texto("", 13, G.PRIMARIO)
        v = Hoja("Nueva variedad", [*campos.values(), aviso])

        def guardar():
            try:
                n = campos["nombre"].text.strip()
                num = lambda k: float(campos[k].text.replace(",", "."))
                tb, tu = num("tb"), num("tu") if campos["tu"].text.strip() else None
                d, m = map(int, campos["ref"].text.replace("/", "-").split("-"))
                date(2001, m, d)
                usados = [x[0] for x in VARIEDADES.get(self.clave, [])]
                if not n or "/" in n or n in usados or not 0 <= tb <= 15 or tu is not None and not tb + 5 <= tu <= 45:
                    raise ValueError
            except ValueError:
                aviso.text = ("Revisa los datos: un nombre que no esté en la lista, base entre 0 y 15 °C, "
                              "tope al menos 5 °C mayor y fecha como 20-02.")
                return
            l = [x for x in self.propias.get(self.clave, []) if x["nombre"] != n]
            self.propias[self.clave] = l + [{"nombre": n, "tb": tb, "tu": tu, "ref": [m, d]}]
            v.dismiss()
            self.elegir_cultivo(self.clave, n)
        v.cuerpo.add_widget(self.boton("Guardar variedad", True, guardar))
        v.open()

    MESES = "ene feb mar abr may jun jul ago sep oct nov dic".split()

    def texto_ciclo(self):
        a, b = self.ciclo
        return f"{self.MESES[a - 1]}–{self.MESES[b - 1]}"

    def abrir_ciclo(self):
        """Mes de inicio y de término de la temporada."""
        elegido = list(self.ciclo)
        filas = {}

        def linea(i):
            f = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(4))
            for fila in (range(1, 7), range(7, 13)):
                f.add_widget(self.fila([self.boton(self.MESES[m - 1], m == elegido[i], lambda m=m: poner(i, m)) for m in fila]))
            return f

        def poner(i, m):
            elegido[i] = m
            for j in (0, 1):
                filas[j].clear_widgets()
                filas[j].add_widget(linea(j))
            resumen.text = self.describir_ciclo(*elegido)

        for j in (0, 1):
            filas[j] = MDBoxLayout(adaptive_height=True)
            filas[j].add_widget(linea(j))
        resumen = texto(self.describir_ciclo(*elegido), 13, G.SUAVE)
        h = Hoja("Temporada", [texto("Empieza en", 14, bold=True), filas[0], texto("Termina en", 14, bold=True), filas[1], resumen,
                               texto("Los indicadores por etapa (horas frío may–ago, cosecha dic–mar) usan solo los meses que "
                                     "queden dentro de la temporada.", 12, G.SUAVE)])

        def aplicar():
            h.dismiss()
            self.elegir_ciclo(*elegido)
        h.cuerpo.add_widget(self.boton("Usar esta temporada", True, aplicar))
        h.open()

    def describir_ciclo(self, a, b):
        meses = (b - a) % 12 + 1
        return (f"De {self.MESES[a - 1]} a {self.MESES[b - 1]}: {meses} meses. "
                + ("Cruza el año: se nombra como 2025-26." if (b - a) % 12 + a > 12 else "Dentro de un año: se nombra como 2025."))

    def elegir_ciclo(self, a, b):
        self.ciclo = [a, b]
        I.fijar_ciclo(a, b)
        self.zoom = (999, None, None)
        self.usar_lugar(self.lugar)
        self.actualizar_clima()  # si la temporada empieza antes, faltan meses de datos

    def abrir_temporada(self):
        op = [(a, I.nombre(a), "en curso" if self.m.en_curso(a) else "") for a in reversed(self.m.anios)]
        Selector("Temporada principal", op, self.sel, self.elegir_serie).open()

    def abrir_contra(self):
        op = [(PROM, f"Solo el {self.m.nombre(PROM)}", f"{I.nombre(self.m.completas[0])} a {I.nombre(self.m.completas[-1])}")]
        op += [(a, I.nombre(a), "en curso" if self.m.en_curso(a) else "") for a in reversed(self.m.anios) if a != self.sel]
        Selector(f"Comparar {I.nombre(self.sel)} con", op, self.contra, lambda v: self.elegir("contra", v)).open()

    def abrir_modelos(self):
        op = [(k, n, d if self.pron and k in self.pron["modelos"] else f"{d}. No entregó datos para este lugar.")
              for k, (n, d) in fuentes.MODELOS.items()]
        op.append(("meteoblue", "meteoblue", "Servicio propietario: requiere una clave propia. Aún no conectado."))
        Selector("Modelo de pronóstico", op, self.modelo_pron,
                 lambda v: v != "meteoblue" and self.elegir("modelo_pron", v)).open()

    def abrir_origen(self):
        l = self.lugar
        ce = l.get("celda") or [round(l["lat"], 1), round(l["lon"], 1)]
        km = fuentes.distancia(l["lat"], l["lon"], *ce)
        p = lambda t, s: caja(texto(t, 15, bold=True), texto(s, 13), sep=2)
        cuerpo = [
            texto("Ninguna cifra de temporadas viene de una estación en este lugar.", 16, bold=True),
            texto("Vienen de ERA5 y ERA5-Land, el reanálisis del centro europeo ECMWF (programa Copernicus). Combina "
                  "satélites, estaciones y un modelo físico para reconstruir el tiempo de cada hora en cuadros de varios "
                  "kilómetros. Se usa mucho en ciencia, pero no reemplaza a una estación en el huerto.", 13),
            p("Temperatura y humedad del aire", f"ERA5-Land, cuadros de unos 9 km. El usado aquí está centrado cerca de "
              f"{fmt(ce[0], 2)}, {fmt(ce[1], 2)}, a {fmt(km)} km de tu punto. Se corrige a la altitud del punto ({fmt(l['alt'])} m)."),
            p("Lluvia, radiación y viento", "ERA5, cuadros de unos 25 km. La lluvia de tu predio puede ser bastante distinta, "
              "sobre todo cerca de cerros."),
            p("Humedad de suelo", "No la mide ningún sensor. Es lo que calcula ERA5-Land para un suelo genérico entre 7 y 28 cm, "
              "sin riego. Sirve para comparar temporadas entre sí, no para decidir cuánto regar."),
            p("DPV, evapotranspiración, horas frío y suma térmica", "Las calcula la app con esas variables. "
              "La evapotranspiración usa Penman-Monteith FAO-56."),
            p("Pronóstico", "Modelos de cada servicio meteorológico, vía Open-Meteo. Se ve el modelo y la hora de descarga."),
            texto("Qué tan bien acierta cerca de aquí", 16, bold=True)]
        cer = fuentes.estaciones_cercanas(self.estaciones["estaciones"], l["lat"], l["lon"])
        dif = lambda v: f"{fmt(abs(v), 1)} °C {'más' if v > 0 else 'menos'}"
        for km, e in cer:
            cuerpo.append(p(f"Estación {e['nombre']}, a {fmt(km)} km",
                            f"El modelo da máximas {dif(e['tmax']['sesgo'])} y mínimas {dif(e['tmin']['sesgo'])} que lo medido, en "
                            f"promedio. Error típico de un día: {fmt(e['tmax']['error'], 1)} °C en la máxima y "
                            f"{fmt(e['tmin']['error'], 1)} °C en la mínima. Comparación de {e['tmax']['n']} máximas y "
                            f"{e['tmin']['n']} mínimas desde 2021, hasta el {fecha(date.fromisoformat(e['hasta']))} {e['hasta'][:4]}."))
        if cer:
            alta = sum(e["tmax"]["sesgo"] for _, e in cer) < 0
            cuerpo.append(texto(("Por eso los días de calor y las heladas de la app tienden a quedar cortos. " if alta else "") +
                                "Comparar una temporada con otra es más confiable que el valor exacto de un día.", 13, bold=True))
        else:
            cuerpo.append(texto("No tengo una estación chilena a menos de 250 km para comprobarlo.", 13))
        cuerpo.append(texto("Mediciones: red GHCN-Daily de NOAA (aeropuertos). La lluvia no se compara, porque en Chile esa red "
                            "llega incompleta.", 12, G.SUAVE))
        Hoja("De dónde salen los datos", cuerpo).open()

    def abrir_temas(self):
        Selector("Color de la app", [(k, n, "") for k, (n, *_) in G.TEMAS.items()], self.tema, self.elegir_tema,
                 {k: G.hx(c) for k, (_, c, *_) in G.TEMAS.items()}).open()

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
        propia = self.sm.current == "Pronóstico"  # esa pantalla trae su propia barra de búsqueda
        if propia and self.cab.parent:
            self.raiz.remove_widget(self.cab)
        elif not propia and not self.cab.parent:
            self.raiz.add_widget(self.cab, index=len(self.raiz.children))
        self.cab.clear_widgets()
        c = self.cultivo()
        self.cab.add_widget(self.fila([
            self.boton(self.lugar["nombre"], True, self.abrir_mapa, True, "map-marker"),
            self.boton(self.rotulo(c), True, self.abrir_cultivos, True, "fruit-cherries"),
            self.boton_icono("information-outline", self.abrir_origen),
            self.boton_icono("palette-outline", self.abrir_temas)]))
        b = "promedio" if self.contra == PROM else I.nombre(self.contra)
        contra = texto("contra", 12.5, G.FONDO, halign="center", size_hint_x=.42, pos_hint={"center_y": .5})
        self.cab.add_widget(self.fila([
            self.boton_serie(I.nombre(self.sel), G.SERIE_A, self.abrir_temporada), contra,
            self.boton_serie(b, G.NORMAL if self.contra == PROM else G.SERIE_B, self.abrir_contra)]))

    def boton_serie(self, s, color, accion):
        """Selector de temporada con su color del gráfico."""
        b = Boton(md_bg_color=G.FONDO, radius=[dp(9)] * 4, size_hint_y=None, height=dp(34), padding=(dp(10), 0), spacing=dp(8))
        b.add_widget(MDBoxLayout(md_bg_color=color, radius=[dp(3)] * 4, size_hint=(None, None), size=(dp(12), dp(12)),
                                 pos_hint={"center_y": .5}))
        b.add_widget(texto(s, 13.5, bold=True, pos_hint={"center_y": .5}))
        b.add_widget(MDIcon(icon="chevron-down", theme_text_color="Custom", text_color=G.SUAVE, size_hint=(None, None),
                            size=(dp(20), dp(20)), theme_font_size="Custom", font_size="18sp", pos_hint={"center_y": .5}))
        b.bind(on_release=lambda *_: accion())
        return b

    def chip_ciclo(self):
        return self.fila([self.boton(f"Temporada {self.texto_ciclo()}", False, self.abrir_ciclo, icono="calendar-range"),
                          self.boton("A la fecha" if self.alcance == "fecha" else "Completa", self.alcance == "fecha",
                                     lambda: self.elegir_alcance(), icono="calendar-today", size_hint_x=.62)])

    def elegir_alcance(self):
        self.alcance = "completa" if self.alcance == "fecha" else "fecha"
        self.guardar_estado()
        self.pintar()

    def pestanas(self, opciones, actual, accion):
        """Fila de textos que se desliza de lado; la activa va subrayada."""
        f = MDBoxLayout(adaptive_width=True, size_hint_y=None, height=dp(34), spacing=dp(4))
        for v, t in opciones:
            b = Boton(orientation="vertical", size_hint=(None, None), height=dp(34), padding=(dp(9), 0), adaptive_width=True)
            l = MDLabel(text=t, adaptive_width=True, bold=v == actual, theme_font_size="Custom", font_size="13.5sp",
                        theme_text_color="Custom", text_color=G.PRIMARIO if v == actual else G.SUAVE)
            b.add_widget(l)
            b.add_widget(MDBoxLayout(size_hint_y=None, height=dp(2.5), md_bg_color=G.PRIMARIO if v == actual else (0, 0, 0, 0)))
            b.bind(on_release=lambda _, v=v: accion(v))
            f.add_widget(b)
        sv = Deslizador(do_scroll_y=False, size_hint_y=None, height=dp(34), bar_width=0, scroll_timeout=10 ** 6, scroll_distance=dp(8))
        sv.add_widget(f)
        return sv

    def pintar_vista(self):
        n = self.sm.current
        self.pintado[n] = self.cambio
        if n == "Pronóstico":
            return self.pintar_pronostico()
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
        self.estilo = n  # estilo del mapa de lugares (self.capa es la capa del tiempo)
        serv, clave = CAPAS[n]
        self.mapa.map_source = MapSource(url=ESRI % serv, cache_key="esri_" + clave, image_ext="jpg", max_zoom=17,
                                         cache_dir=str(self.dir / "mapas"),
                                         attribution="Mapas © Esri y colaboradores")
        self.pintar_mapa()

    def abrir_mapa(self):
        self.estado, self.hallados = "", []
        self.punto = {k: self.lugar.get(k, "") for k in ("nombre", "detalle", "lat", "lon")}
        self.pendiente = False
        self.pintar_mapa()
        self.mv.open()

    def pintar_mapa(self):
        self.arriba.clear_widgets()
        self.arriba.add_widget(self.fila([
            self.boton("Volver", False, self.mv.dismiss, icono="arrow-left"),
            *[self.boton(c, c == self.estilo, lambda c=c: self.poner_capa(c)) for c in CAPAS]]))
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
        if hasattr(self, "pildora"):
            self.pintar_pildora()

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
        n = self.archivo("lugar", p)
        self.estado = "Descargando cinco temporadas de clima…"
        self.pintar_mapa()

        def listo(r, e):
            if e:
                viejo = self.leer(n, None)  # sin señal: usa la última copia de este punto
                if not viejo and (p["nombre"], p["lat"]) == (self.demo["nombre"], self.demo["lat"]):
                    viejo = self.demo
                if not viejo:
                    self.estado = e
                    return self.pintar_mapa()
                r = viejo
            else:
                r = {**p, **r}
                self.escribir(n, r)
            self.mv.dismiss()
            self.usar_lugar(r)
            self.refrescar_pron()
        self.en_hilo(lambda: fuentes.clima(p["lat"], p["lon"]), listo)

    def refrescar_pron(self):
        """Baja el pronóstico si no hay o tiene más de 3 horas, sin insistir más de una vez cada 10 minutos."""
        ya = datetime.now()
        if self.pron and self.pron.get("altura", "lugar") == self.altura and \
                fuentes.hora_local({"desfase": 0}) - datetime.fromisoformat(self.pron["emitido"]) < timedelta(hours=3):
            return
        if self.intento_pron and ya - self.intento_pron < timedelta(minutes=10):
            return
        self.actualizar_pron()

    def actualizar_pron(self):
        lugar = self.lugar
        self.intento_pron = datetime.now()
        self.aviso_pron = "Actualizando pronóstico…"
        self.pintar_pildora()

        def listo(r, e):
            if lugar is not self.lugar:
                return
            self.aviso_pron = e or ""
            if r and r["modelos"]:
                self.escribir(self.archivo("pron", lugar), r)
                self.poner_pron(r)
                self.avisar_widget(True)
            self.pintar()
        alt = self.altura
        self.en_hilo(lambda: fuentes.pronostico(lugar["lat"], lugar["lon"], alt), listo)

    aviso_pron = ""

    # --- pantallas -------------------------------------------------------------
    def frase(self, a, contra):
        d, meta = self.m.adelanto(a, contra)
        if d is None or (not meta and not self.m.en_curso(a)):
            return "No alcanza la suma de cosecha"
        return "A la par" if d == 0 else f"{abs(d)} días {'antes' if d < 0 else 'después'}"

    def gd_al_dia(self, s, n):
        """Grados día acumulados en los primeros n días de la serie."""
        v = [x for i, x in self.m.ac[s] if i < n]
        return v[-1] if v else 0.0

    def tarjeta_dato(self, nombre, unidad, va, vb, dec=0):
        """Cuadro con el valor de la temporada A, el de B y la diferencia."""
        d = va - vb
        pct = f" ({fmt(100 * d / vb, 0, True)} %)" if vb and abs(vb) > 1e-6 and unidad != "°C" else ""
        flecha = "arrow-up-bold" if d > 0 else "arrow-down-bold" if d < 0 else "equal"
        b = MDBoxLayout(orientation="vertical", adaptive_height=True, padding=dp(10), spacing=dp(1), radius=[dp(10)] * 4, md_bg_color=G.CLARO)
        b.add_widget(texto(nombre, 12, G.SUAVE))
        b.add_widget(caja(texto(f"{fmt(va, dec)}", 24, G.SERIE_A, bold=True, adaptive_width=True),
                          texto(unidad, 12, G.SUAVE, adaptive_width=True, pos_hint={"y": .12}), orient="horizontal", sep=4))
        b.add_widget(texto(f"contra {fmt(vb, dec)} {unidad}", 12, G.SERIE_B if self.contra != PROM else G.NORMAL))
        b.add_widget(caja(MDIcon(icon=flecha, theme_text_color="Custom", text_color=G.TINTA, theme_font_size="Custom", font_size="14sp",
                                 size_hint=(None, None), size=(dp(16), dp(16)), pos_hint={"center_y": .5}),
                          texto(f"{fmt(d, dec, True)} {unidad}{pct}", 12.5, bold=True, pos_hint={"center_y": .5}), orient="horizontal", sep=2))
        return b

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
        yield self.chip_ciclo()
        # 1. cosecha de la temporada en curso
        hoy = m.hoy()
        dia_hoy = I.fecha_de(m.actual, hoy - 1)
        p = m.proyectar(self.pron_dias.get(self.modelo_pron, []))
        if m.meta() is None:
            yield tarjeta(texto("Fecha de cosecha", 13, G.SUAVE),
                          texto(f"La fecha de cosecha de {self.rotulo(c)} ({fecha(date(2001, *c['ref']))}) queda fuera de la temporada "
                                f"{self.texto_ciclo()}. Cámbiala en Clima o amplía la temporada.", 14), color=G.TINTE)
        elif p:
            f, origen = p
            d, _ = m.adelanto(m.actual)
            como = {"observado": "Se alcanzó el", "pronóstico": "Se alcanzaría, con el pronóstico, el",
                    "promedio": "Se alcanzaría, al ritmo promedio, el"}[origen]
            rel = "a la par del promedio" if not d else f"{abs(d)} días {'antes' if d < 0 else 'después'} que el promedio"
            yield tarjeta(texto(f"Suma de cosecha de {self.rotulo(c).lower()}, temporada {I.nombre(m.actual)}", 13, G.SUAVE),
                          texto(f"{como} {fecha(f)}", 22, bold=True), texto(rel.capitalize(), 16, G.SERIE_A, bold=True),
                          texto(f"{fmt(m.meta())} grados día: lo que el {m.nombre(PROM)} junta al "
                                f"{fecha(date(2001, *c['ref']))}, inicio de cosecha de referencia.", 12, G.SUAVE), color=G.TINTE)
        # 2. a la fecha
        n = hoy if self.alcance == "fecha" or m.en_curso(a) or b != PROM and m.en_curso(b) else m.L
        cuando = f"al {fecha(dia_hoy)}, día {n} de la temporada" if n < m.L else "temporada completa"
        datos = [("Lluvia", "mm", m.a_la_fecha(a, "pp", n), m.a_la_fecha(b, "pp", n), 0),
                 ("Suma térmica", "GD", self.gd_al_dia(a, n), self.gd_al_dia(b, n), 0),
                 ("Horas frío acumuladas", "h", m.a_la_fecha(a, "hf", n), m.a_la_fecha(b, "hf", n), 0),
                 ("Evapotranspiración", "mm", m.a_la_fecha(a, "et0", n), m.a_la_fecha(b, "et0", n), 0)]
        cuadros = [self.tarjeta_dato(*x) for x in datos]
        yield tarjeta(texto(f"{I.nombre(a)} contra {m.nombre(b)}", 16, bold=True),
                      texto(f"Acumulado desde el 1 de {self.MESES[I.MES_INICIO - 1]}, {cuando}.", 12, G.SUAVE),
                      caja(*cuadros[:2], orient="horizontal", sep=8), caja(*cuadros[2:], orient="horizontal", sep=8))
        # 3. todos los indicadores, en una tabla compacta
        celda = lambda *t, neg=False: caja(*[texto(x, 12.5, (G.SERIE_A, G.SERIE_B if b != PROM else G.NORMAL)[i - 1] if i in (1, 2)
                                                   else G.TINTA, bold=neg or i == 1, halign="left" if i == 0 else "right",
                                                   size_hint_x=2.2 if i == 0 else 1) for i, x in enumerate(t)], orient="horizontal")
        filas = [celda("Indicador", I.nombre(a), "Prom." if b == PROM else I.nombre(b), "Dif.", neg=True)]
        for k, v, ref, z in m.comparar(a, b, n):
            nom, u, d = INFO[k]
            dec = 1 if abs(ref) < 10 and d == 0 and ref != int(ref) else d
            filas.append(celda(f"{nom}, {u}", fmt(v, d), fmt(ref, dec), fmt(v - ref, dec, True)))
        yield tarjeta(texto("Todos los indicadores", 16, bold=True),
                      texto(f"{cuando.capitalize()}. Por etapa: receso may–ago, brotación y flor sep–nov, cosecha dic–mar.", 12, G.SUAVE),
                      *filas,
                      texto("Datos de un modelo del centro europeo, no de una estación en tu predio.", 12, G.SUAVE),
                      self.fila([self.boton("Ver origen y qué tan bien acierta", False, self.abrir_origen, icono="information-outline")]))

    def leyenda(self, prom=False):
        """Nombre y color de las dos temporadas."""
        l = [cifra(I.nombre(self.sel), G.SERIE_A)]
        if self.contra != PROM:
            l.append(cifra(I.nombre(self.contra), G.SERIE_B))
        return caja(*l, *([cifra("Promedio", G.NORMAL)] if prom else []), orient="horizontal", sep=4)

    def alternar(self, attr):
        setattr(self, attr, not getattr(self, attr))
        self.guardar_estado()
        self.pintar()

    def clima(self):
        m, a, b, var = self.m, self.sel, self.contra, self.var
        yield self.chip_ciclo()
        yield self.pestanas([(v, n) for n, v in VARIABLES.items()], var, lambda v: self.elegir("var", v))
        titulo, unidad, dec, origen, ind = FICHA[var]
        if var == "gdd":
            unidad = f"grados día desde el 1 de {self.MESES[I.MES_INICIO - 1] if m.ini_gdd == 0 else 'ago'}"
        c = self.cultivo()
        acum = var == "pp" and self.acum_lluvia
        puntos = (lambda x: m.acumulada(x, "pp")) if acum else (lambda x: m.diaria(x, var))
        corto = lambda x: "Prom." if x == PROM else I.nombre(x)[2:] if I.cruza_anio() else I.nombre(x)
        serie = lambda x, e: {"nombre": corto(x), "estilo": e, "puntos": puntos(x)}
        ser = [serie(x, "otra") for x in m.anios if x not in (a, b)] if self.ver_otras else []
        ser += [serie(PROM, "prom")] if self.ver_prom else []
        ser += [serie(b, "b")] if b != PROM else []
        ser.append(serie(a, "a"))
        orden = {"a": 0, "b": 1, "prom": 2, "otra": 3}
        ser.sort(key=lambda s: orden[s["estilo"]])
        rango = (m.ini_gdd, m.L) if var == "gdd" else (0, m.L)
        dias, centro, marca = self.zoom
        if acum:
            titulo, unidad = f"Lluvia acumulada desde el 1 de {self.MESES[I.MES_INICIO - 1]}", "mm"
        g = GraficoTiempo(ser, unidad, "acumulado" if acum else {"gdd": "acumulado", "pp": "suma"}.get(var, "media"), rango,
                          meta=m.meta() if var == "gdd" else None, dec=dec, dias=dias, centro=centro, marca=marca,
                          avisar=lambda *z: setattr(self, "zoom", z))
        acercar = lambda d: g.zoom(d)
        yield tarjeta(texto(titulo + (f" de {self.rotulo(c).lower()}" if var == "gdd" and not c["variedad"] else
                                      f", {self.rotulo(c)}" if var == "gdd" else ""), 16, bold=True),
                      g,
                      self.fila([self.boton(t, False, f) for t, f in (
                          ("Todo", lambda: acercar(m.L)), ("Mes", lambda: acercar(31)), ("Semana", lambda: acercar(8)),
                          ("−", lambda: acercar(g.dias * 1.6)), ("+", lambda: acercar(g.dias / 1.6)))]),
                      self.fila([self.boton("Promedio", self.ver_prom, lambda: self.alternar("ver_prom")),
                                 self.boton("Otras temporadas", self.ver_otras, lambda: self.alternar("ver_otras"))] +
                                ([self.boton("Acumulada", self.acum_lluvia, lambda: self.alternar("acum_lluvia"))] if var == "pp" else [])),
                      texto(f"Desliza el gráfico hacia los lados y toca un día para ver sus valores. Fuente: {origen}.", 12, G.SUAVE))
        barras = lambda f: [(I.nombre(x), f(x), x) for x in m.anios]
        if var == "gdd":
            def dif(x):
                d, meta = m.adelanto(x)
                return d if meta or m.en_curso(x) else None
            yield tarjeta(texto("Adelanto o atraso contra el promedio", 16, bold=True),
                          texto(f"Días en llegar a la suma que el promedio junta al {fecha(date(2001, *c['ref']))}. "
                                "Negativo: más precoz.", 12, G.SUAVE),
                          G.BarrasTemporada(barras(dif), a, None if b == PROM else b, " d"))
            linea = lambda t, k, d1, d2, r1, r2: caja(
                texto(t, 14, bold=True, pos_hint={"center_y": .5}), self.boton(r1, False, lambda: self.ajustar(k, d1), size_hint_x=.32),
                self.boton(r2, False, lambda: self.ajustar(k, d2), size_hint_x=.32), orient="horizontal", sep=6)
            tb, tu, ref = c["publicado"]
            yield tarjeta(texto(f"Umbrales de {self.rotulo(c)}", 16, bold=True),
                          self.fila([self.boton("Cambiar variedad", False, self.abrir_variedades)]),
                          linea(f"Base {fmt(c['tb'], 1)} °C", "tb", -.5, .5, "− 0,5", "+ 0,5"),
                          linea(f"Tope {fmt(c['tu'], 1)} °C" if c["tu"] else "Sin tope", "tu", -1, 1, "− 1", "+ 1"),
                          linea(f"Cosecha {fecha(date(2001, *c['ref']))}", "ref", -5, 5, "− 5 d", "+ 5 d"),
                          *([self.fila([self.boton("Volver a lo publicado", True, self.restablecer)])] if c["ajustado"] else []),
                          texto(f"Valores de partida: base {fmt(tb, 1)} °C, {f'tope {fmt(tu, 1)} °C' if tu else 'sin tope'}. "
                                f"{c['fuente']}. {c['nota']} La fecha de cosecha es una aproximación.", 12, G.SUAVE))
        else:
            yield self.tarjeta_barras(ind, barras)

    def tarjeta_barras(self, k, barras):
        m, (n, u, d) = self.m, INFO[k]
        ref = m.indicadores(PROM)[k]
        nota = f"{m.nombre(PROM).capitalize()}: {fmt(ref, 1 if abs(ref) < 10 else d)} {u}."
        if m.en_curso(m.actual):
            nota += f" {I.nombre(m.actual)} va en curso."
        return tarjeta(texto(n, 16, bold=True), G.BarrasTemporada(
            barras(lambda x: m.indicadores(x)[k]), self.sel, None if self.contra == PROM else self.contra, " " + u),
            texto(nota, 12, G.SUAVE))

    def crear_pronostico(self):
        """Partes fijas de la pantalla: buscador y mapa. Lo de abajo se rehace al cambiar algo."""
        ic = lambda n, f, t=24: self._icono_plano(n, f, t)
        self.busca = Boton(spacing=dp(8))
        self.busca_txt = texto("", 21, G.FONDO, pos_hint={"center_y": .5})
        self.busca_txt.shorten, self.busca_txt.shorten_from = True, "right"
        self.busca.add_widget(ic("magnify", None))
        self.busca.add_widget(self.busca_txt)
        self.busca.bind(on_release=lambda *_: self.abrir_mapa())
        arriba = MDBoxLayout(size_hint_y=None, height=dp(48), md_bg_color=OSCURO, padding=(dp(12), 0), spacing=dp(6))
        arriba.add_widget(self.busca)
        arriba.add_widget(ic("fruit-cherries", self.abrir_cultivos))
        arriba.add_widget(ic("crosshairs-gps", lambda: self.centrar_mapa(self.lugar)))
        arriba.add_widget(ic("heart-outline", self.abrir_guardados))
        self.mapa_p = Mapa(self.marcar_en_pronostico, lat=self.demo["lat"], lon=self.demo["lon"], zoom=10,
                           cache_dir=str(self.dir / "mapas"), size_hint=(1, 1))
        self.mapa_p.map_source = FuenteNoche(self.estilo_p, cache_dir=str(self.dir / "mapas"))
        self.mapa_p.background_color = (.16, .16, .17, 1)
        self.capa = CapaClima(self.mapa_p)
        self.mapa_p.add_layer(self.capa)
        self.rotulos = Rotulos(self.mapa_p, str(self.dir / "mapas"))  # nombres nítidos encima de los colores
        self.mapa_p.add_layer(self.rotulos)
        self.rotulos.usar(ESTILOS[self.estilo_p][2])
        self.pin_p = MapMarker(lat=self.demo["lat"], lon=self.demo["lon"])
        self.mapa_p.add_marker(self.pin_p)
        self.capas_btn = MDBoxLayout(orientation="vertical", size_hint=(None, None), width=dp(52), adaptive_height=True,
                                     spacing=dp(6), pos_hint={"top": .97})
        # pestaña en la orilla: despliega o esconde el menú de capas hacia la derecha
        self.pestana_capas = Boton(size_hint=(None, None), size=(dp(22), dp(52)), radius=[dp(8), 0, 0, dp(8)],
                                   md_bg_color=(.12, .12, .13, .82), padding=0)
        self.pestana_capas.bind(on_release=lambda *_: self.alternar_capas())
        self.capas_btn.bind(x=lambda *_: self._mover_pestana(), top=lambda *_: self._mover_pestana())
        self.ley_mapa = Leyenda(pos_hint={"center_x": .5, "y": .015})
        self.linea = None
        self.cerrar_det = Boton(size_hint=(None, None), size=(dp(34), dp(34)), radius=[dp(17)] * 4, md_bg_color=G.hx("#c62828"),
                                padding=(dp(5), 0), pos_hint={"right": .98, "y": .02})
        self.cerrar_det.add_widget(self._icono_plano("close", None, 22))
        self.cerrar_det.bind(on_release=lambda *_: self.mostrar_detalle(False))
        self.insignia = Boton(orientation="vertical", size_hint=(None, None), size=(dp(54), dp(46)),
                              pos_hint={"x": .03, "y": .06})
        self.insignia.bind(on_release=lambda *_: self.mostrar_detalle(True))
        self.pildora = Boton(size_hint=(None, None), size=(dp(210), dp(34)), radius=[dp(17)] * 4, pos_hint={"center_x": .55, "y": .07})
        self.pildora_txt = MDLabel(text="", halign="center", bold=True, theme_font_size="Custom", font_size="13sp",
                                   theme_text_color="Custom", text_color=G.FONDO)
        self.pildora.add_widget(self.pildora_txt)
        self.pildora.bind(on_release=lambda *_: (self.analizar(), setattr(self, "detalle", True)) if self.pendiente else None)
        self.pendiente = False
        self.zona_mapa = RelativeLayout()  # MapView solo dibuja bien si su origen es (0, 0)
        self.mapa_p.bind(size=lambda m, _: Clock.schedule_once(lambda *_: (m.center_on(*self.centro_mapa), m.trigger_update(True)), 0))
        self.zona_mapa.bind(width=lambda *_: self._ubicar_capas(False))
        credito = MDLabel(text="Mapas © Esri. Pronóstico: Open-Meteo", theme_font_size="Custom", font_size="9sp", theme_text_color="Custom",
                          text_color=(1, 1, 1, .7), adaptive_size=True, pos_hint={"x": .02, "top": .99})
        for w in (self.mapa_p, self.capa.encima, self.capas_btn, self.pestana_capas, self.insignia, credito):
            self.zona_mapa.add_widget(w)
        self.pron_abajo = MDBoxLayout(orientation="vertical", adaptive_height=True)
        for w in (arriba, self.zona_mapa, self.pron_abajo):
            self.cont["Pronóstico"].add_widget(w)

    def _icono_plano(self, n, f, t=24, color=None):
        i = MDIcon(icon=n, theme_text_color="Custom", text_color=color or G.FONDO, theme_font_size="Custom", font_size=f"{t}sp",
                   size_hint=(None, None), size=(dp(t + 4), dp(t + 4)), pos_hint={"center_y": .5})
        if not f:
            return i
        b = Boton(size_hint=(None, 1), width=dp(t + 14), padding=(dp(5), 0))
        b.add_widget(i)
        b.bind(on_release=lambda *_: f())
        return b

    def centrar_mapa(self, l):
        self.centro_mapa = l["lat"], l["lon"]
        self.mapa_p.center_on(*self.centro_mapa)
        self.mapa_p.trigger_update(True)

    def marcar_en_pronostico(self, lat, lon):
        self.pendiente = True
        self.centro_mapa = lat, lon
        self.marcar(lat, lon)
        self.pin_p.lat, self.pin_p.lon = lat, lon
        self.mapa_p.trigger_update(True)
        self.pintar_pildora()

    def pintar_pildora(self):
        t = self.estado or ("Ver pronóstico aquí" if self.pendiente else self.aviso_pron)
        self.pildora_txt.text = t
        self.pildora.md_bg_color = G.PRIMARIO
        self.pildora.width = min(dp(330), dp(40 + 7.4 * len(t)))
        self.mapa_p.paneles = [self.insignia, self.capas_btn, self.pestana_capas, self.ley_mapa, self.cerrar_det] + ([self.pildora] if t else []) + \
            ([self.linea] if self.linea else [])
        if self.pildora.parent:
            self.zona_mapa.remove_widget(self.pildora)
        if t:
            self.zona_mapa.add_widget(self.pildora)

    def abrir_guardados(self):
        op = [(self.archivo("lugar", l), l["nombre"], f"{l.get('detalle', '')}  {fmt(l['lat'], 3)}, {fmt(l['lon'], 3)}".strip())
              for l in self.lugares]

        def elegir(n):
            l = self.leer(n, None) or (self.demo if n == self.archivo("lugar", self.demo) else None)
            if l:
                self.usar_lugar(l)
                self.refrescar_pron()
                self.actualizar_clima()
        Selector("Lugares guardados", op, self.archivo("lugar", self.lugar), elegir).open()

    def pintar_pronostico(self):
        """Tira de días, tabla por horas y barra de opciones."""
        l, z = self.lugar, self.pron_abajo
        self.busca_txt.text = l["nombre"]
        z.clear_widgets()
        self.pintar_mapa_clima()
        self.pintar_pildora()
        if not self.detalle:
            return
        horas = fuentes.horas_pronostico(self.pron, self.modelo_pron, l["lat"], l["lon"], self.paso) if self.pron else []
        self.pintar_insignia()
        if horas:
            c, ahora = self.cultivo(), fuentes.hora_local(self.pron)
            notas, mods = {}, {}
            if self.modo_tabla == "agro":
                notas = {date.fromisoformat(d["f"]): f"+{fmt(I.gdd_dia(d['h'], c['tb'], c['tu']), 1)} GD {self.rotulo(c).lower()}"
                         for d in self.pron_dias.get(self.modelo_pron, [])}
            elif self.modo_tabla == "comparar":
                mods = {fuentes.MODELOS[k][0]: {h["hora"]: (h["t"], h["pp"]) for h in
                                                fuentes.horas_pronostico(self.pron, k, l["lat"], l["lon"], self.paso)}
                        for k in self.pron["modelos"]}
            tira = TiraDias(horas, lambda d: tabla.ir_a(datetime(d.year, d.month, d.day)))

            def seguir():
                tira.seguir(*tabla.tramo())
                self.ver_hora = tabla.primera()
            ini = self.ver_hora if self.ver_hora and self.ver_hora >= horas[0]["hora"] else horas[0]["hora"]
            tabla = TablaHoras(horas, ahora, self.paso, self.modo_tabla, mods, notas, seguir, ini, self.filas_tabla)
            z.add_widget(tira)
            z.add_widget(tabla)
        else:
            t = ("Este modelo no tiene datos vigentes para este lugar. Elige otra fuente." if self.pron
                 else "Aún no hay pronóstico para este lugar. Toca actualizar.")
            z.add_widget(caja(texto(t, 14, halign="center"), padding=dp(20), md_bg_color=G.FONDO))
        z.add_widget(self.barra_opciones())
        if self.panel:
            z.add_widget(self.panel_opciones())

    # --- mapa del tiempo -----------------------------------------------------
    def poner_grilla(self, g):
        self.grilla = g if g and g.get("horas", {}).get("vv") else None
        if self.grilla:
            ini = hora_inicio(self.grilla)
            ya = fuentes.hora_local({"desfase": self.grilla["desfase"]})
            self.hora_mapa = max(0, min(len(self.grilla["horas"]["vv"]) - 1, int((ya - ini).total_seconds() // 3600)))

    def refrescar_grilla(self):
        """Usa la copia guardada si es de este modelo y tiene menos de 3 horas; si no, la baja."""
        mod = self.modelo_pron
        n = self.archivo(f"grilla_{mod}", self.lugar)
        g = self.leer(n, None) or (json.loads((DATA / "grilla.json").read_text()) if self.es_demo and mod == "ecmwf_ifs" else None)
        otra_altura = bool(g) and g.get("altura", "lugar") != self.altura  # se muestra mientras llega la nueva
        na = self.archivo(f"grilla_amplia_{mod}", self.lugar)
        ga = self.leer(na, None)
        self.capa.poner_amplia(ga if ga and ga.get("modelo") == mod else None)
        if g and g is not self.grilla and g.get("modelo") == mod:
            self.poner_grilla(g)
            self.pintar_mapa_clima()
        if ga and g and not otra_altura and ga.get("emitido", "")[:13] < g.get("emitido", "")[:13]:
            ga = None  # la amplia quedó más vieja que la fina: se baja de nuevo
        viejo = not g or otra_altura or fuentes.hora_local({"desfase": 0}) - datetime.fromisoformat(g["emitido"]) > timedelta(hours=3)
        if not viejo and not ga and self.intento_grilla != (na, datetime.now().strftime("%H%M")[:3]):
            self.intento_grilla = (na, datetime.now().strftime("%H%M")[:3])
            self.bajar_amplia(self.lugar, mod)
        if not viejo or self.intento_grilla == (n, datetime.now().strftime("%H%M")[:3]):
            return
        self.intento_grilla = (n, datetime.now().strftime("%H%M")[:3])  # a lo más un intento cada 10 minutos
        lugar = self.lugar

        def listo(r, e):
            if r and lugar is self.lugar and self.modelo_pron == mod:
                self.escribir(n, r)
                self.poner_grilla(r)
                self.pintar_pronostico() if self.sm.current == "Pronóstico" else None
                self.bajar_amplia(lugar, mod)  # después de la fina, para no pedir todo de golpe
        alt = self.altura
        self.en_hilo(lambda: fuentes.grilla(lugar["lat"], lugar["lon"], mod, alt), listo)

    def bajar_amplia(self, lugar, mod):
        """Grilla gruesa de unos 1.000 km: colores y viento al alejar el zoom."""
        na, alt = self.archivo(f"grilla_amplia_{mod}", lugar), self.altura

        def listo(r, e):
            if r and lugar is self.lugar and self.modelo_pron == mod:
                self.escribir(na, r)
                self.capa.poner_amplia(r)
        self.en_hilo(lambda: fuentes.grilla(lugar["lat"], lugar["lon"], mod, alt, amplia=True), listo)

    def pintar_mapa_clima(self):
        """Capa de color, botones de capas, leyenda y línea de tiempo (esta última solo con el detalle cerrado)."""
        g = self.grilla if self.grilla and self.grilla.get("modelo") == self.modelo_pron else None
        self.capa.particulas_on = self.particulas
        self.capa.poner(g, self.capa_mapa, self.hora_mapa)
        self.capa.c_fondo.a = ALFA if g else 0
        self.capas_btn.clear_widgets()
        capas = (("vv", "weather-windy"), ("t", "thermometer"), ("pp", "weather-pouring"), ("nu", "weather-cloudy"))
        for k, ic in capas:
            self.capas_btn.add_widget(self.boton_capa(ic, {"t": "Temp."}.get(k, CAPAS_CLIMA[k][0]), k == self.capa_mapa,
                                                      lambda k=k: self.elegir_capa(k)))
        self.capas_btn.add_widget(self.boton_capa("transit-connection-variant", "Partíc.", self.particulas, self.alternar_particulas))
        self.capas_btn.add_widget(self.boton_capa("map-outline", ESTILOS[self.estilo_p][0], False, self.abrir_estilos))
        self.pestana_capas.clear_widgets()
        i = self._icono_plano("chevron-right" if self.capas_abiertas else "chevron-left", None, 18)
        i.pos_hint = {"center_y": .5}
        self.pestana_capas.add_widget(i)
        self._ubicar_capas(False)
        for w in (self.ley_mapa, self.cerrar_det):
            if w.parent:
                w.parent.remove_widget(w)
        if self.linea and self.linea.parent:
            self.linea.detener()
            self.zona_mapa.remove_widget(self.linea)
        self.linea = None
        if g:
            self.ley_mapa.poner(self.capa_mapa)
            if self.detalle:
                self.ley_mapa.pos_hint = {"x": .03, "y": .02}
                self.ley_mapa.width = dp(250)
                self.insignia.pos_hint = {"x": .03, "y": .1}
            else:
                self.linea = LineaTiempo(hora_inicio(g), self.capa.n_horas, self.capa.hora, self.mover_hora, pos_hint={"x": 0, "y": 0})
                self.zona_mapa.add_widget(self.linea)
                self.ley_mapa.pos_hint = {"center_x": .5, "y": .135}
                self.ley_mapa.width = min(dp(320), Window.width * .9)
                self.insignia.pos_hint = {"x": .03, "y": .2}
            self.zona_mapa.add_widget(self.ley_mapa)
        else:
            self.insignia.pos_hint = {"x": .03, "y": .06}
        if self.detalle:
            self.zona_mapa.add_widget(self.cerrar_det)
        self.pintar_insignia()

    def boton_capa(self, icono, nombre, activo, accion):
        b = Boton(orientation="vertical", size_hint=(None, None), size=(dp(52), dp(46)), radius=[dp(10)] * 4, padding=(0, dp(4), 0, dp(3)),
                  md_bg_color=G.PRIMARIO if activo else (.12, .12, .13, .78))
        i = self._icono_plano(icono, None, 20)
        i.pos_hint = {"center_x": .5}
        b.add_widget(i)
        b.add_widget(MDLabel(text=nombre, halign="center", theme_font_size="Custom", font_size="9.5sp", theme_text_color="Custom",
                             text_color=G.FONDO, size_hint_y=None, height=dp(12), shorten=True))
        b.bind(on_release=lambda *_: accion())
        return b

    def elegir_altura(self, a):
        """La temperatura se corrige a la altura real del lugar, o se deja a la del terreno del modelo (lo que hace Windy)."""
        if a == self.altura:
            return
        self.altura = a
        self.guardar_estado()
        self.intento_pron = self.intento_grilla = None
        self.actualizar_pron()
        self.refrescar_grilla()

    def alternar_capas(self):
        self.capas_abiertas = not self.capas_abiertas
        self.guardar_estado()
        self.pestana_capas.clear_widgets()
        i = self._icono_plano("chevron-right" if self.capas_abiertas else "chevron-left", None, 18)
        i.pos_hint = {"center_y": .5}
        self.pestana_capas.add_widget(i)
        self._ubicar_capas(True)

    def _ubicar_capas(self, animar):
        """Abierto: el menú pegado a la orilla derecha. Cerrado: fuera de la pantalla, solo se ve la pestaña."""
        from kivy.animation import Animation
        W = self.zona_mapa.width
        x = W - self.capas_btn.width - dp(8) if self.capas_abiertas else W + dp(4)
        Animation.cancel_all(self.capas_btn, "x")
        if animar:
            Animation(x=x, d=.22, t="out_quad").start(self.capas_btn)
        else:
            self.capas_btn.x = x

    def _mover_pestana(self):
        p, c = self.pestana_capas, self.capas_btn
        p.x = min(c.x, self.zona_mapa.width) - p.width - (dp(2) if self.capas_abiertas else 0)
        p.top = c.top

    def abrir_estilos(self):
        """Elegir el mapa de fondo del pronóstico."""
        notas = {"oscuro": "Gris oscuro, los colores del tiempo resaltan más.",
                 "relieve": "Cerros y valles sombreados, como el mapa de Windy.",
                 "satelite": "Imagen satelital con nombres y límites.",
                 "atlas": "Estilo de atlas clásico, con relieve y colores suaves.",
                 "calles": "Mapa de calles y caminos."}
        h = None

        def elegir(k):
            h.dismiss()
            self.estilo_p = k
            self.guardar_estado()
            self.mapa_p.map_source = FuenteNoche(k, cache_dir=str(self.dir / "mapas"))
            self.rotulos.usar(ESTILOS[k][2])
            self.mapa_p.trigger_update(True)
            self.pintar_mapa_clima()
        filas = [caja(self.boton(n, k == self.estilo_p, lambda k=k: elegir(k)), texto(notas[k], 12, G.SUAVE), sep=2)
                 for k, (n, _, _) in ESTILOS.items()]
        h = Hoja("Mapa de fondo", filas + [texto("Mapas © Esri y colaboradores. Se descargan al verlos y quedan guardados.", 11, G.SUAVE)])
        h.open()

    def alternar_fila(self, k):
        f = self.filas_tabla
        self.filas_tabla = [x for x in f if x != k] if k in f else [x for x, *_ in TablaHoras.OPCIONALES if x in f + [k]]
        self.guardar_estado()
        self.pintar_pronostico()

    def elegir_capa(self, k):
        self.capa_mapa = k
        self.guardar_estado()
        self.pintar_mapa_clima()

    def alternar_particulas(self):
        self.particulas = not self.particulas
        self.guardar_estado()
        self.pintar_mapa_clima()

    def mover_hora(self, h):
        self.hora_mapa = h
        self.capa.poner(self.capa.grilla, hora=h)
        self.pintar_insignia()

    def mostrar_detalle(self, si):
        self.detalle = si
        self.pintar_pronostico()
        Clock.schedule_once(lambda *_: self.centrar_mapa({"lat": self.centro_mapa[0], "lon": self.centro_mapa[1]}), 0)

    def pintar_insignia(self):
        """Temperatura y viento en el punto: a la hora de la línea de tiempo, o de este momento."""
        self.insignia.clear_widgets()
        if self.capa.grilla and not self.detalle:
            l = self.lugar
            t, w = self.capa.valor(l["lat"], l["lon"], "t"), self.capa.valor(l["lat"], l["lon"], "vv")
            if t is not None:
                for tx, tam, color, r in ((f"{fmt(t)}°", 19, "#f7ee5a", [dp(20), dp(20), 0, 0]),
                                          (f"{fmt(w)} km/h", 10.5, "#9ccdf3", [0, 0, dp(20), dp(20)])):
                    b = MDBoxLayout(md_bg_color=G.hx(color), radius=r, size_hint_y=1.5 if tam > 15 else 1)
                    b.add_widget(MDLabel(text=tx, halign="center", theme_font_size="Custom", font_size=f"{tam}sp",
                                         theme_text_color="Custom", text_color=G.TINTA))
                    self.insignia.add_widget(b)
                return
        h = fuentes.horas_pronostico(self.pron, self.modelo_pron, self.lugar["lat"], self.lugar["lon"]) if self.pron else []
        ya = fuentes.hora_local(self.pron) if self.pron else None
        v = next((x for x in h if x["hora"] <= ya < x["hora"] + timedelta(hours=1)), None) if h else None
        if not v:
            return
        for t, tam, color, r in ((f"{fmt(v['t'])}°", 19, "#f7ee5a", [dp(20), dp(20), 0, 0]),
                                 (f"{fmt(v['vv'] or 0)} km/h", 10.5, "#9ccdf3", [0, 0, dp(20), dp(20)])):
            b = MDBoxLayout(md_bg_color=G.hx(color), radius=r, size_hint_y=1.5 if tam > 15 else 1)
            b.add_widget(MDLabel(text=t, halign="center", theme_font_size="Custom", font_size=f"{tam}sp",
                                 theme_text_color="Custom", text_color=G.TINTA))
            self.insignia.add_widget(b)

    MODOS = {"basico": ("Básico", "weather-partly-cloudy"), "agro": ("Agrícola", "sprout"), "comparar": ("Comparar", "compare")}

    def barra_opciones(self):
        f = MDBoxLayout(size_hint_y=None, height=dp(46), md_bg_color=G.PRIMARIO, padding=(dp(12), 0, dp(6), 0))

        def abrir():
            self.panel = not self.panel
            self.pintar_pronostico()
        fuente = "todos" if self.modo_tabla == "comparar" else fuentes.MODELOS[self.modelo_pron][0]
        for ic, chico, grande in (("clock-outline", "pronóstico", "1 hora" if self.paso == 1 else "3 horas"),
                                  ("eye-outline", "Mostrar como:", self.MODOS[self.modo_tabla][0]), ("layers-triple", "Fuente:", fuente)):
            b = Boton(spacing=dp(6))
            b.add_widget(self._icono_plano(ic, None, 20))
            v = caja(texto(chico, 10, (1, 1, 1, .85)), caja(
                texto(grande, 14, G.FONDO, adaptive_width=True),
                self._icono_plano("chevron-down" if self.panel else "chevron-up", None, 16), MDBoxLayout(), orient="horizontal", sep=2),
                sep=0, pos_hint={"center_y": .5})
            b.add_widget(v)
            b.bind(on_release=lambda *_: abrir())
            f.add_widget(b)
        f.add_widget(self._icono_plano("refresh", self.actualizar_pron, 24))
        return f

    def panel_opciones(self):
        """Opciones desplegadas bajo la barra, en texto y sin ocupar más de lo necesario."""
        def ficha(t, activa, accion, icono=None):
            b = Boton(size_hint=(None, None), height=dp(30), adaptive_width=True, padding=(dp(10), 0), spacing=dp(5), radius=[dp(15)] * 4,
                      md_bg_color=(1, 1, 1, .28) if activa else (0, 0, 0, 0))
            if icono:
                b.add_widget(self._icono_plano(icono, None, 16))
            b.add_widget(texto(t, 14, G.FONDO, adaptive_width=True, pos_hint={"center_y": .5}))
            b.bind(on_release=lambda *_: accion())
            return b

        def linea(fichas):
            f = MDBoxLayout(adaptive_width=True, size_hint_y=None, height=dp(32), spacing=dp(2))
            for x in fichas:
                f.add_widget(x)
            sv = Deslizador(do_scroll_y=False, size_hint_y=None, height=dp(32), bar_width=0, scroll_timeout=10 ** 6, scroll_distance=dp(8))
            sv.add_widget(f)
            return sv

        def modo(m):
            self.modo_tabla = m
            if m == "agro":  # el modo agrícola suma humedad y DPV
                self.filas_tabla = [x for x, *_ in TablaHoras.OPCIONALES if x in self.filas_tabla + ["hr", "dpv"]]
            self.guardar_estado()
            self.pintar_pronostico()

        def modelo(k):
            self.modelo_pron = k
            if self.modo_tabla == "comparar":
                self.modo_tabla = "basico"
            self.refrescar_grilla()
            self.pintar_pronostico()
        ks = [k for k in fuentes.MODELOS if self.pron and k in self.pron["modelos"]]
        nota = "Sin datos descargados."
        if self.pron:
            em = datetime.fromisoformat(self.pron["emitido"]) + timedelta(seconds=self.pron["desfase"])
            nota = (f"Descargado el {fecha(em.date())} a las {em:%H:%M}. Hora local. Los modelos calculan cada 1 a 6 horas; "
                    "lo intermedio está interpolado.")
        if self.modo_tabla == "comparar":
            nota = "Temperatura de cada modelo. La raya azul indica que ese modelo ve lluvia. " + nota
        return caja(
            linea([ficha(t, m == self.modo_tabla, lambda m=m: modo(m), ic) for m, (t, ic) in self.MODOS.items()]),
            linea([ficha(fuentes.MODELOS[k][0], k == self.modelo_pron and self.modo_tabla != "comparar", lambda k=k: modelo(k)) for k in ks] +
                  [ficha("meteoblue", False, self.abrir_modelos)]),
            linea([ficha({"st": "Sens.", "dv": "Dirección", "t": "Temp."}.get(k, n), k in self.filas_tabla,
                         lambda k=k: self.alternar_fila(k), "check" if k in self.filas_tabla else "plus")
                   for k, n, *_ in TablaHoras.OPCIONALES]),
            linea([ficha("Altura del lugar" + (f" ({fmt(self.lugar['alt'])} m)" if self.lugar.get("alt") is not None else ""),
                         self.altura == "lugar", lambda: self.elegir_altura("lugar")),
                   ficha("Altura del modelo, como Windy", self.altura == "modelo", lambda: self.elegir_altura("modelo"))]),
            linea([ficha("Cada 1 h", self.paso == 1, lambda: self.elegir_paso(1)), ficha("Cada 3 h", self.paso == 3, lambda: self.elegir_paso(3)),
                   ficha("Resumen de 7 días", False, self.abrir_semana, "table")]),
            texto(nota, 10.5, (1, 1, 1, .85)), sep=2, padding=(dp(8), dp(2), dp(8), dp(8)), md_bg_color=G.PRIMARIO)

    def abrir_semana(self):
        """Tabla de modelos lado a lado para los próximos 7 días."""
        if not self.pron:
            return
        c = self.cultivo()
        celda = lambda *t: caja(*[texto(x, 13, bold=i == 0, halign="left" if i == 0 else "right",
                                        size_hint_x=1.5 if i == 0 else 1) for i, x in enumerate(t)], orient="horizontal")
        filas = [texto(f"GD con base {fmt(c['tb'], 1)} °C de {self.rotulo(c)}.", 12, G.SUAVE),
                 celda("Modelo", "Lluvia", "Máxima", "Mínima", "GD")]
        corto, hoy = False, fuentes.hora_local(self.pron).date().isoformat()
        for k, v in self.pron_dias.items():
            v = [d for d in v if d["f"] >= hoy][:7]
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
        Hoja("Próximos 7 días por modelo", filas).open()

    def elegir_paso(self, n):
        self.paso = n
        self.guardar_estado()
        self.pintar_pronostico()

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
        ser = [{"nombre": I.nombre(x)[2:], "estilo": "a" if x == a else "b" if x == self.contra else "otra", "puntos": v}
               for x, v in s.items()]
        ser.sort(key=lambda q: "ab".find(q["estilo"]) % 9)
        g = GraficoTiempo(ser, "NDVI", rango=(0, 365), dec=2, puntos=True)
        yield tarjeta(texto("Vigor durante la temporada", 16, bold=True), g,
                      self.fila([self.boton("Año", False, lambda: g.zoom(365)), self.boton("3 meses", False, lambda: g.zoom(92)),
                                 self.boton("Mes", False, lambda: g.zoom(31))]),
                      texto("Cada punto es una imagen Sentinel-2 despejada, medida por satélite. Mediana de campo abierto: incluye "
                            "praderas y cultivos, así que para un huerto hay que dibujar el cuartel.", 12, G.SUAVE))

    def cosecha(self):
        m = self.m
        reg = self.registros.get(self.llave, [])
        ejemplo = not reg and self.es_demo and self.clave == "frambuesa" and not self.variedad
        if ejemplo:
            reg = EJEMPLO
            yield tarjeta(texto("Datos de ejemplo", 15, bold=True),
                          texto("Estas cosechas son inventadas para mostrar la pantalla. "
                                "Se reemplazan al guardar tu primer registro.", 13), color=G.hx("#ffe9b8"))
        yield self.fila([self.boton("Precocidad", self.resp == "inicio", lambda: self.elegir("resp", "inicio")),
                         self.boton("Rendimiento", self.resp == "kg", lambda: self.elegir("resp", "kg"))])
        orden = sorted(reg, key=lambda r: r["temporada"])
        if not orden:
            yield tarjeta(texto(f"Aún no hay cosechas de {self.rotulo(self.cultivo())} en este lugar.", 15))
        else:
            if self.resp == "kg":
                f, t, u = [r["kg"] for r in orden], "Rendimiento por temporada", " kg/ha"
            else:
                f = [I.dia_temporada(date.fromisoformat(r["inicio"])) for r in orden]
                med = sum(f) / len(f)
                f, t, u = [round(x - med) for x in f], "Primera cosecha, días contra tu promedio", " d"
            yield tarjeta(texto(t, 16, bold=True), G.BarrasTemporada(
                [(I.nombre(r["temporada"]), v, r["temporada"]) for r, v in zip(orden, f)], self.sel, None if self.contra == PROM else self.contra, u))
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
        yield tarjeta(texto(f"Agregar cosecha de {self.rotulo(self.cultivo())}", 16, bold=True), *campos.values(),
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

    def on_pause(self):
        self.capa.animar(False)
        return True

    def on_resume(self):
        self.capa.animar(self.sm.current == "Pronóstico")
