#!/usr/bin/env bash
# Instala y abre el APK en el emulador conectado. Falla si la app se cierra.
set -u
APK=$1; PKG=cl.arvenx.cropdata
mkdir -p prueba
adb install -r "$APK" || exit 1
adb logcat -c
adb shell monkey -p "$PKG" -c android.intent.category.LAUNCHER 1 >/dev/null

foto() {  # guarda la captura y la deja en el registro como base64 reducido
  adb exec-out screencap -p > "prueba/$1.png"
  python3 -c "import sys; from PIL import Image; i = Image.open(sys.argv[1] + '.png').convert('RGB'); i.thumbnail((360, 800)); i.save(sys.argv[1] + '.jpg', quality=60)" "prueba/$1"
  echo "FOTO $1 $(base64 -w0 "prueba/$1.jpg")"
}
tocar() {  # coordenadas en milésimas de la pantalla
  read -r W H < <(adb shell wm size | tail -1 | sed 's/.*: //; s/x/ /' | tr -d '\r')
  adb shell input tap $((W * $1 / 1000)) $((H * $2 / 1000)); sleep "$3"
}
sleep 45; foto inicio
tocar 300 940 5; foto clima
tocar 500 940 5; foto pronostico
tocar 700 940 5; foto ndvi
tocar 900 940 5; foto cosecha
tocar 270 75 12; foto mapa
tocar 500 480 4; foto punto      # elige otro punto del mapa
tocar 500 935 30; foto analisis  # "Analizar este lugar": baja clima y pronóstico
tocar 500 940 5; foto pronostico2
adb shell input swipe 500 1700 500 500 400; sleep 3; foto modelos
grep_punto=$(adb logcat -d | grep -oE "archive\?latitude=[-0-9.]+&longitude=[-0-9.]+" | tail -1); echo "PUNTO CONSULTADO $grep_punto"
VIVO=$(adb shell pidof "$PKG" | tr -d '\r')
adb logcat -d > prueba/logcat.txt
echo "=== registro de python"; grep -E " python +:|AndroidRuntime|FATAL|DEBUG +:" prueba/logcat.txt | grep -v extracting | tail -150
[ -n "$VIVO" ] && echo "RESULTADO: la app sigue abierta (pid $VIVO)" || { echo "RESULTADO: la app se cerró"; exit 1; }
grep -E " python +:.*Traceback" prueba/logcat.txt | grep -v mtdev && echo "AVISO: hubo trazas de error"
exit 0
