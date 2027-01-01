"""Acceso a Open-Meteo: buscador, clima histórico (ERA5) y pronóstico por modelo."""
import json
import os
from datetime import date, datetime, timedelta, timezone
from math import asin, cos, pi, radians, sin, sqrt

import requests

from . import indicadores as I

MODELOS = {  # clave Open-Meteo: (nombre, centro)
    "ecmwf_ifs": ("ECMWF", "Centro Europeo, modelo IFS de 9 km (el mismo que muestra Windy)"),
    "icon_seamless": ("ICON", "DWD, Alemania"),
    "gfs_seamless": ("GFS", "NOAA, Estados Unidos"),
    "gem_seamless": ("GEM", "Servicio canadiense"),
    "meteofrance_seamless": ("ARPEGE", "Météo-France"),
    "ukmo_seamless": ("UKMO", "Met Office, Reino Unido"),
    "jma_seamless": ("JMA", "Japón"),
}
VARS = {"t": "temperature_2m", "td": "dew_point_2m", "pp": "precipitation", "rs": "shortwave_radiation",
        "u": "wind_speed_10m", "hs": "soil_moisture_7_to_28cm"}
HUSO = "Etc/GMT+4"  # hora estándar de Chile, sin horario de verano
REZAGO = 6          # días que ERA5 tarda en publicarse


class ErrorFuente(Exception):
    pass


def _get(host, ruta, **p):
    try:
        r = requests.get(f"https://{host}.open-meteo.com/v1/{ruta}", params=p, timeout=60)
        d = r.json()
    except (requests.RequestException, ValueError) as e:
        raise ErrorFuente("Sin conexión con Open-Meteo.") from e
    e = d if isinstance(d, dict) else {}  # con varios puntos, Open-Meteo responde una lista
    if r.status_code != 200 or e.get("error"):
        razon = str(e.get("reason", ""))
        raise ErrorFuente("Se agotó el cupo gratuito de consultas. Intenta más tarde." if "limit" in razon.lower()
                          else f"Open-Meteo respondió: {razon or r.status_code}")
    return d


def leer_json(ruta, defecto):
    try:
        with open(ruta, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return defecto


def escribir_json(ruta, d):
    """A un temporal y luego se renombra: si Android cierra la app a mitad, el archivo anterior queda intacto."""
    tmp = f"{ruta}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, ruta)


def podar(carpeta, tope=150e6, queda=100e6):
    """Si los mapas guardados pasan de `tope` bytes, borra los más viejos hasta dejar `queda`."""
    try:
        arch = [e for e in os.scandir(carpeta) if e.is_file()]
    except OSError:
        return
    datos = [(e.stat().st_mtime, e.stat().st_size, e.path) for e in arch]
    total = sum(t for _, t, _ in datos)
    if total <= tope:
        return
    for _, t, ruta in sorted(datos):
        try:
            os.remove(ruta)
        except OSError:
            continue
        total -= t
        if total <= queda:
            break


def buscar(nombre):
    d = _get("geocoding-api", "search", name=nombre, count=8, language="es", format="json")
    return [{"nombre": x["name"], "detalle": ", ".join(x[k] for k in ("admin2", "admin1", "country") if x.get(k)),
             "lat": x["latitude"], "lon": x["longitude"]} for x in d.get("results", [])]


def a_dias(horas, lat, alt):
    """Convierte la respuesta horaria en resúmenes diarios; omite días incompletos."""
    col = {k: horas.get(v) for k, v in VARS.items()}
    out = []
    for i in range(0, len(horas["time"]) - 23, 24):
        h = {k: v[i:i + 24] for k, v in col.items() if v}
        if any(k not in h or None in h[k] for k in ("t", "td", "pp", "rs", "u")):
            continue
        d = I.resumir_dia(date.fromisoformat(horas["time"][i][:10]), h, lat, alt)
        if h.get("hs") and None not in h["hs"]:
            d["hs"] = round(sum(h["hs"]) / 24 * 100, 2)
        out.append(d)
    return out


def inicio_datos(fin):
    """Primer día que hace falta: cinco temporadas completas antes de la que está en curso."""
    return date(I.temporada_de(fin) - 5, I.MES_INICIO, 1)


def clima(lat, lon, hoy=None):
    """Cinco temporadas completas más la que está en curso."""
    fin = (hoy or date.today()) - timedelta(REZAGO)
    d = _get("archive-api", "archive", latitude=lat, longitude=lon, timezone=HUSO, models="era5_seamless",
             start_date=inicio_datos(fin).isoformat(), end_date=fin.isoformat(),
             hourly=",".join(VARS.values()), wind_speed_unit="ms")
    return {"alt": d["elevation"], "celda": [d["latitude"], d["longitude"]], "dias": a_dias(d["hourly"], lat, d["elevation"])}


# clave corta: variable horaria del pronóstico
HORARIAS = {"t": "temperature_2m", "st": "apparent_temperature", "hr": "relative_humidity_2m", "pp": "precipitation",
            "nu": "cloud_cover", "vv": "wind_speed_10m", "ra": "wind_gusts_10m", "dv": "wind_direction_10m"}


def _altura(altura, puntos=1):
    """Sin corrección ("modelo"): temperatura a la altura del terreno del modelo, como la muestra Windy.

    Con varios puntos Open-Meteo pide una altura por punto; si no, responde 400.
    """
    return {"elevation": ",".join(["nan"] * puntos)} if altura == "modelo" else {}


def normalizar(pron):
    """Copias guardadas con la versión anterior de ECMWF (0,25°): se muestran mientras tanto, pero se piden de nuevo."""
    if pron and "ecmwf_ifs025" in pron.get("modelos", {}) and "ecmwf_ifs" not in pron["modelos"]:
        pron["modelos"]["ecmwf_ifs"] = pron["modelos"].pop("ecmwf_ifs025")
        pron["emitido"] = "2000-01-01T00:00"  # vieja: la app la reemplaza apenas haya señal
    return pron


def pronostico(lat, lon, altura="modelo"):
    """Todos los modelos, hora a hora y en hora local; incluye los 7 días previos para empalmar con ERA5."""
    d = _get("api", "forecast", latitude=lat, longitude=lon, timezone="auto", past_days=7, forecast_days=16,
             hourly=",".join(HORARIAS.values()), models=",".join(MODELOS), **_altura(altura))
    return resumir_respuesta(d, altura=altura)


def resumir_respuesta(d, ahora=None, altura="modelo"):
    h = d["hourly"]
    m = {k: {c: [None if x is None else round(x, 1) for x in h.get(f"{v}_{k}") or []] for c, v in HORARIAS.items()}
         for k in MODELOS}
    m = {k: v for k, v in m.items() if any(x is not None for x in v["t"]) and any(x is not None for x in v["pp"])}
    return {"emitido": (ahora or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M"), "altura": altura,
            "desfase": d.get("utc_offset_seconds", 0), "inicio": h["time"][0], "modelos": m}


def hora_local(pron):
    """Hora actual en el lugar del pronóstico, sin zona."""
    return datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(seconds=pron["desfase"])


def dias_pronostico(pron):
    """{modelo: [resumen diario]} con los días completos."""
    ini, out = date.fromisoformat(pron["inicio"][:10]), {}
    for k, m in pron["modelos"].items():
        dias = []
        for i in range(0, len(m["t"]) - 23, 24):
            a, b = m["t"][i:i + 24], m["pp"][i:i + 24]
            if None not in a and None not in b:
                dias.append({"f": (ini + timedelta(i // 24)).isoformat(), "tn": min(a), "tx": max(a), "pp": sum(b),
                             "h": [round(x * 10) for x in a]})
        if dias:
            out[k] = dias
    return out


def horas_pronostico(pron, modelo, lat, lon, paso=1):
    """Lista de tramos desde hoy a las 00 h: valores al inicio del tramo; lluvia sumada y racha máxima en él."""
    m = pron["modelos"].get(modelo)
    if not m:
        return []
    ini = datetime.fromisoformat(pron["inicio"])
    hoy = hora_local(pron).replace(hour=0, minute=0, second=0, microsecond=0)
    out = []
    for i in range(max(0, int((hoy - ini).total_seconds() // 3600)), len(m["t"]), paso):
        if m["t"][i] is None:
            break
        # lluvia y rachas del tramo que empieza a la hora mostrada: Open-Meteo anota a cada hora lo de la hora anterior
        tramo = lambda c: [x for x in m[c][i + 1:i + 1 + paso] if x is not None]
        v = {c: (m[c][i] if i < len(m[c]) else None) for c in HORARIAS}
        v["pp"] = sum(tramo("pp")) if tramo("pp") else None
        v["ra"] = max(tramo("ra"), default=None)
        v["hora"] = ini + timedelta(hours=i)
        v["dia"] = es_dia(lat, lon, v["hora"] - timedelta(seconds=pron["desfase"]))
        v["dpv"] = None if v["hr"] is None else I.es(v["t"]) * (1 - v["hr"] / 100)
        out.append(v)
    return out


# Grilla para el mapa: 9 × 9 puntos alrededor del lugar, como hace Windy con sus capas
GRILLA_N, GRILLA_DLAT, GRILLA_DLON = 9, .3, .4
CAPAS_GRILLA = {"t": "temperature_2m", "vv": "wind_speed_10m", "dv": "wind_direction_10m", "pp": "precipitation", "nu": "cloud_cover"}


GRILLA_AMPLIA = 4  # la amplia separa sus puntos 4 veces más: unos 1.000 × 1.100 km


def grilla(lat, lon, modelo, altura="modelo", amplia=False):
    """Pronóstico de un modelo en una grilla regular, para pintar capas en el mapa.

    Devuelve {modelo, inicio, desfase, lats (sur a norte), lons (oeste a este), horas: {var: [[fila][col]] por hora}}.
    """
    k, h = GRILLA_N, GRILLA_N // 2
    f = GRILLA_AMPLIA if amplia else 1
    lats = [round(lat + (i - h) * GRILLA_DLAT * f, 3) for i in range(k)]
    lons = [round(lon + (j - h) * GRILLA_DLON * f, 3) for j in range(k)]
    d = _get("api", "forecast", latitude=",".join(str(a) for a in lats for _ in lons),
             longitude=",".join(str(b) for _ in lats for b in lons), timezone="auto", forecast_days=7,
             hourly=",".join(CAPAS_GRILLA.values()), models=modelo, **_altura(altura, k * k))
    return {**armar_grilla(d, lats, lons, modelo), "altura": altura}


def armar_grilla(d, lats, lons, modelo):
    k = len(lons)
    n = len(d[0]["hourly"]["time"])
    horas = {}
    for c, v in CAPAS_GRILLA.items():
        col = [p["hourly"][v] for p in d]
        horas[c] = [[[None if col[i * k + j][t] is None else round(col[i * k + j][t], 1) for j in range(k)]
                     for i in range(len(lats))] for t in range(n)]
    ok = [t for t in range(n) if all(x is not None for f in horas["vv"][t] for x in f)]
    n = ok[-1] + 1 if ok else 0
    return {"modelo": modelo, "inicio": d[0]["hourly"]["time"][0], "desfase": d[0].get("utc_offset_seconds", 0),
            "emitido": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M"), "lats": lats, "lons": lons,
            "horas": {c: v[:n] for c, v in horas.items()}}


def es_dia(lat, lon, utc):
    n = utc.timetuple().tm_yday
    dec = 0.409 * sin(2 * pi * n / 365 - 1.39)
    ang = radians(15 * (utc.hour + utc.minute / 60 - 12) + lon)
    return sin(radians(lat)) * sin(dec) + cos(radians(lat)) * cos(dec) * cos(ang) > -0.01


def distancia(a, b, c, d):
    """Kilómetros entre (a, b) y (c, d)."""
    x = sin(radians(c - a) / 2) ** 2 + cos(radians(a)) * cos(radians(c)) * sin(radians(d - b) / 2) ** 2
    return 12742 * asin(sqrt(x))


def estaciones_cercanas(estaciones, lat, lon, n=2, tope=250):
    l = sorted((distancia(lat, lon, e["lat"], e["lon"]), e["nombre"], e) for e in estaciones)
    return [(km, e) for km, _, e in l if km <= tope][:n]
