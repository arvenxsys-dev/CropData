"""Captura cada pantalla. Uso: xvfb-run -s "-screen 0 900x1900x24" python tools/capturas.py DESTINO"""
import os, sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.update(KIVY_METRICS_DENSITY="2", KIVY_NO_ARGS="1", XDG_CONFIG_HOME=tempfile.mkdtemp())
from kivy.config import Config
Config.set("graphics", "width", "800"); Config.set("graphics", "height", "1720")
from kivy.clock import Clock
from kivy.core.window import Window
from cropdata.ui.app import CropDataApp
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
app = CropDataApp()
CropDataApp.actualizar_pron = CropDataApp.actualizar_clima = lambda self: None  # capturas con los datos incluidos


def ver(v, y=1, **at):
    def f():
        for k, x in at.items():
            setattr(app, k, x)
        app.sm.current = v
        app.pintar()
        Clock.schedule_once(lambda *_: setattr(app.sm.get_screen(v).children[0], "scroll_y", y), .3)
    return f


def buscar():
    app.abrir_mapa(); app.campo.text = "Panguipulli"; app.buscar()


def cerrar():
    for w in list(Window.children):
        if w is not app.root:
            w.dismiss(animation=False)


def desplazar(d, y=None):
    """Zoom y posición del gráfico visible."""
    g = next(w for w in app.sm.current_screen.walk() if type(w).__name__ == "GraficoTiempo")
    g.zoom(d, y); g.tocar((y - g.rango[0]) * g.ppd(), 0)


PASOS = [("resumen", ver("Resumen", contra=2023), .6), ("resumen2", ver("Resumen", .45), .6), ("gdd", ver("Clima", var="gdd"), .6),
         ("mes", lambda: desplazar(31, 215), .6), ("semana", lambda: desplazar(8, 215), .6), ("umbral", ver("Clima", 0), .6),
         ("lluvia", ver("Clima", var="pp", zoom=(999, None, 320)), .6), ("suelo", ver("Clima", var="hs"), .6),
         ("pron", ver("Pronóstico"), .8), ("pron1", ver("Pronóstico", paso=1), .8), ("pron2", ver("Pronóstico", 0), .6),
         ("ndvi", ver("NDVI", 0), .6), ("cosecha", ver("Cosecha"), .6),
         ("cultivos", lambda: app.abrir_cultivos(), .6), ("variedades", lambda: (cerrar(), app.abrir_variedades()), .6),
         ("propia", lambda: (cerrar(), app.abrir_propia()), .6), ("origen", lambda: (cerrar(), app.abrir_origen()), .6),
         ("modelos", lambda: (cerrar(), app.abrir_modelos()), .6), ("temas", lambda: (cerrar(), app.abrir_temas()), .6),
         ("mapa", lambda: (cerrar(), app.abrir_mapa()), 4), ("buscador", buscar, 3),
         ("sector", lambda: (app.ir_a(app.hallados[0]) if app.hallados else None, app.poner_capa("Satélite")), 4)]


def paso(i):
    if i == len(PASOS):
        return app.stop()
    n, f, t = PASOS[i]
    f()

    def foto(*_):
        os.replace(Window.screenshot(name=str(out / f"{n}.png")), out / f"{n}.png")
        paso(i + 1)
    Clock.schedule_once(foto, t + .3)


app.bind(on_start=lambda *_: Clock.schedule_once(lambda *_: paso(0), 1))
app.run()
