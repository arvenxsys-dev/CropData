"""Serie NDVI Sentinel-2 L2A (bucket público sentinel-cogs) para una ventana cuadrada.

Uso: python tools/descargar_ndvi_aws.py LAT LON LADO_M DESDE HASTA SALIDA.npz
DESDE/HASTA en AAAA-MM. Guarda, por fecha con poca nube, el NDVI a 20 m.
"""
import os, re, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor
os.environ.update(AWS_NO_SIGN_REQUEST="YES", GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
                  GDAL_HTTP_MAX_RETRY="4", GDAL_HTTP_RETRY_DELAY="1", GDAL_CACHEMAX="256")
import numpy as np, rasterio
from rasterio.enums import Resampling
from rasterio.warp import transform
from rasterio.windows import from_bounds

LAT, LON, LADO = float(sys.argv[1]), float(sys.argv[2]), float(sys.argv[3])
DESDE, HASTA, OUT = sys.argv[4], sys.argv[5], sys.argv[6]
TILE = "18HYB"
BASE = "https://sentinel-cogs.s3.us-west-2.amazonaws.com/"
PRE = f"sentinel-s2-l2a-cogs/{TILE[:2]}/{TILE[2]}/{TILE[3:]}/"
(x,), (y,) = transform("EPSG:4326", "EPSG:32718", [LON], [LAT])
m = LADO / 2
BB = (x - m, y - m, x + m, y + m)
N = int(LADO / 20)


def leer_url(u):
    for i in range(4):
        try:
            return urllib.request.urlopen(u, timeout=40).read().decode()
        except Exception:
            if i == 3:
                raise


def listar(ym):
    a, mes = ym
    s = leer_url(f"{BASE}?list-type=2&delimiter=/&prefix={PRE}{a}/{mes}/")
    return [(a, mes, e) for e in re.findall(rf"/(S2._{TILE}_\d+_\d_L2A)/<", s)]


def banda(url, metodo):
    with rasterio.open(url) as d:
        return d.read(1, window=from_bounds(*BB, d.transform), out_shape=(N, N), resampling=metodo,
                      boundless=False)


def escena(t):
    a, mes, e = t
    raiz = f"{BASE}{PRE}{a}/{mes}/{e}/"
    try:
        scl = banda(raiz + "SCL.tif", Resampling.nearest)
        ok = np.isin(scl, (4, 5, 6))  # vegetación, suelo, agua
        if ok.mean() < 0.5:
            return None
        r = banda(raiz + "B04.tif", Resampling.average).astype("f4")
        n = banda(raiz + "B08.tif", Resampling.average).astype("f4")
        # El metadato boa_offset_applied viene errado en varias escenas de 2025, así que
        # el desfase de +1000 se detecta en los datos: rojo mínimo sobre vegetación.
        veg = r[scl == 4]
        off = 1000.0 if veg.size and np.percentile(veg, 1) > 900 else 0.0
        r, n = np.clip(r - off, 1, None), np.clip(n - off, 1, None)
        nd = np.where(ok, (n - r) / (n + r), np.nan).astype("f4")
        return e.split("_")[2], nd, off
    except Exception as ex:
        return f"{e}: {ex!r}"


y0, m0 = map(int, DESDE.split("-")); y1, m1 = map(int, HASTA.split("-"))
meses = [(a, b) for a in range(y0, y1 + 1) for b in range(1, 13) if (y0, m0) <= (a, b) <= (y1, m1)]
with ThreadPoolExecutor(16) as ex:
    esc = {}
    for l in ex.map(listar, meses):
        for a, b, e in l:
            esc[e.split("_")[2]] = (a, b, e)  # si hay reproceso, queda el último
    res = list(ex.map(escena, sorted(esc.values(), key=lambda t: t[2].split("_")[2])))
err = [r for r in res if isinstance(r, str)]
ok = [r for r in res if isinstance(r, tuple)]
print(len(esc), "escenas,", len(ok), "utiles,", len(err), "errores", err[:3])
print(sorted({r[2] for r in ok}))
np.savez_compressed(OUT, fechas=np.array([r[0] for r in ok]), ndvi=np.stack([r[1] for r in ok]), bb=BB)
