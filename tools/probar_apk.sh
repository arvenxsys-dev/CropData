#!/usr/bin/env bash
# Instala y abre el APK en el emulador conectado. Falla si la app se cierra.
set -u
APK=$1; PKG=cl.arvenx.cropdata
mkdir -p prueba
command -v convert >/dev/null || sudo apt-get install -y imagemagick >/dev/null
adb install -r "$APK" || exit 1
adb logcat -c
adb shell monkey -p "$PKG" -c android.intent.category.LAUNCHER 1 >/dev/null

foto() {  # guarda la captura y la deja en el registro como base64 reducido
  adb exec-out screencap -p > "prueba/$1.png"
  convert "prueba/$1.png" -resize 360x -quality 60 "prueba/$1.jpg"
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
VIVO=$(adb shell pidof "$PKG" | tr -d '\r')
adb logcat -d > prueba/logcat.txt
echo "=== registro de python"; grep -E " python +:|AndroidRuntime|FATAL|DEBUG +:" prueba/logcat.txt | tail -150
[ -n "$VIVO" ] && echo "RESULTADO: la app sigue abierta (pid $VIVO)" || { echo "RESULTADO: la app se cerró"; exit 1; }
grep -E " python +:.*Traceback" prueba/logcat.txt | grep -v mtdev && echo "AVISO: hubo trazas de error"
exit 0
