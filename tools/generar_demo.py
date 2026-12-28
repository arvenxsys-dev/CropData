"""Convierte los .npz descargados en los JSON que usa la app.
Uso: python tools/generar_demo.py clima.npz LAT LON ALT ALT_CELDA [ndvi_*.npz ...]"""
import json, sys
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cropdata import indicadores as I

z = np.load(sys.argv[1]); LAT, LON, ALT, ALT_CELDA = map(float, sys.argv[2:6])
DATA = Path(__file__).resolve().parents[1] / "cropdata" / "data"
UTC = -4  # hora estándar de Chile continental, fija todo el año
d0 = date(1991, 5, 1)
off = int(np.datetime64(d0.isoformat() + "T00", "h").astype(int)) - int(z["inicio"]) - UTC
s = {k: z[k] for k in ("t", "td", "pp", "rs")}; DT = 0.0065 * (ALT_CELDA - ALT)  # gradiente estándar: lleva la celda a la altitud del predio
s["t"] = s["t"] + DT; s["td"] = s["td"] + DT
s["u"] = np.hypot(z["u"], z["v"])
nd = int((np.where(np.isfinite(sum(s.values())))[0][-1] + 1 - off) // 24)
m = {k: a[off:off + nd * 24].astype(float).reshape(nd, 24).tolist() for k, a in s.items()}
hs = z["hs"][off:off + nd * 24].reshape(nd, 24).mean(1)
temp = defaultdict(list)
for i in range(nd):
    f = d0 + timedelta(i)
    d = I.resumir_dia(f, {k: m[k][i] for k in m}, LAT, ALT)
    d["hs"] = float(hs[i]) * 100
    temp[I.temporada_de(f)].append({k: (round(v, 3) if isinstance(v, float) else v) for k, v in d.items()})
normal = [temp[y] for y in range(1991, 2021)]
ind = [I.indicadores(x) for x in normal]
ref = {k: {"media": float(np.mean([i[k] for i in ind])), "de": float(np.std([i[k] for i in ind], ddof=1))} for k in ind[0]}
# promedio diario de la normal, sin 29-feb
acc = defaultdict(lambda: defaultdict(list))
for t in normal:
    for d in t:
        if d["f"][5:] != "02-29":
            for k, v in d.items():
                if k != "f": acc[d["f"][5:]][k].append(v)
orden = [(date(2001, 5, 1) + timedelta(i)).isoformat()[5:] for i in range(365)]
nd_ = [{"f": f, **{k: round(float(np.mean(v)), 3) for k, v in acc[f].items()}} for f in orden]
json.dump({"lat": LAT, "lon": LON, "alt": ALT, "normal": ref, "normal_diaria": nd_,
           "temporadas": {str(y): temp[y] for y in range(2021, max(temp) + 1)}},
          open(DATA / "clima.json", "w"), separators=(",", ":"))
print(nd, "dias, hasta", temp[max(temp)][-1]["f"])
meta = np.mean([dict((f[5:], a) for f, a in I.gdd_acumulado(t))["12-15"] for t in normal]); print("meta GDD 15-dic", meta)
for k in ref:
    print(f"{k:22s} {ref[k]['media']:8.1f} ±{ref[k]['de']:6.1f} |", *[f"{I.indicadores(temp[y])[k]:8.1f}" for y in range(2021, 2026)])
print("fecha meta", *[I.fecha_gdd(temp[y], meta) for y in range(2021, 2027)])

if len(sys.argv) > 6:
    fe, nv = [], []
    for a in sorted(sys.argv[6:]):
        q = np.load(a); fe += list(q["fechas"]); nv.append(q["ndvi"])
    nv = np.concatenate(nv); o = np.argsort(fe); fe = [fe[i] for i in o]; nv = nv[o]
    p10 = np.nanpercentile(nv, 10, axis=0); med = np.nanmedian(nv, axis=0)
    campo = (p10 < 0.6) & (med > 0.3)  # abierto: excluye bosque siempre verde, agua y urbano
    print("campo", campo.mean())
    pts = []
    for f, a in zip(fe, nv):
        v = a[campo]; ok = np.isfinite(v)
        if ok.mean() > 0.7:
            pts.append([f"{f[:4]}-{f[4:6]}-{f[6:]}", *[round(float(x), 3) for x in np.percentile(v[ok], (50, 25, 75))]])
    # Caídas bruscas y aisladas (>0,12 bajo ambos vecinos) son niebla o nube no detectada
    while True:
        malo = [i for i in range(len(pts)) if pts[i][1] < 0.3 or 0 < i < len(pts) - 1
                and pts[i][1] < min(pts[i - 1][1], pts[i + 1][1]) - 0.12]
        if not malo: break
        print("descartadas", [pts[i][:2] for i in malo]); pts = [p for i, p in enumerate(pts) if i not in malo]
    json.dump({"puntos": pts, "bb": q["bb"].tolist()}, open(DATA / "ndvi.json", "w"))
    print(len(pts), "fechas"); 
    for y in range(2021, 2027):
        print(y, [(m, round(float(np.mean(w)), 3), len(w)) for m in ("09","10","11","12","01","02","03","04") if (w := [p[1] for p in pts if p[0][:7] == f"{y + (m < '05')}-{m}"])])
    # mapas enero-febrero por temporada, rampa secuencial beige -> verde
    import matplotlib; matplotlib.use("Agg")
    from matplotlib import image, colors
    rampa = colors.LinearSegmentedColormap.from_list("v", ["#f3e7cf", "#b9cf8a", "#4f9a4a", "#0b4a26"])
    for y in range(2021, 2026):
        idx = [i for i, f in enumerate(fe) if f"{y+1}0101" <= f <= f"{y+1}0229"]
        a = np.nanmedian(nv[idx], axis=0)
        im = rampa(np.clip((a - .2) / .7, 0, 1)); im[~np.isfinite(a)] = (.85, .85, .85, 1)
        image.imsave(DATA / "ndvi" / f"{y}.png", np.kron(im, np.ones((2, 2, 1))))
