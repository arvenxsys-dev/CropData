[app]
title = CropData
package.name = cropdata
package.domain = cl.arvenx
version.regex = __version__ = "(.*)"
version.filename = %(source.dir)s/cropdata/__init__.py

source.dir = .
source.include_exts = py,png,json
source.exclude_dirs = tests, tools, .github, .git, bin, .buildozer

# KivyMD 2.0 pide materialyoucolor >= 3.0.3; la receta de p4a trae 2.0.10, por eso va fijada.
# Python 3.13: Kivy 2.3.1 se compila con un Cython anterior a 3.14, que es la versión por defecto de p4a.
requirements = python3==3.13.11,hostpython3==3.13.11,kivy,kivymd==2.0.0,materialyoucolor==3.1.2,materialshapes==1.2,asynckivy==0.6.4,asyncgui==0.6.3,pillow,kivy_garden.mapview==1.0.6,requests,urllib3,idna,certifi,charset_normalizer,filetype

icon.filename = %(source.dir)s/recursos/icono.png
icon.adaptive_foreground.filename = %(source.dir)s/recursos/icono_frente.png
icon.adaptive_background.filename = %(source.dir)s/recursos/icono_fondo.png
presplash.filename = %(source.dir)s/recursos/inicio.png
android.presplash_color = #060c22

orientation = portrait
fullscreen = 0
android.permissions = android.permission.INTERNET
# API 35 obliga a dibujar bajo la barra de estado; 34 la respeta.
android.api = 34
android.minapi = 24
android.archs = arm64-v8a
android.allow_backup = True
android.accept_sdk_license = True
# Deben existir aquí para que el flujo de GitHub pueda cambiarlas con variables APP_ANDROID_*.
android.sdk_path =
android.skip_update = False
# Widget de pantalla de inicio (Java nativo, recursos y su registro en el manifiesto)
android.add_src = nativo/java
android.add_resources = nativo/res
p4a.hook = tools/p4a_widget.py
p4a.branch = v2026.05.09

[buildozer]
log_level = 2
warn_on_root = 0
