"""Recorre pantallas dibujando cada cuadro. Uso: xvfb-run python tools/probar_estres.py estados|toques|gestos [semilla]"""
import faulthandler, os, random, sys, tempfile, time, traceback
from pathlib import Path
faulthandler.enable()
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.update(KIVY_NO_ARGS="1", XDG_CONFIG_HOME=tempfile.mkdtemp(), KIVY_METRICS_DENSITY="1")
from kivy.config import Config
Config.set("graphics", "width", "400"); Config.set("graphics", "height", "860"); Config.set("graphics", "maxfps", "0")
from kivy.base import EventLoop
import kivy.graphics

# Ningún widget puede crear un FBO: el del efecto de onda de KivyMD cierra la app en GPU Adreno (KivyMD #1900)
FBOS = []


class FboVigilado(kivy.graphics.Fbo):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        FBOS.append("".join(traceback.format_stack(limit=9)))


kivy.graphics.Fbo = FboVigilado
from kivy.clock import Clock
from kivy.core.window import Window
from cropdata.cultivos import CULTIVOS
from cropdata.modelo import PROM
from cropdata.ui.app import VARIABLES, Boton, CropDataApp

from kivy.input.motionevent import MotionEvent


class Toque(MotionEvent):
    def __init__(self, x, y):
        super().__init__("prueba", 99, {"x": x / Window.width, "y": y / Window.height}, is_touch=True, type_id="touch")

    def depack(self, a):
        self.sx, self.sy, self.profile = a["x"], a["y"], ["pos"]
        super().depack(a)

    def tocar(self):
        EventLoop.post_dispatch_input("begin", self); EventLoop.post_dispatch_input("end", self)


CropDataApp.actualizar_pron = CropDataApp.actualizar_clima = lambda self: None  # sin red
app, fallas, modo = CropDataApp(), {}, sys.argv[1]
random.seed(int(sys.argv[2]) if len(sys.argv) > 2 else 1)


FIN = time.time() + float(os.environ.get("SEGUNDOS", 50))


def cuadros(n=2):
    for _ in range(n):
        EventLoop.idle()


def probar(nombre, f):
    try:
        f(); cuadros()
    except Exception:
        t = traceback.format_exc().strip().splitlines()
        fallas.setdefault((t[-1], t[-3].strip()), []).append(nombre)


def lugar_real():
    """Otro lugar: mismos datos, sin ser la muestra."""
    return {**app.demo, "nombre": "Punto elegido", "lat": -39.6, "lon": -72.3}


def estados():
    n = 0
    casos = [(v, var) for v in app.vistas for var in (VARIABLES.values() if v == "Clima" else ("gdd",))]
    while time.time() < FIN:
        app.lugar = random.choice((app.demo, lugar_real()))
        app.clave = random.choice(list(CULTIVOS))
        app.sel = random.choice(app.m.anios)
        app.contra = random.choice([PROM] + [a for a in app.m.anios if a != app.sel])
        app.resp = random.choice(("inicio", "kg"))
        app.panel, app.paso = random.random() < .4, random.choice((1, 3))
        app.detalle, app.capa_mapa = random.random() < .6, random.choice(("vv", "t", "pp", "nu"))
        app.modo_tabla, app.modelo_pron = random.choice(list(app.MODOS)), random.choice(list(app.pron["modelos"]))
        c = app.cultivo(); app.m.fijar_cultivo(c["tb"], c["tu"], c["ref"])
        for v, app.var in random.sample(casos, 4):
            n += 1
            probar((app.lugar["nombre"], app.clave, app.sel, app.contra, v, app.var), lambda: app.ir(v))
    return n


def toques():
    """Toca pestañas, temporadas y botones al azar, a veces varios en el mismo cuadro."""
    i = 0
    while time.time() < FIN:
        i += 1
        def f():
            for _ in range(random.choice((1, 1, 2, 3))):
                b = random.choice(app.barra.children) if random.random() < .8 else random.choice([w for w in app.raiz.walk() if isinstance(w, Boton)])
                Toque(*b.to_window(*b.center)).tocar()
        probar(("toque", i), f)
    return i


def gestos():
    """Dedos de verdad: presiones con duración, arrastres e inercia, y dos toques superpuestos."""
    vivos, i = [], 0
    ev = lambda tipo, t: EventLoop.post_dispatch_input(tipo, t)
    while time.time() < FIN:
        i += 1

        def f():
            if len(vivos) < 2 and random.random() < .6:
                if random.random() < .6:
                    b = random.choice(app.barra.children)
                    x, y = b.to_window(*b.center)
                    pasos = [(random.uniform(-3, 3), random.uniform(-3, 3)) for _ in range(random.randint(0, 5))]
                else:
                    x, y = random.uniform(20, 380), random.uniform(100, 840)
                    dy = random.uniform(-90, 90)
                    pasos = [(0, dy)] * random.randint(0, 5)
                t = Toque(x, y); ev("begin", t); vivos.append((t, pasos))
            for v in list(vivos):
                t, pasos = v
                if pasos:
                    dx, dy = pasos.pop()
                    t.move({"x": t.sx + dx / Window.width, "y": t.sy + dy / Window.height}); ev("update", t)
                else:
                    vivos.remove(v); ev("end", t)
        probar(("gesto", i, app.sm.current), f)
        for w in Window.children[:]:
            if w is not app.root and random.random() < .1:
                w.dismiss()
    return i


def correr(*_):
    n = {"estados": estados, "toques": toques, "gestos": gestos}[modo]()
    for (e, d), l in fallas.items():
        print("FALLA", len(l), "veces:", e, "|", d, "| ej.", l[0], flush=True)
    if FBOS:
        print("FBO creados:", len(FBOS), "p. ej.", FBOS[0])
        fallas["fbo"] = FBOS
    print("TOTAL", n, "pasos,", len(fallas), "fallas distintas", flush=True)
    app.stop()


app.bind(on_start=lambda *_: Clock.schedule_once(correr, .5))
app.run()
sys.exit(bool(fallas))
