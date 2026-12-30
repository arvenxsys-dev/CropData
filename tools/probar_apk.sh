#!/usr/bin/env bash
# Instala y abre el APK en el emulador conectado. Falla si la app se cierra.
set -u
APK=$1; PKG=cl.arvenx.cropdata
mkdir -p prueba
adb install -r "$APK" || exit 1
adb shell settings put global hide_error_dialogs 1  # avisos del emulador que tapan la app
adb logcat -c
COLOR_MAL=0
adb logcat -G 16M || true
adb shell monkey -p "$PKG" -c android.intent.category.LAUNCHER 1 >/dev/null

cerrar_avisos() {  # el emulador recién encendido a veces muestra "Pixel Launcher no responde" sobre la app
  local b
  adb shell uiautomator dump /sdcard/v.xml >/dev/null 2>&1 || return 0
  b=$(adb shell cat /sdcard/v.xml | tr '>' '\n' | grep -E 'text="(Wait|Esperar)"' | grep -oE 'bounds="\[[0-9]+,[0-9]+\]\[[0-9]+,[0-9]+\]"' | head -1 | grep -oE '[0-9]+')
  if [ -n "$b" ]; then
    set -- $b
    echo "AVISO DEL SISTEMA cerrado"
    adb shell input tap $(( ($1 + $3) / 2 )) $(( ($2 + $4) / 2 )); sleep 2
  fi
}

foto() {  # guarda la captura y la deja en el registro como base64 reducido
  cerrar_avisos
  adb exec-out screencap -p > "prueba/$1.png"
  python3 -c "import sys; from PIL import Image; i = Image.open(sys.argv[1] + '.png').convert('RGB'); i.thumbnail((360, 800)); i.save(sys.argv[1] + '.jpg', quality=60)" "prueba/$1"
  echo "FOTO $1 $(base64 -w0 "prueba/$1.jpg")"
}
tocar() {  # coordenadas en milésimas de la pantalla
  cerrar_avisos
  read -r W H < <(adb shell wm size | tail -1 | sed 's/.*: //; s/x/ /' | tr -d '\r')
  adb shell input tap $((W * $1 / 1000)) $((H * $2 / 1000)); sleep "$3"
}
sleep 45; foto inicio
tocar 300 940 9; foto clima
tocar 500 940 9; tocar 500 940 6; foto pronostico  # dos toques: el primero puede caer durante un cambio de pestaña
echo "=== errores al abrir Pronóstico"; adb logcat -d | grep -E " python +:" | grep -A25 "Traceback" | grep -v mtdev | cut -c30-260 | head -60
tocar 700 940 9; foto ndvi
tocar 900 940 9; foto cosecha
tocar 270 75 12; foto mapa
tocar 500 480 4; foto punto      # elige otro punto del mapa
tocar 500 935 30; foto analisis  # "Analizar este lugar": baja clima y pronóstico
tocar 500 940 9; tocar 500 940 6; foto pronostico2
adb shell input swipe 950 1800 450 1800 300; sleep 3; foto horas  # deslizar las horas
tocar 700 888 3; foto modelos  # despliega las opciones de la barra
tocar 700 888 2                   # vuelve a plegar las opciones
tocar 930 503 4; foto mapa_clima  # la X cierra el detalle: mapa del tiempo con partículas
python3 - prueba/mapa_clima.png <<'COLOR' || COLOR_MAL=1
import sys
from PIL import Image
im = Image.open(sys.argv[1]).convert("RGB"); w, h = im.size
p = [im.getpixel((int(w * x), int(h * y))) for x in (.25, .38, .65) for y in (.15, .21, .27)]
gris = sum(abs(r - g) + abs(g - b) < 12 for r, g, b in p)
print("COLOR del mapa", p[:3], "puntos grises", gris, "de", len(p))
sys.exit(1 if gris > 3 else 0)
COLOR
tocar 930 200 3; foto capa_temp   # capa de temperatura
grep_punto=$(adb logcat -d | grep -oE "archive\?latitude=[-0-9.]+&longitude=[-0-9.]+" | tail -1); echo "PUNTO CONSULTADO $grep_punto"

# Golpeteo: cambia de pestaña muchas veces, a ritmo de dedo rápido, y mira si el proceso cambia o muere
estres() {
  cerrar_avisos
  local antes despues; antes=$(adb shell pidof "$PKG" | tr -d '\r')
  adb shell "for i in 1 2 3 4 5 6 7 8 9 10 11 12; do for x in 30 50 70 90 10 70 30 90 50 10; do input swipe \$(( $W * x / 100 )) $((H * 94 / 100)) \$(( $W * x / 100 + 6 )) $((H * 94 / 100)) 90; done; done" 2>/dev/null
  sleep 6; despues=$(adb shell pidof "$PKG" | tr -d '\r')
  adb shell dumpsys meminfo "$PKG" | grep -E "TOTAL PSS|TOTAL:" | head -1 | sed "s/^/MEMORIA $1 /"
  if [ -n "$antes" ] && [ "$antes" = "$despues" ]; then echo "ESTRES $1: resiste"; else echo "ESTRES $1: SE CERRÓ (pid $antes -> $despues)"; ESTRES_MAL=1; adb shell monkey -p "$PKG" -c android.intent.category.LAUNCHER 1 >/dev/null; sleep 30; fi
}
ESTRES_MAL=0; COLOR_MAL=${COLOR_MAL:-0}
estres "lugar nuevo"; estres "segunda vuelta"
adb shell run-as "$PKG" touch files/probar_widget || echo "WIDGET: no se pudo marcar la prueba"
adb shell am force-stop "$PKG"; adb shell monkey -p "$PKG" -c android.intent.category.LAUNCHER 1 >/dev/null; sleep 30
estres "recien abierta"; foto final
echo "=== widget"
adb shell dumpsys appwidget | grep -i "cl.arvenx.cropdata" | head -3 | sed 's/^/WIDGET registrado: /' || true
adb shell dumpsys appwidget | grep -qi "cropdata/.CropWidget\|cropdata.CropWidget" || { echo "WIDGET: Android no lo registró"; WIDGET_MAL=1; }
adb logcat -d | grep -E "WIDGET|CropWidget" | tail -5
adb exec-out run-as "$PKG" cat files/widget.png > prueba/widget.png 2>/dev/null || true
if python3 -c "import sys; from PIL import Image; Image.open('prueba/widget.png').verify()" 2>/dev/null; then
  python3 -c "from PIL import Image; i = Image.open('prueba/widget.png').convert('RGB'); i.thumbnail((720, 400)); i.save('prueba/widget.jpg', quality=80)"
  echo "FOTO widget $(base64 -w0 prueba/widget.jpg)"
else echo "WIDGET: no se dibujó"; WIDGET_MAL=1; fi
echo "=== cierre del sistema"; adb logcat -d -b crash | tail -120
adb shell dumpsys activity exit-info "$PKG" 2>/dev/null | grep -E "reason=|description=|pss=|timestamp=" | head -12

# Si dos pestañas seguidas se ven iguales, los toques no llegaron y la prueba no vale
python3 - <<'PY' || ESTRES_MAL=1
from PIL import Image, ImageChops, ImageStat
v = [Image.open(f"prueba/{n}.jpg").convert("L") for n in ("inicio", "clima", "pronostico", "ndvi", "cosecha", "mapa")]
d = [ImageStat.Stat(ImageChops.difference(a, b)).mean[0] for a, b in zip(v, v[1:])]
print("TOQUES", "válidos" if min(d) > 2 else "NO LLEGARON", [round(x, 1) for x in d])
raise SystemExit(min(d) <= 2)
PY
[ -n "$grep_punto" ] || { echo "ANALISIS: no se consultó el lugar elegido"; ESTRES_MAL=1; }

VIVO=$(adb shell pidof "$PKG" | tr -d '\r')
adb logcat -d > prueba/logcat.txt
echo "=== registro de python"; grep -E " python +:|AndroidRuntime|FATAL|DEBUG +:" prueba/logcat.txt | grep -v extracting | tail -150
[ -n "$VIVO" ] && echo "RESULTADO: la app sigue abierta (pid $VIVO)" || { echo "RESULTADO: la app se cerró"; exit 1; }
grep -E " python +:.*Traceback" prueba/logcat.txt | grep -v mtdev && echo "AVISO: hubo trazas de error"
[ "$COLOR_MAL" = 1 ] && echo "COLOR: el mapa del tiempo quedó gris"
exit $(( ESTRES_MAL || COLOR_MAL || ${WIDGET_MAL:-0} ))
