"""Paso propio de python-for-android: registra el widget de pantalla de inicio en el AndroidManifest.

python-for-android no tiene una opción para agregar un <receiver>, así que se agrega aquí, después de que
build.py escribe el manifiesto y antes de que gradle arme el APK. El código Java y los recursos entran por
android.add_src y android.add_resources del buildozer.spec.
"""
RECEPTOR = """
        <receiver android:name="cl.arvenx.cropdata.CropWidget" android:exported="false" android:label="CropData">
            <intent-filter>
                <action android:name="android.appwidget.action.APPWIDGET_UPDATE" />
            </intent-filter>
            <meta-data android:name="android.appwidget.provider" android:resource="@xml/cropdata_widget_info" />
        </receiver>
"""


def _parchar(ruta):
    with open(ruta, encoding="utf-8") as f:
        s = f.read()
    if "cl.arvenx.cropdata.CropWidget" in s:
        return
    i = s.rindex("</application>")
    with open(ruta, "w", encoding="utf-8") as f:
        f.write(s[:i] + RECEPTOR + s[i:])
    print("CropData: widget agregado a", ruta)


def after_apk_build(toolchain):
    import os
    for ruta in ("src/main/AndroidManifest.xml", "AndroidManifest.xml"):
        if os.path.exists(ruta):
            _parchar(ruta)
