# CropData

App KivyMD que compara temporadas de clima (mayo–abril) para frutales en cualquier punto del hemisferio sur,
contra el promedio de las últimas cinco o entre sí. Estado: **prototipo**, con APK de prueba.

```bash
pip install -r requirements.txt
python main.py
```

- `cropdata/cultivos.py`: 12 frutales y sus variedades, con temperatura base, tope y cita. El usuario puede ajustarlos o agregar otras.
- `cropdata/fuentes.py`: Open-Meteo: buscador, clima ERA5 y pronóstico por modelo (ECMWF, ICON, GFS y otros).
- `cropdata/indicadores.py`: DPV, ET0 FAO-56, grados día, horas frío. Umbrales en `PARAMETROS`.
- `cropdata/modelo.py`: comparación entre temporadas, adelanto térmico, proyección y contraste con cosechas.
- `cropdata/ui/`: pantallas, mapa y gráficos. `ventana.py` tiene las vistas que se deslizan (zoom de temporadas y pronóstico por hora) y
  `clima_mapa.py` el mapa del tiempo al estilo de Windy (capas de color, partículas de viento y línea de tiempo).
- `cropdata/data/`: datos reales de Malalhue incluidos para abrir sin conexión.
- `tools/`: descarga de datos y capturas. Requiere `numpy omfiles s3fs rasterio matplotlib`.
- Pruebas: `python -m unittest tests.test_indicadores` y `xvfb-run python tools/probar_toques.py`
- Firma: el secreto de GitHub `FIRMA_APK` mantiene la misma firma entre versiones (`tools/firmar_apk.sh`).
- APK: `.github/workflows/apk.yml` compila y prueba en un emulador (`tools/probar_apk.sh`).

Regenerar los datos incluidos:

```bash
python tools/generar_demo.py clima
python tools/generar_demo.py pronostico   # pronostico.json; grilla.json sale de fuentes.grilla
python tools/validar_estaciones.py
python tools/descargar_ndvi_aws.py -39.533 -72.517 6000 2021-05 2026-12 ndvi.npz
python tools/generar_demo.py ndvi ndvi.npz
```

Limitaciones: el clima es de reanálisis, no de estación; `estaciones.json` guarda su error de temperatura contra
estaciones chilenas (GHCN-Daily, NOAA). El NDVI solo existe para Malalhue. Las cosechas
incluidas son ejemplos inventados. Open-Meteo es gratis solo para uso no comercial.

Datos: Copernicus Climate Change Service (ERA5/ERA5-Land) y modelos nacionales vía Open-Meteo (CC BY 4.0);
Copernicus Sentinel-2 vía Element 84 / AWS; mapas © Esri y colaboradores.
