"""Descarga la serie horaria de un punto desde el bucket público de Open-Meteo (AWS).

Es la misma base ERA5 / ERA5-Land que entrega la API de Open-Meteo que usa la app;
sirve para generar los datos de demostración sin pasar por la API.
Uso: python tools/descargar_clima_aws.py LAT LON ANIO_INICIO SALIDA.npz
"""
import sys, time
from concurrent.futures import ThreadPoolExecutor
import fsspec, numpy as np, omfiles

LAT, LON, Y0, OUT = float(sys.argv[1]), float(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
BLOQUE = 504  # horas por archivo chunk_N
VARS = {
    "t": ("copernicus_era5_land", "temperature_2m", 0.1),
    "td": ("copernicus_era5_land", "dew_point_2m", 0.1),
    "hs": ("copernicus_era5_land", "soil_moisture_7_to_28cm", 0.1),
    "ts": ("copernicus_era5_land", "soil_temperature_7_to_28cm", 0.1),
    "pp": ("copernicus_era5", "precipitation", 0.25),
    "rs": ("copernicus_era5", "shortwave_radiation", 0.25),
    "u": ("copernicus_era5", "wind_u_component_10m", 0.25),
    "v": ("copernicus_era5", "wind_v_component_10m", 0.25),
}
fs = fsspec.filesystem("s3", anon=True)
INI = int(np.datetime64(f"{Y0}-01-01T00", "h").astype(int))
FIN = int(np.datetime64("now", "h").astype(int))
serie = {k: np.full(FIN - INI, np.nan, "f4") for k in VARS}


def leer(tarea):
    k, archivo, h0 = tarea
    dom, var, paso = VARS[k]
    for intento in range(4):
        try:
            r = omfiles.OmFileReader.from_fsspec(fs, f"openmeteo/data/{dom}/{var}/{archivo}")
            a = r[round((LAT + 90) / paso), round((LON + 180) / paso), :]
            break
        except FileNotFoundError:
            return f"falta {k} {archivo}"
        except Exception as e:  # red inestable
            if intento == 3:
                return f"error {k} {archivo}: {e!r}"
            time.sleep(2 ** intento)
    i0 = h0 - INI
    a = a[max(0, -i0):]
    i0 = max(i0, 0)
    n = min(len(a), len(serie[k]) - i0)
    serie[k][i0:i0 + n] = np.where(np.isfinite(a[:n]), a[:n], serie[k][i0:i0 + n])


tareas = []
for k in VARS:
    for y in range(Y0, 2022):
        tareas.append((k, f"year_{y}.om", int(np.datetime64(f"{y}-01-01T00", "h").astype(int))))
    for c in range(904, FIN // BLOQUE + 1):
        tareas.append((k, f"chunk_{c}.om", c * BLOQUE))
with ThreadPoolExecutor(24) as ex:
    avisos = [x for x in ex.map(leer, tareas) if x]
print("\n".join(avisos[:20]), len(avisos), "avisos")
for k, a in serie.items():
    ok = np.isfinite(a)
    print(k, f"{100*ok.mean():.1f}% completo", float(np.nanmin(a)), float(np.nanmax(a)),
          "ultimo", np.datetime64(INI + int(np.where(ok)[0][-1]), "h"))
np.savez_compressed(OUT, inicio=INI, **serie)
