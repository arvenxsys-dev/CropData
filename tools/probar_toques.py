"""Simula toques en el mapa: elegir un punto y analizarlo no debe mover el punto.

Uso: xvfb-run python tools/probar_toques.py
"""
import os, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.update(KIVY_NO_ARGS="1", XDG_CONFIG_HOME=tempfile.mkdtemp())
from kivy.base import EventLoop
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


def tocar(x, y):
    t = UnitTestTouch(x, y); t.touch_down(); t.touch_up()


def revisar(nombre, ok):
    print("ok   " if ok else "FALLA", nombre)
    ok or fallas.append(nombre)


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


app.bind(on_start=lambda *_: Clock.schedule_once(abrir, .5))
app.run()
sys.exit(bool(fallas))
