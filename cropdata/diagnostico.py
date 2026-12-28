"""Registro de cierres: deja en el teléfono la causa del último cierre para poder mostrarla y copiarla."""
import faulthandler
import json
import sys
import threading
import traceback
from datetime import datetime
from pathlib import Path

from . import __version__

MOTIVOS = {2: "terminada por una señal", 3: "falta de memoria", 4: "error de Java", 5: "error nativo",
           6: "dejó de responder", 7: "error al iniciar", 9: "uso excesivo de recursos"}
_carpeta = None
_nativo = None


def iniciar(carpeta):
    """Lee lo que dejó la ejecución anterior y empieza a registrar esta. Devuelve el informe o ''."""
    global _carpeta, _nativo
    _carpeta = Path(carpeta)
    partes = []
    for n in ("cierre_python.txt", "cierre_nativo.txt"):
        f = _carpeta / n
        try:
            t = f.read_text(encoding="utf-8", errors="replace").strip()
            if t:
                partes.append(t[-6000:])
            f.unlink()
        except OSError:
            pass
    try:
        partes += _salidas_android()
    except Exception:  # el diagnóstico nunca debe impedir que la app abra
        pass
    try:
        _nativo = open(_carpeta / "cierre_nativo.txt", "w", encoding="utf-8")
        faulthandler.enable(_nativo, all_threads=True)
    except (OSError, ValueError, RuntimeError):
        pass
    sys.excepthook = lambda *e: anotar(e)
    threading.excepthook = lambda a: anotar((a.exc_type, a.exc_value, a.exc_traceback))
    return "\n\n".join([_equipo()] + partes) if partes else ""


def anotar(e):
    """Agrega una excepción (tipo, valor, traza) al registro."""
    t = "".join(traceback.format_exception(*e))
    sys.stderr.write(t)
    try:
        with open(_carpeta / "cierre_python.txt", "a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}\n{t}\n")
    except (OSError, TypeError):
        pass


def _equipo():
    s = f"CropData {__version__}, Python {sys.version.split()[0]}"
    try:
        from jnius import autoclass
        b, v = autoclass("android.os.Build"), autoclass("android.os.Build$VERSION")
        s += f", {b.MANUFACTURER} {b.MODEL}, Android {v.RELEASE}"
    except Exception:
        pass
    return s


def _salidas_android():
    """Motivos de cierre que guarda Android 11 o superior, solo los que aún no se han mostrado."""
    from jnius import autoclass
    if autoclass("android.os.Build$VERSION").SDK_INT < 30:
        return []
    act = autoclass("org.kivy.android.PythonActivity").mActivity
    lista = act.getSystemService("activity").getHistoricalProcessExitReasons(None, 0, 5)
    visto = _carpeta / "ultimo_cierre.json"
    try:
        desde = json.loads(visto.read_text())
    except (OSError, ValueError):
        desde = 0
    out, nuevo = [], desde
    for i in range(lista.size()):
        x = lista.get(i)
        t, r = x.getTimestamp(), x.getReason()
        nuevo = max(nuevo, t)
        if t > desde and r in MOTIVOS:
            out.append(f"{datetime.fromtimestamp(t / 1000):%Y-%m-%d %H:%M:%S} Android: {MOTIVOS[r]} "
                       f"(motivo {r}, estado {x.getStatus()}, memoria {x.getPss() // 1024} MB). {x.getDescription() or ''}")
    visto.write_text(json.dumps(nuevo))
    return out
