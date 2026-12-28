#!/usr/bin/env bash
# Firma el APK con la clave fija guardada en el secreto FIRMA_APK ("contraseña:almacén en base64").
# Sin secreto deja la firma de depuración. Nunca imprime la clave.
set -euo pipefail
APK=$1; AQUI=$(cd "$(dirname "$0")/.." && pwd)
if [ -z "${FIRMA_APK:-}" ]; then
  echo "::warning::Sin el secreto FIRMA_APK: este APK no podrá actualizar una instalación anterior."
  exit 0
fi
TMP=$(mktemp -d); trap 'rm -rf "${TMP:?}"' EXIT; umask 077
LIMPIO=$(printf %s "$FIRMA_APK" | tr -d '[:space:]')
export CLAVE_APK=${LIMPIO%%:*}
printf %s "${LIMPIO#*:}" | base64 -d > "$TMP/f.p12" 2>/dev/null || { echo "::error::FIRMA_APK está incompleto: vuelve a copiarlo entero."; exit 1; }
FIRMADOR=${APKSIGNER:-apksigner}
"$FIRMADOR" sign --ks "$TMP/f.p12" --ks-type PKCS12 --ks-key-alias cropdata --ks-pass env:CLAVE_APK --key-pass env:CLAVE_APK "$APK" \
  || { echo "::error::No se pudo firmar: revisa que FIRMA_APK esté copiado entero."; exit 1; }
rm -f "$APK.idsig"
HUELLA=$("$FIRMADOR" verify --print-certs "$APK" 2>/dev/null | sed -n 's/.*certificate SHA-256 digest: //p' | head -1)
[ "$HUELLA" = "$(tr -d '[:space:]' < "$AQUI/recursos/firma.sha256")" ] || { echo "::error::La firma no es la esperada ($HUELLA)."; exit 1; }
echo "APK firmado con la clave fija de CropData ($HUELLA)"
