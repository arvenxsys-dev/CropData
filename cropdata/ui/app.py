"""Interfaz KivyMD de CropData."""
import json
from datetime import date
from pathlib import Path

from kivy.core.window import Window
from kivy.metrics import dp
from kivy.uix.behaviors import ButtonBehavior
from kivy.uix.image import Image
from kivy.uix.screenmanager import NoTransition
from kivy.uix.scrollview import ScrollView
from kivymd.app import MDApp
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.card import MDCard
from kivymd.uix.label import MDLabel
from kivymd.uix.navigationbar import (MDNavigationBar, MDNavigationItem, MDNavigationItemIcon,
                                      MDNavigationItemLabel)
from kivymd.uix.screen import MDScreen
from kivymd.uix.screenmanager import MDScreenManager
from kivymd.uix.textfield import MDTextField, MDTextFieldHintText

from .. import indicadores as I
from ..modelo import DATA, EJEMPLO, INFO, Modelo, fmt, r_critico
from . import graficos as G

VARIABLES = {
    "Suma térmica": "gdd", "Temperatura": "tm", "Lluvia": "pp", "DPV": "vpd", "Humedad": "hr", "Suelo": "hs",
}
ROTULO = {"tm": ("Temperatura media, °C", 0), "vpd": ("DPV diurno medio, kPa", 1),
          "hr": ("Humedad relativa media, %", 0), "hs": ("Humedad de suelo 7–28 cm, % vol.", 0)}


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
    c = MDCard(style="filled", theme_bg_color="Custom", md_bg_color=color, radius=[dp(16)] * 4, padding=dp(16),
               size_hint_y=None, ripple_behavior=False)
    b = caja(*hijos)
    c.add_widget(b)
    b.bind(height=lambda _, h: setattr(c, "height", h + dp(32)))
    c.height = b.height + dp(32)
    return c


class Boton(ButtonBehavior, MDBoxLayout):
    """Botón plano; MDButton no respeta bien el ancho repartido."""


class CropDataApp(MDApp):
    title = "CropData"

    def build(self):
        self.theme_cls.theme_style = "Light"
        self.theme_cls.primary_palette = "Crimson"
        Window.clearcolor = G.hx("#f7f2f3")
        self.m = Modelo()
        self.sel = self.m.completas[-1]
        self.var = "gdd"
        self.resp = "inicio"
        self.archivo = Path(self.user_data_dir) / "cosechas.json"
        try:
            self.registros = json.loads(self.archivo.read_text())
        except (OSError, ValueError):
            self.registros = []
        self.aviso = ""
        self.sm = MDScreenManager(transition=NoTransition())
        self.vistas = {"Resumen": self.resumen, "Clima": self.clima, "NDVI": self.satelite, "Cosecha": self.cosecha}
        self.cont = {}
        for n in self.vistas:
            sc = MDScreen(name=n)
            sv = ScrollView(do_scroll_x=False, bar_width=dp(3))
            self.cont[n] = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(12),
                                       padding=(dp(14), dp(14), dp(14), dp(20)))
            sv.add_widget(self.cont[n])
            sc.add_widget(sv)
            self.sm.add_widget(sc)
        barra = MDNavigationBar(on_switch_tabs=lambda _b, _i, _ic, t: self.ir(t))
        for n, ic in (("Resumen", "view-dashboard-outline"), ("Clima", "weather-partly-rainy"),
                      ("NDVI", "satellite-variant"), ("Cosecha", "fruit-cherries")):
            barra.add_widget(MDNavigationItem(MDNavigationItemIcon(icon=ic), MDNavigationItemLabel(text=n),
                                              active=n == "Resumen"))
        raiz = MDBoxLayout(orientation="vertical", md_bg_color=G.hx("#f7f2f3"))
        self.cab = MDBoxLayout(orientation="vertical", adaptive_height=True, spacing=dp(10),
                               padding=(dp(16), dp(16), dp(16), dp(12)), md_bg_color=G.FRAMBUESA)
        raiz.add_widget(self.cab)
        raiz.add_widget(self.sm)
        raiz.add_widget(barra)
        self.pintar()
        return raiz

    # --- navegación -----------------------------------------------------
    def ir(self, nombre):
        self.sm.current = nombre
        self.pintar()

    def elegir(self, attr, valor):
        setattr(self, attr, valor)
        self.pintar()

    def boton(self, s, activo, accion, claro=False):
        fondo = (G.FONDO if claro else G.FRAMBUESA) if activo else (G.hx("#c4376a") if claro else G.hx("#efe5e8"))
        tinta = (G.FRAMBUESA if claro else G.FONDO) if activo else (G.FONDO if claro else G.TINTA)
        b = Boton(md_bg_color=fondo, radius=[dp(12)] * 4, size_hint_y=None, height=dp(44))
        b.add_widget(MDLabel(text=s, halign="center", theme_font_size="Custom", font_size="13sp", bold=activo,
                          theme_text_color="Custom", text_color=tinta))
        b.bind(on_release=lambda *_: accion())
        return b

    def fila(self, botones):
        return caja(*botones, orient="horizontal", sep=6)

    def pintar(self):
        self.cab.clear_widgets()
        self.cab.add_widget(texto("Malalhue, Los Ríos", 20, G.FONDO, True))
        self.cab.add_widget(self.fila([
            self.boton(I.nombre(a)[2:], a == self.sel, lambda a=a: self.elegir("sel", a), True)
            for a in self.m.completas]))
        n = self.sm.current
        self.cont[n].clear_widgets()
        for w in self.vistas[n]():
            self.cont[n].add_widget(w)

    # --- pantallas ------------------------------------------------------
    def frase(self, d):
        return "Igual a lo normal" if d == 0 else f"{abs(d)} días {'antes' if d < 0 else 'después'} de lo normal"

    def resumen(self):
        m, a = self.m, self.sel
        yield tarjeta(texto("Calor acumulado para cosecha", 13, G.SUAVE),
                      texto(self.frase(m.adelanto(a)), 24, bold=True),
                      texto(m.lectura(a), 14))
        hoy = m.adelanto(m.actual)
        if hoy is not None:
            yield tarjeta(texto(f"Temporada en curso {I.nombre(m.actual)}", 13, G.SUAVE),
                          texto(self.frase(hoy), 18, bold=True), color=G.hx("#fbe3ea"))
        filas = [texto("Temporada frente a la normal 1991–2020", 15, bold=True),
                 texto("Barra naranja: sobre lo normal. Azul: bajo lo normal.", 12, G.SUAVE)]
        for k, (n, u, d) in INFO.items():
            v, ref = m.ind[a][k], m.normal[k]["media"]
            val = texto(f"{fmt(v, d)} {u}", 14, bold=True, halign="right", size_hint_x=.42)
            filas.append(caja(caja(texto(n, 13), val, orient="horizontal"),
                              G.Desvio(m.z(a, k)), texto(f"normal {fmt(ref, 1 if abs(ref) < 10 else d)} {u}", 11, G.SUAVE), sep=2))
        yield tarjeta(*filas)

    def clima(self):
        m, a = self.m, self.sel
        ks = list(VARIABLES.items())
        yield caja(*[self.fila([self.boton(n, v == self.var, lambda v=v: self.elegir("var", v)) for n, v in g])
                     for g in (ks[:3], ks[3:])], sep=6)
        otras = [x for x in m.completas if x != a]
        leyenda = texto(f"Rojo: {I.nombre(a)}. Línea negra cortada: normal. Gris: otras temporadas.", 12, G.SUAVE)
        if self.var == "gdd":
            s = [(m.acumulado(x), "otra") for x in otras] + [(m.acumulado(None), "normal"), (m.acumulado(a), "sel")]
            yield tarjeta(texto("Suma térmica desde el 1 de agosto", 16, bold=True),
                          G.Lineas(s, "Grados día, base 5 °C", 0, (92, 335), meta=m.meta), leyenda)
            yield tarjeta(texto("Días de adelanto o atraso", 16, bold=True),
                          texto("Fecha en que se llega a la meta, contra el 15 de diciembre de la normal. "
                                "Negativo: temporada más precoz.", 12, G.SUAVE),
                          G.BarrasTemporada([(I.nombre(x), m.adelanto(x), x) for x in m.anios], a, " d"))
        elif self.var == "pp":
            yield tarjeta(texto(f"Lluvia mensual {I.nombre(a)}", 16, bold=True),
                          G.BarrasMes(m.mensual(a, "pp"), m.mensual(None, "pp"), "mm por mes"),
                          texto("Raya negra: normal 1991–2020.", 12, G.SUAVE))
            yield tarjeta(texto("Lluvia en cosecha, dic–mar", 16, bold=True),
                          G.BarrasTemporada([(I.nombre(x), m.ind[x]["lluvia_cosecha"], x) for x in m.completas], a, " mm"),
                          texto(f"Normal {fmt(m.normal['lluvia_cosecha']['media'])} mm.", 12, G.SUAVE))
        else:
            pts = lambda x: [(d + 15, v) for d, v in zip(G.INICIO_MES, m.mensual(x, self.var)) if v is not None]
            s = [(pts(x), "otra") for x in otras] + [(pts(None), "normal"), (pts(a), "sel")]
            r, dec = ROTULO[self.var]
            yield tarjeta(texto(r.split(",")[0], 16, bold=True), G.Lineas(s, r, dec=dec), leyenda)
            k = {"tm": "dias_calor", "vpd": "horas_vpd", "hr": "horas_botrytis", "hs": "balance_cosecha"}[self.var]
            yield tarjeta(texto(INFO[k][0], 16, bold=True),
                          G.BarrasTemporada([(I.nombre(x), m.ind[x][k], x) for x in m.completas], a, " " + INFO[k][1]),
                          texto(f"Normal {fmt(m.normal[k]['media'])} {INFO[k][1]}.", 12, G.SUAVE))

    def satelite(self):
        m, a = self.m, self.sel
        img = Image(source=str(DATA / "ndvi" / f"{a}.png"), size_hint_y=None, height=dp(300), fit_mode="contain")
        yield tarjeta(texto(f"NDVI de enero y febrero, {I.nombre(a)}", 16, bold=True), img,
                      texto("Cuadro de 6 × 6 km alrededor de Malalhue (el pueblo es la mancha clara), píxel de 20 m. "
                            "Verde oscuro: más vigor. Beige: poca cubierta o pradera seca.", 12, G.SUAVE))
        s = [(m.serie_ndvi(x), "otra") for x in m.completas if x != a] + [(m.serie_ndvi(a), "sel")]
        yield tarjeta(texto("Vigor durante la temporada", 16, bold=True),
                      G.Lineas(s, "NDVI, mediana de campo abierto", puntos=True, dec=1),
                      texto("Cada punto es una imagen Sentinel-2 despejada. Incluye praderas y cultivos: "
                            "para frambuesa hay que dibujar tu cuartel.", 12, G.SUAVE))

    def cosecha(self):
        m = self.m
        reg = self.registros or EJEMPLO
        if not self.registros:
            yield tarjeta(texto("Datos de ejemplo", 15, bold=True),
                          texto("Estas cosechas son inventadas para mostrar la pantalla. "
                                "Se reemplazan al guardar tu primer registro.", 13), color=G.hx("#ffe9b8"))
        yield self.fila([self.boton("Precocidad", self.resp == "inicio", lambda: self.elegir("resp", "inicio")),
                         self.boton("Rendimiento", self.resp == "kg", lambda: self.elegir("resp", "kg"))])
        orden = sorted(reg, key=lambda r: r["temporada"])
        if self.resp == "kg":
            f = [(I.nombre(r["temporada"]), r["kg"], r["temporada"]) for r in orden]
            t, g = "Rendimiento por temporada", G.BarrasTemporada(f, self.sel, " kg/ha")
        else:
            f = [(I.nombre(r["temporada"]), (date.fromisoformat(r["inicio"]) - date(r["temporada"], 12, 15)).days,
                  r["temporada"]) for r in orden]
            t, g = "Primera cosecha, días desde el 15 de diciembre", G.BarrasTemporada(f, self.sel, " d")
        yield tarjeta(texto(t, 16, bold=True), g)
        rs, n = m.contraste(reg, self.resp)
        filas = [texto("Qué clima acompaña el cambio", 16, bold=True)]
        for r, k in rs[:5]:
            nom = "Fecha de meta térmica" if k == "adelanto" else INFO[k][0]
            filas.append(caja(caja(texto(nom, 13), texto(f"r = {fmt(r, 2, True)}", 13, bold=True, halign="right",
                                                        size_hint_x=.4), orient="horizontal"),
                              G.Desvio(r * 3), sep=2))
        filas.append(texto(f"Con {n} registros, solo un |r| sobre {fmt(r_critico(n), 2)} es distinguible del azar, "
                           "y se prueban 12 indicadores a la vez. Es una pista, no una prueba.", 12, G.SUAVE))
        yield tarjeta(*filas)
        campos = {}
        for k, h in (("temporada", "Año de inicio (ej. 2025)"), ("inicio", "Primera cosecha (AAAA-MM-DD)"),
                     ("kg", "Rendimiento (kg/ha)")):
            campos[k] = MDTextField(MDTextFieldHintText(text=h), mode="outlined")
        yield tarjeta(texto("Agregar cosecha", 16, bold=True), *campos.values(),
                      *([texto(self.aviso, 13, G.FRAMBUESA)] if self.aviso else []),
                      self.fila([self.boton("Guardar cosecha", True, lambda: self.guardar(campos))]))

    def guardar(self, c):
        try:
            t, kg = int(c["temporada"].text), float(c["kg"].text.replace(",", "."))
            f = date.fromisoformat(c["inicio"].text.strip())
            if t not in self.m.completas or I.temporada_de(f) != t or kg <= 0:
                raise ValueError
        except ValueError:
            self.aviso = "Revisa los datos: la fecha debe caer en la temporada (mayo a abril) y ser una de las cinco."
        else:
            self.aviso = ""
            self.registros = [r for r in self.registros if r["temporada"] != t]
            self.registros.append({"temporada": t, "inicio": f.isoformat(), "kg": kg})
            self.archivo.write_text(json.dumps(self.registros))
        self.pintar()
