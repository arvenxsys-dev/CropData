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


def graficos(*_):
    app.ir("Pronóstico"); Clock.schedule_once(tabla, 1)


def tabla(*_):
    t, pag = buscar("TablaHoras"), app.sm.current_screen.children[0]
    x0, y0 = t.corrido, pag.scroll_y

    def lado():
        revisar("arrastrar de lado desliza las horas", t.corrido > x0 + 40 and abs(pag.scroll_y - y0) < .01)
        x1 = t.corrido
        arrastrar(t, 0, 160, lambda: vertical(x1))

    def vertical(x1):
        revisar("arrastrar hacia arriba mueve la página", pag.scroll_y < y0 - .02 and abs(t.corrido - x1) < 5)
        pag.scroll_y = 1
        Clock.schedule_once(dia, .4)

    def dia(*_):
        tira = buscar("TiraDias")
        x, y = tira.to_window(tira.x + tira.col * 2.5 - tira.corrido, tira.center_y)
        n = int((tira.corrido + tira.col * 2.5 - tira.corrido + tira.corrido) // tira.col)
        tocar(x, y)
        Clock.schedule_once(lambda *_: (revisar("tocar un día lleva a sus horas", t.primera().date() == tira.dias[n][0]), clima()), .6)
    arrastrar(t, -170, 0, lado)


def clima():
    app.var = "gdd"; app.ir("Clima"); app.pintar(); Clock.schedule_once(zoom, .8)


def zoom(*_):
    g = buscar("GraficoTiempo")
    tocar(*g.to_window(g.sv.center_x, g.center_y))

    def leer(*_):
        revisar("tocar el gráfico marca un día", g.marca is not None and 180 < g.marca < 280)
        g.zoom(31); a = g.visible()[0]
        Clock.schedule_once(lambda *_: arrastrar(g, 150, 0, lambda: (
            revisar("arrastrar el gráfico con zoom retrocede días", g.visible()[0] < a - 5), abrir())), .3)
    Clock.schedule_once(leer, .5)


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
