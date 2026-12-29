"""Compara ERA5 con estaciones meteorológicas reales de Chile (GHCN-Daily, NOAA).

Uso: python tools/validar_estaciones.py
Baja las mediciones y los mismos ERA5/ERA5-Land que usa la app, ambos de repositorios públicos
en AWS, y guarda el error de temperatura por estación en cropdata/data/estaciones.json.
La lluvia no se compara: en Chile esta red llega incompleta (Pichoy anota 313 mm en todo 2023).
"""
import csv, io, json, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
import fsspec, numpy as np, omfiles

DATA = Path(__file__).resolve().parents[1] / "cropdata" / "data"
GHCN = "https://noaa-ghcn-pds.s3.amazonaws.com/"
D0, D1 = date(2021, 5, 1), date(2026, 4, 30)
ND = (D1 - D0).days + 1
UTC = 4  # hora estándar de Chile
fs = fsspec.filesystem("s3", anon=True)
bajar = lambda u: urllib.request.urlopen(u, timeout=90).read().decode("utf-8", "replace")

vig = {l[:11] for l in bajar(GHCN + "ghcnd-inventory.txt").splitlines() if l[:2] == "CI" and l[31:35] == "TMAX" and int(l[41:45]) >= 2024}
est = [(l[:11], l[41:71].strip().title(), float(l[12:20]), float(l[21:30]), float(l[31:37]))
       for l in bajar(GHCN + "ghcnd-stations.txt").splitlines() if l[:11] in vig]
print(len(est), "estaciones")


def medir(e):
    m = {k: np.full(ND, np.nan) for k in ("TMAX", "TMIN")}
    try:
        t = bajar(f"{GHCN}csv/by_station/{e[0]}.csv")
    except Exception as x:
        print(e[1], x); return m
    for r in csv.DictReader(io.StringIO(t)):
        if r["ELEMENT"] in m and not (r["Q_FLAG"] or "").strip():
            i = (date(int(r["DATE"][:4]), int(r["DATE"][4:6]), int(r["DATE"][6:8])) - D0).days
            if 0 <= i < ND:
                m[r["ELEMENT"]][i] = int(r["DATA_VALUE"]) / 10
    return m


H0 = int(np.datetime64(D0.isoformat(), "h").astype(int)) + UTC
H = ND * 24
VARS = {"t": ("copernicus_era5_land", "temperature_2m", .1)}
serie = {k: np.full((len(est), H), np.nan) for k in VARS}


def leer(tarea):
    k, arch, h0 = tarea
    dom, var, p = VARS[k]
    try:
        r = omfiles.OmFileReader.from_fsspec(fs, f"openmeteo/data/{dom}/{var}/{arch}")
    except FileNotFoundError:
        return
    for j, (_, _, la, lo, _) in enumerate(est):
        a = r[round((la + 90) / p), round((lo + 180) / p), :]
        i = h0 - H0; a = a[max(0, -i):]; i = max(i, 0); n = min(len(a), H - i)
        if n > 0:
            serie[k][j, i:i + n] = a[:n]


tareas = [(k, "year_2021.om", int(np.datetime64("2021-01-01", "h").astype(int))) for k in VARS]
tareas += [(k, f"chunk_{c}.om", c * 504) for k in VARS for c in range(904, (H0 + H) // 504 + 1)]
with ThreadPoolExecutor(16) as ex:
    med = list(ex.map(medir, est)); list(ex.map(leer, tareas))
z = omfiles.OmFileReader.from_fsspec(fs, "openmeteo/data/copernicus_era5_land/static/HSURF.om")
dias = [D0 + timedelta(i) for i in range(ND)]
out = []
for j, (i, nom, la, lo, alt) in enumerate(est):
    m = med[j]; zc = float(z[round((la + 90) * 10), round((lo + 180) * 10)])
    t = serie["t"][j].reshape(ND, 24)
    if not np.isfinite(t).any() or not -100 < zc < 6000: print("sin ERA5", nom); continue
    t = t + .0065 * (zc - alt)
    r = {"nombre": nom, "id": i, "lat": la, "lon": lo, "alt": alt}
    for c, mod in (("TMAX", t.max(1)), ("TMIN", t.min(1))):
        k = np.isfinite(m[c]) & np.isfinite(mod); e = mod[k] - m[c][k]
        if k.sum() < 365: break
        r[c.lower()] = {"n": int(k.sum()), "sesgo": round(float(e.mean()), 2), "error": round(float(np.abs(e).mean()), 2),
                        "r": round(float(np.corrcoef(mod[k], m[c][k])[0, 1]), 3)}
    else:
        r["hasta"] = dias[int(np.where(np.isfinite(m["TMAX"]))[0][-1])].isoformat()
        out.append(r); continue
    print("pocos datos", nom)
(DATA / "estaciones.json").write_text(json.dumps({"desde": D0.isoformat(), "hasta": D1.isoformat(), "estaciones": out}, ensure_ascii=False, indent=1))
for r in out: print(r["nombre"], r["alt"], r["tmax"], r["tmin"], r["hasta"])
