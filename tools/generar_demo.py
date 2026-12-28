"""Genera los datos incluidos en la app para Malalhue.

Uso: python tools/generar_demo.py clima | pronostico | ndvi ARCHIVO.npz...
"""
import json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cropdata import fuentes as F
DATA = Path(__file__).resolve().parents[1] / "cropdata" / "data"
LAT, LON = -39.542, -72.509


def guardar(n, d):
    (DATA / n).write_text(json.dumps(d, separators=(",", ":"), ensure_ascii=False))


def clima():
    d = F.clima(LAT, LON)
    d["dias"] = [{k: round(v, 2) if isinstance(v, float) else v for k, v in x.items()} for x in d["dias"]]
    guardar("malalhue.json", {"nombre": "Malalhue", "detalle": "Los Ríos, Chile", "lat": LAT, "lon": LON, **d})
    print(len(d["dias"]), d["dias"][0]["f"], d["dias"][-1]["f"], "alt", d["alt"])


def pronostico():
    """Lee ECMWF y GFS del bucket público de Open-Meteo y arma una respuesta con el formato de la API."""
    import fsspec, numpy as np, omfiles
    from datetime import datetime, timedelta
    fs = fsspec.filesystem("s3", anon=True)
    leer = lambda p: omfiles.OmFileReader.from_fsspec(fs, "openmeteo/data/" + p)
    hoy = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    t0 = int((hoy - timedelta(7) - datetime(1970, 1, 1)).total_seconds() // 3600) + 4  # 00 h local
    H = 23 * 24
    alt = json.loads((DATA / "malalhue.json").read_text())["alt"]
    horas = {"time": [(datetime(1970, 1, 1) + timedelta(hours=t0 - 4 + i)).strftime("%Y-%m-%dT%H:00") for i in range(H)]}
    confs = {"ecmwf_ifs025": ("ecmwf_ifs025", 3, 104, round((LAT + 90) / .25), round((LON + 180) / .25)),
             "gfs_seamless": ("ncep_gfs013", 1, 481, round((LAT + 89.912125) / (179.82425 / 1535)), round((LON + 180) / .1171875))}
    for m, (dom, paso, bloque, i, j) in confs.items():
        def serie(v):
            n0, n1 = t0 // (paso * bloque), (t0 + H + paso) // (paso * bloque)
            xs, ys = [], []
            for c in range(n0, n1 + 1):
                try:
                    r = leer(f"{dom}/{v}/chunk_{c}.om")
                except FileNotFoundError:
                    continue
                a = r[i, j, :] if len(r.shape) == 3 else r[i * 3072 + j, :]
                ys.append(a); xs.append((np.arange(bloque) + c * bloque) * paso)
            x, y = np.concatenate(xs), np.concatenate(ys).astype(float)
            k = np.isfinite(y)
            return x[k], y[k]
        z = leer(f"{dom}/static/HSURF.om")[i, j]
        q = np.arange(H) + t0
        def interp(v):
            x, y = serie(v)
            return np.interp(q, x, y, left=np.nan, right=np.nan)
        def previo(v):  # valor acumulado o medio de las 'paso' horas anteriores
            x, y = serie(v)
            k = np.searchsorted(x, q)
            return np.where(k < len(x), y[np.minimum(k, len(x) - 1)], np.nan)
        t = interp("temperature_2m") + .0065 * (z - alt)
        hr = np.clip(interp("relative_humidity_2m"), 1, 100)
        g = np.log(hr / 100) + 17.27 * t / (237.3 + t)
        cols = {"temperature_2m": t, "dew_point_2m": 237.3 * g / (17.27 - g), "precipitation": previo("precipitation") / paso,
                "shortwave_radiation": previo("shortwave_radiation"),
                "wind_speed_10m": np.hypot(interp("wind_u_component_10m"), interp("wind_v_component_10m"))}
        for k, a in cols.items():
            horas[f"{k}_{m}"] = [None if not np.isfinite(x) else round(float(x), 2) for x in a]
        print(m, "celda", z, "m;", np.isfinite(t).sum(), "h")
    guardar("pronostico.json", {"emitido": hoy.date().isoformat(), "elevation": alt, "hourly": horas})


def ndvi(archivos):
    import numpy as np
    import matplotlib; matplotlib.use("Agg")
    from matplotlib import image, colors
    fe, nv = [], []
    for a in sorted(archivos):
        q = np.load(a); fe += list(q["fechas"]); nv.append(q["ndvi"])
    nv = np.concatenate(nv); o = np.argsort(fe); fe = [fe[i] for i in o]; nv = nv[o]
    # campo abierto: excluye bosque siempre verde, agua y urbano
    campo = (np.nanpercentile(nv, 10, axis=0) < 0.6) & (np.nanmedian(nv, axis=0) > 0.3)
    pts = []
    for f, a in zip(fe, nv):
        v = a[campo]; ok = np.isfinite(v)
        if ok.mean() > 0.7:
            pts.append([f"{f[:4]}-{f[4:6]}-{f[6:]}", round(float(np.median(v[ok])), 3)])
    # Caídas bruscas y aisladas (>0,12 bajo ambos vecinos) son niebla o nube no detectada
    while True:
        malo = [i for i in range(len(pts)) if pts[i][1] < 0.3 or 0 < i < len(pts) - 1
                and pts[i][1] < min(pts[i - 1][1], pts[i + 1][1]) - 0.12]
        if not malo: break
        print("descartadas", [pts[i] for i in malo]); pts = [p for i, p in enumerate(pts) if i not in malo]
    guardar("ndvi.json", pts)
    rampa = colors.LinearSegmentedColormap.from_list("v", ["#f3e7cf", "#b9cf8a", "#4f9a4a", "#0b4a26"])
    for y in range(2021, 2026):
        idx = [i for i, f in enumerate(fe) if f"{y+1}0101" <= f <= f"{y+1}0229"]
        a = np.nanmedian(nv[idx], axis=0)
        im = rampa(np.clip((a - .2) / .7, 0, 1)); im[~np.isfinite(a)] = (.85, .85, .85, 1)
        image.imsave(DATA / "ndvi" / f"{y}.png", np.kron(im, np.ones((2, 2, 1))))


{"clima": clima, "pronostico": pronostico, "ndvi": lambda: ndvi(sys.argv[2:])}[sys.argv[1]]()
