"""Genera los datos incluidos en la app para Malalhue.

Uso: python tools/generar_demo.py clima | pronostico | ndvi ARCHIVO.npz...
"""
import json, sys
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
    guardar("pronostico.json", F.pronostico(LAT, LON))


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
