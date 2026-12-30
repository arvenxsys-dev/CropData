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
        sv = app.sm.get_screen(v).children[0]
        if hasattr(sv, "scroll_y"):
            Clock.schedule_once(lambda *_: setattr(sv, "scroll_y", y), .3)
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


PASOS = [("resumen", ver("Resumen", modo_tabla="basico"), .6), ("resumen2", ver("Resumen", .25), .6), ("resumen3", ver("Resumen", contra=2025), .6), ("ciclo", lambda: app.abrir_ciclo(), .6), ("enero", lambda: (cerrar(), app.elegir_ciclo(1, 12), ver("Resumen")()), 1), ("ciclo_clima", lambda: (ver("Clima", var="pp")(), app.elegir_ciclo(5, 4)), 1), ("gdd", ver("Clima", var="gdd"), .6),
         ("mes", lambda: desplazar(31, 215), .6), ("semana", lambda: desplazar(8, 215), .6), ("umbral", ver("Clima", 0), .6),
         ("lluvia", ver("Clima", var="pp", zoom=(999, None, 320)), .6), ("suelo", ver("Clima", var="hs"), .6),
         ("pron", ver("Pronóstico"), 5), ("mapa_clima", lambda: app.mostrar_detalle(False), 5), ("temp", lambda: app.elegir_capa("t"), 2), ("lluvia_mapa", lambda: (app.elegir_capa("pp"), app.mover_hora(40), app.linea.poner(40)), 2), ("nubes", lambda: (app.elegir_capa("nu"), app.mostrar_detalle(True)), 3), ("panel", ver("Pronóstico", panel=True, capa_mapa="vv"), 1), ("filas", lambda: (app.alternar_fila("st"), app.alternar_fila("ra"), app.alternar_fila("hr"), app.alternar_capas()), 2), ("estilos", lambda: (app.alternar_capas(), app.abrir_estilos()), 1), ("relieve", lambda: (cerrar(), ver("Pronóstico", panel=False, detalle=False)(), app.mostrar_detalle(False), setattr(app, "estilo_p", "relieve"), app.abrir_estilos()), .5), ("relieve2", lambda: (cerrar(), app.mapa_p.__setattr__("map_source", __import__("cropdata.ui.clima_mapa", fromlist=["x"]).FuenteNoche("relieve", cache_dir=str(app.dir / "mapas"))), app.mapa_p.trigger_update(True)), 6), ("atlas", lambda: (app.mapa_p.__setattr__("map_source", __import__("cropdata.ui.clima_mapa", fromlist=["x"]).FuenteNoche("atlas", cache_dir=str(app.dir / "mapas"))), app.mapa_p.trigger_update(True)), 6), ("satelite", lambda: (app.mapa_p.__setattr__("map_source", __import__("cropdata.ui.clima_mapa", fromlist=["x"]).FuenteNoche("satelite", cache_dir=str(app.dir / "mapas"))), app.mapa_p.trigger_update(True)), 6), ("pron1", ver("Pronóstico", panel=False, paso=1, filas_tabla=["t", "st", "pp", "vv", "ra", "dv"], capas_abiertas=True), 1),
         ("agro", ver("Pronóstico", paso=3, modo_tabla="agro"), 1), ("comparar", ver("Pronóstico", modo_tabla="comparar"), 1),
         ("ndvi", ver("NDVI", 0), .6), ("cosecha", ver("Cosecha"), .6),
         ("cultivos", lambda: app.abrir_cultivos(), .6), ("variedades", lambda: (cerrar(), app.abrir_variedades()), .6),
         ("propia", lambda: (cerrar(), app.abrir_propia()), .6), ("origen", lambda: (cerrar(), app.abrir_origen()), .6),
         ("semana7", lambda: (cerrar(), app.abrir_semana()), .6), ("guardados", lambda: (cerrar(), app.abrir_guardados()), .6), ("temas", lambda: (cerrar(), app.abrir_temas()), .6),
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
