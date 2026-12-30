"""Simula dedos: el mapa analiza el punto elegido, y los gráficos se deslizan de lado sin trabar la página.

Uso: xvfb-run python tools/probar_toques.py
"""
import os, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.update(KIVY_NO_ARGS="1", XDG_CONFIG_HOME=tempfile.mkdtemp())
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.tests.common import UnitTestTouch
from cropdata import fuentes
from cropdata.ui.app import CropDataApp

app, pedidos, fallas = CropDataApp(), [], []


def clima(lat, lon, hoy=None):
    pedidos.append((lat, lon))
    raise fuentes.ErrorFuente("prueba")


fuentes.clima = clima
CropDataApp.actualizar_pron = CropDataApp.actualizar_clima = lambda self: None


def tocar(x, y):
    t = UnitTestTouch(x, y); t.touch_down(); t.touch_up()


def revisar(nombre, ok):
    print("ok   " if ok else "FALLA", nombre)
    ok or fallas.append(nombre)


def arrastrar(w, dx, dy, listo, pasos=8):
    """Dedo que recorre (dx, dy) sobre w en varios cuadros."""
    x, y = w.to_window(*w.center)
    t = UnitTestTouch(x, y); t.touch_down()

    def mover(i):
        if i > pasos:
            t.touch_up(); Clock.schedule_once(lambda *_: listo(), .5); return
        t.touch_move(x + dx * i / pasos, y + dy * i / pasos)
        Clock.schedule_once(lambda *_: mover(i + 1), .03)
    Clock.schedule_once(lambda *_: mover(1), .03)


def buscar(clase):
    return next(w for w in app.sm.current_screen.walk() if type(w).__name__ == clase)


def quieto(f):
    """Ejecuta f cuando la pantalla terminó de cambiar de pestaña (durante el cambio los toques no llegan)."""
    def esperar(*_):
        if app.sm.transition.is_active or len(app.sm.children) > 1:
            return Clock.schedule_once(esperar, .2)
        f()
    return esperar


def graficos(*_):
    app.ir("Pronóstico"); Clock.schedule_once(tabla, 1)


def tabla(*_):
    t = buscar("TablaHoras")
    x0, mapa = t.corrido, (app.mapa_p.lat, app.mapa_p.lon)

    def lado():
        revisar("arrastrar de lado desliza las horas y no el mapa", t.corrido > x0 + 40 and
                abs(app.mapa_p.lon - mapa[1]) < 1e-6)
        tira = buscar("TiraDias")
        revisar("el indicador sigue a la tabla", tira.visto[0] > .01)
        n = int((tira.corrido + tira.col * 2.5) // tira.col)
        tocar(*tira.to_window(tira.x + tira.col * 2.5, tira.center_y))
        Clock.schedule_once(lambda *_: (revisar("tocar un día lleva a sus horas", t.primera().date() == tira.dias[n][0]), opciones()), .6)
    arrastrar(t, -170, 0, lado)


def opciones():
    b = app.pron_abajo.children[0].children[-1]
    tocar(*b.to_window(*b.center))
    Clock.schedule_once(lambda *_: (revisar("la barra despliega las opciones", app.panel), mapa_chico()), .5)


def mapa_chico():
    m = app.mapa_p
    tocar(*m.to_window(m.width * .75, m.height * .7))

    def listo(*_):
        p = app.punto
        revisar("tocar el mapa del pronóstico elige un punto", app.pendiente and p["lon"] > app.lugar["lon"] and p["lat"] > app.lugar["lat"])
        tocar(*app.pildora.to_window(*app.pildora.center))
        Clock.schedule_once(lambda *_: (revisar("y lo analiza sin moverlo", pedidos == [(p["lat"], p["lon"])]), pedidos.clear(), capas()), 1)
    Clock.schedule_once(listo, .4)


def capas():
    """Mapa del tiempo: cerrar el detalle, cambiar de capa y arrastrar la línea de tiempo."""
    app.usar_lugar(app.demo); app.ir("Pronóstico"); app.detalle = True; app.pintar_pronostico()

    def cerrar(*_):
        tocar(*app.cerrar_det.to_window(*app.cerrar_det.center))
        Clock.schedule_once(capa, .6)

    def capa(*_):
        revisar("la X cierra el detalle y muestra la línea de tiempo", not app.detalle and app.linea is not None)
        b = app.capas_btn.children[-2]  # temperatura
        tocar(*b.to_window(*b.center))
        Clock.schedule_once(linea, .5)

    def linea(*_):
        revisar("el botón de capa cambia a temperatura", app.capa_mapa == "t" and app.capa.capa == "t")
        l = app.linea
        h0 = l.hora
        x, y = l.to_window(l.x_de(h0), l.y + l.height / 2)
        t = UnitTestTouch(x, y); t.touch_down(); t.touch_move(x + 150, y); t.touch_up()
        Clock.schedule_once(lambda *_: (revisar("arrastrar la línea de tiempo avanza las horas del mapa",
                                                 l.hora > h0 + 10 and app.capa.hora == l.hora), fin_capas()), .4)

    def fin_capas():
        app.elegir_capa("vv"); app.mostrar_detalle(True); clima()
    Clock.schedule_once(cerrar, 1)


def clima():
    app.var, app.zoom = "gdd", (999, None, None); app.ir("Clima"); app.pintar(); Clock.schedule_once(quieto(zoom), .8)


def zoom(*_):
    g = buscar("GraficoTiempo")
    tocar(*g.to_window(g.sv.center_x, g.center_y))

    def leer(*_):
        revisar(f"tocar el gráfico marca un día ({g.marca}, {g.visible()})", g.marca is not None and 180 < g.marca < 280)
        g.zoom(31); a = g.visible()[0]
        Clock.schedule_once(lambda *_: arrastrar(g, 150, 0, lambda: (
            revisar("arrastrar el gráfico con zoom retrocede días", g.visible()[0] < a - 5), pagina(g))), .3)
    Clock.schedule_once(leer, 1.2)  # la página suelta el toque 0,2 s después; con la CPU ocupada, más


def pagina(g):
    p = app.sm.current_screen.children[0]
    y0, x0 = p.scroll_y, g.corrido
    arrastrar(g, 0, 160, lambda: (revisar("arrastrar hacia arriba sobre el gráfico mueve la página",
                                          p.scroll_y < y0 - .02 and abs(g.corrido - x0) < 5), abrir()))


def abrir(*_):
    app.abrir_mapa(); Clock.schedule_once(elegir, 1)


def elegir(*_):
    antes = dict(app.punto)
    b = app.abajo
    tocar(b.center_x, b.top - 12)
    revisar("tocar el panel no mueve el punto", app.punto == antes)
    tocar(Window.width * .3, (app.abajo.top + app.arriba.y) / 2)
    revisar("tocar el mapa mueve el punto", app.punto != antes)
    Clock.schedule_once(analizar, .5)


def analizar(*_):
    p = dict(app.punto)
    b = app.abajo.children[0]
    tocar(*b.center)
    Clock.schedule_once(lambda *_: fin(p), 1)


def fin(p):
    revisar("se analiza el punto elegido", pedidos == [(p["lat"], p["lon"])])
    app.stop()


app.bind(on_start=lambda *_: Clock.schedule_once(graficos, .5))
app.run()
sys.exit(bool(fallas))
