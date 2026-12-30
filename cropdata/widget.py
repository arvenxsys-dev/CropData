"""Puente con el widget de Android: le deja el lugar y el modelo, y le pide actualizarse.

El widget (nativo/java/.../CropWidget.java) baja su propio pronóstico, así funciona con la app cerrada.
Fuera de Android no hace nada.
"""
import threading

from kivy.utils import platform


def _contexto():
    from jnius import autoclass
    return autoclass("org.kivy.android.PythonActivity").mActivity


def avisar(lugar, modelo, nombre_modelo, altura, paso):
    if platform != "android":
        return
    try:
        ctx = _contexto()
        e = ctx.getSharedPreferences("cropdata_widget", 0).edit()
        e.putString("lat", str(round(lugar["lat"], 4)))
        e.putString("lon", str(round(lugar["lon"], 4)))
        e.putString("nombre", lugar.get("nombre") or "Punto elegido")
        e.putString("modelo", modelo)
        e.putString("nombre_modelo", nombre_modelo)
        e.putString("altura", altura)
        e.putInt("paso", int(paso))
        e.apply()
        from jnius import autoclass
        autoclass("cl.arvenx.cropdata.CropWidget").actualizar(ctx)
    except Exception as ex:  # sin widget en el APK o sin pyjnius: la app sigue igual
        print("Widget no disponible:", repr(ex))


def probar(carpeta):
    """Prueba del emulador: si existe <carpeta>/probar_widget, dibuja el widget en <carpeta>/widget.png."""
    import os
    if platform != "android" or not os.path.exists(os.path.join(carpeta, "probar_widget")):
        return

    def hilo():
        try:
            from jnius import autoclass
            r = autoclass("cl.arvenx.cropdata.CropWidget").dibujar(_contexto(), os.path.join(carpeta, "widget.png"))
            print("WIDGET", r)
        except Exception as ex:
            print("WIDGET error", repr(ex))
    threading.Thread(target=hilo, daemon=True).start()
