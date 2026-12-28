# CropData

App KivyMD que compara el clima de cinco temporadas (mayo–abril) en Malalhue, Los Ríos,
con el rendimiento y la precocidad de la frambuesa. Estado: **prototipo**, sin APK.

```bash
pip install -r requirements.txt
python main.py
```

- `cropdata/indicadores.py`: cálculos agroclimáticos (DPV, ET0 FAO-56, grados día, horas frío). Umbrales en `PARAMETROS`.
- `cropdata/modelo.py`: comparación con la normal 1991–2020 y contraste con cosechas.
- `cropdata/ui/`: pantallas y gráficos.
- `cropdata/data/`: datos reales precalculados (ERA5-Land, ERA5, Sentinel-2).
- `tools/`: descarga de datos y capturas. Requiere `numpy omfiles s3fs rasterio matplotlib`.
- Pruebas: `python -m unittest tests.test_indicadores`

Regenerar datos:

```bash
python tools/descargar_clima_aws.py -39.533 -72.517 1991 clima.npz
python tools/descargar_ndvi_aws.py -39.533 -72.517 6000 2021-05 2026-12 ndvi.npz
python tools/generar_demo.py clima.npz -39.533 -72.517 146 337 ndvi.npz
```

Limitaciones: los datos de clima son de reanálisis, no de estación. La temperatura se corrige de 337 m
(celda) a 146 m (Malalhue) con 6,5 °C/km. Las cosechas incluidas son ejemplos inventados.

Datos: Copernicus Climate Change Service (ERA5/ERA5-Land) vía Open-Meteo (CC BY 4.0);
Copernicus Sentinel-2 vía Element 84 / AWS.
