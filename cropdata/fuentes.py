"""Acceso a Open-Meteo: buscador, clima histórico (ERA5) y pronóstico por modelo."""
from datetime import date, timedelta

import requests

from . import indicadores as I

MODELOS = {  # clave Open-Meteo: (nombre, centro)
    "ecmwf_ifs025": ("ECMWF IFS", "Centro Europeo"),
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
    if r.status_code != 200 or d.get("error"):
        razon = str(d.get("reason", ""))
        raise ErrorFuente("Se agotó el cupo gratuito de consultas. Intenta más tarde." if "limit" in razon.lower()
                          else f"Open-Meteo respondió: {razon or r.status_code}")
    return d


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


def clima(lat, lon, hoy=None):
    """Cinco temporadas completas más la que está en curso."""
    fin = (hoy or date.today()) - timedelta(REZAGO)
    d = _get("archive-api", "archive", latitude=lat, longitude=lon, timezone=HUSO, models="era5_seamless",
             start_date=date(I.temporada_de(fin) - 5, I.MES_INICIO, 1).isoformat(), end_date=fin.isoformat(),
             hourly=",".join(VARS.values()), wind_speed_unit="ms")
    return {"alt": d["elevation"], "dias": a_dias(d["hourly"], lat, d["elevation"])}


def pronostico(lat, lon):
    """{modelo: días}; incluye los 7 días previos para empalmar con ERA5."""
    d = _get("api", "forecast", latitude=lat, longitude=lon, timezone=HUSO, past_days=7, forecast_days=16,
             hourly=f"{VARS['t']},{VARS['pp']}", models=",".join(MODELOS))
    return leer_pronostico(d, lat)


def leer_pronostico(d, lat=None):
    """Solo exige temperatura y lluvia: varios modelos no entregan radiación o la cortan antes."""
    h, out = d["hourly"], {}
    for m in MODELOS:
        t, pp = h.get(f"{VARS['t']}_{m}"), h.get(f"{VARS['pp']}_{m}")
        if not t or not pp:
            continue
        dias = []
        for i in range(0, len(h["time"]) - 23, 24):
            a, b = t[i:i + 24], pp[i:i + 24]
            if None not in a and None not in b:
                dias.append({"f": h["time"][i][:10], "tn": min(a), "tx": max(a), "pp": sum(b), "h": [round(x * 10) for x in a]})
        if dias:
            out[m] = dias
    return out
