"""Captura cada pantalla. Uso: xvfb-run -s "-screen 0 900x1900x24" python tools/capturas.py DESTINO"""
import os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.update(KIVY_METRICS_DENSITY="2", KIVY_NO_ARGS="1")
from kivy.config import Config
Config.set("graphics", "width", "800"); Config.set("graphics", "height", "1720")
from kivy.clock import Clock
from cropdata.ui.app import CropDataApp
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
PASOS = [("resumen", "Resumen", {}, 1), ("resumen2", "Resumen", {}, 0), ("gdd", "Clima", {"var": "gdd"}, 1),
         ("lluvia", "Clima", {"var": "pp"}, 1), ("temp", "Clima", {"var": "tm"}, 1), ("vpd", "Clima", {"var": "vpd"}, 1),
         ("suelo", "Clima", {"var": "hs"}, 1), ("ndvi", "NDVI", {}, 1), ("ndvi2", "NDVI", {}, 0),
         ("cosecha", "Cosecha", {}, 1), ("cosecha2", "Cosecha", {"resp": "kg"}, 0)]
app = CropDataApp()
def paso(i):
    if i == len(PASOS):
        return app.stop()
    n, v, at, y = PASOS[i]
    app.registros = []
    for k, x in at.items(): setattr(app, k, x)
    bar = app.root.children[0]
    for it in list(bar.children):
        if it.ids.label_container.children[0].text == v:
            bar.set_active_item(it)
            break
    app.sm.current = v; app.pintar()
    sv = app.sm.get_screen(v).children[0]
    Clock.schedule_once(lambda *_: setattr(sv, "scroll_y", y), .4)
    def foto(*_):
        app.root.export_to_png(str(out / f"{n}.png")); paso(i + 1)
    Clock.schedule_once(foto, 1.1)
app.bind(on_start=lambda *_: Clock.schedule_once(lambda *_: paso(0), 1))
app.run()
