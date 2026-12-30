"""Indicadores agroclimáticos para frutales. Python puro: no agrega peso al APK.

Todos los umbrales están en PARAMETROS y son supuestos editables, no valores
calibrados localmente.
"""
from datetime import date
from math import exp, log, pi, sin, cos, tan, acos, sqrt

PARAMETROS = {
    "frio_max": 7.2,        # °C; hora frío: 0 < T <= 7,2
    "helada": 0.0,          # °C mínima diaria
    "calor": 30.0,          # °C máxima diaria
    "vpd_alto": 1.5,        # kPa
    "botrytis_hr": 90.0,    # %
    "botrytis_t": (12.0, 25.0),
    "dia_lluvia": 1.0,      # mm
}
# Etapas (mes inicial, mes final) dentro de la temporada mayo-abril
ETAPAS = {"receso": (5, 8), "brotacion_flor": (9, 11), "cosecha": (12, 3)}
MES_INICIO, MES_FIN = 5, 4  # temporada: de mayo a abril, o la que elija el usuario


def fijar_ciclo(inicio, fin):
    global MES_INICIO, MES_FIN
    MES_INICIO, MES_FIN = inicio, fin


def en_ciclo(mes):
    """¿El mes cae dentro de la temporada?"""
    return (mes - MES_INICIO) % 12 <= (MES_FIN - MES_INICIO) % 12


def cruza_anio():
    return (MES_FIN - MES_INICIO) % 12 + MES_INICIO > 12


def largo_ciclo():
    """Días de una temporada completa en un año sin 29 de febrero."""
    meses = (MES_FIN - MES_INICIO) % 12 + 1
    a, m = 2001, MES_INICIO
    fin = date(a + (m + meses - 1) // 12, (m + meses - 1) % 12 + 1, 1)
    return (fin - date(a, m, 1)).days


def fecha_de(anio, i):
    """Fecha del día i de la temporada que parte el año anio."""
    from datetime import timedelta
    return date(anio, MES_INICIO, 1) + timedelta(i)


def es(t):
    """Presión de vapor de saturación (kPa), FAO-56."""
    return 0.6108 * exp(17.27 * t / (t + 237.3))


def vpd(t, td):
    return max(0.0, es(t) - es(td))


def humedad_relativa(t, td):
    return min(100.0, 100.0 * es(td) / es(t))


def ra_diaria(lat, doy):
    """Radiación extraterrestre (MJ/m2/día), FAO-56 ec. 21."""
    f = lat * pi / 180
    dr = 1 + 0.033 * cos(2 * pi * doy / 365)
    d = 0.409 * sin(2 * pi * doy / 365 - 1.39)
    ws = acos(max(-1, min(1, -tan(f) * tan(d))))
    return 24 * 60 / pi * 0.0820 * dr * (ws * sin(f) * sin(d) + cos(f) * cos(d) * sin(ws))


def et0(tmax, tmin, ea, rs, u10, lat, alt, doy):
    """Evapotranspiración de referencia Penman-Monteith FAO-56 (mm/día)."""
    tm = (tmax + tmin) / 2
    u2 = u10 * 4.87 / log(67.8 * 10 - 5.42)
    p = 101.3 * ((293 - 0.0065 * alt) / 293) ** 5.26
    g = 0.000665 * p
    delta = 4098 * es(tm) / (tm + 237.3) ** 2
    rso = (0.75 + 2e-5 * alt) * ra_diaria(lat, doy)
    rel = min(1.0, rs / rso) if rso else 0
    sigma = 4.903e-9 * ((tmax + 273.16) ** 4 + (tmin + 273.16) ** 4) / 2
    rnl = sigma * (0.34 - 0.14 * sqrt(max(ea, 0))) * (1.35 * rel - 0.35)
    rn = 0.77 * rs - rnl
    e_s = (es(tmax) + es(tmin)) / 2
    v = (0.408 * delta * rn + g * 900 / (tm + 273) * u2 * (e_s - ea)) / (delta + g * (1 + 0.34 * u2))
    return max(0.0, v)


def resumir_dia(f, h, lat, alt, p=PARAMETROS):
    """Resume 24 horas. h: dict de listas t, td (°C), pp (mm), rs (W/m2), u (m/s)."""
    t, td = h["t"], h["td"]
    n = len(t)
    hr = [humedad_relativa(a, b) for a, b in zip(t, td)]
    dv = [vpd(a, b) for a, b in zip(t, td)]
    luz = [x for x, r in zip(dv, h["rs"]) if r > 20]
    ea = sum(es(x) for x in td) / n
    rs = sum(h["rs"]) * 0.0036
    tx, tn = max(t), min(t)
    b1, b2 = p["botrytis_t"]
    return {
        "f": f.isoformat(), "tx": tx, "tn": tn, "tm": sum(t) / n, "hr": sum(hr) / n,
        "vpd": sum(luz) / len(luz) if luz else 0.0, "vx": max(dv),
        "pp": sum(h["pp"]), "rs": rs,
        "et0": et0(tx, tn, ea, rs, sum(h["u"]) / n, lat, alt, f.timetuple().tm_yday),
        "h": [round(x * 10) for x in t],  # décimas de °C, para sumar grados día con cualquier base
        "hf": sum(0 < x <= p["frio_max"] for x in t),
        "hb": sum(a >= p["botrytis_hr"] and b1 <= x <= b2 for a, x in zip(hr, t)),
        "hv": sum(x > p["vpd_alto"] for x in dv),
    }


def gdd_dia(h, tb, tu=None):
    """Grados día desde temperaturas horarias (décimas), con corte horizontal en tu."""
    b, u = tb * 10, 1e9 if tu is None else tu * 10
    return sum(min(x, u) - b for x in h if x > b) / (10 * len(h))


def temporada_de(f):
    """Año en que parte la temporada que contiene la fecha (si la fecha está fuera, la anterior)."""
    return f.year if f.month >= MES_INICIO else f.year - 1


def nombre(anio):
    return f"{anio}-{(anio + 1) % 100:02d}" if cruza_anio() else str(anio)


def etapa_de(mes):
    for k, (a, b) in ETAPAS.items():
        if (a <= mes <= b) if a <= b else (mes >= a or mes <= b):
            return k
    return None


def indicadores(dias, p=PARAMETROS):
    """Indicadores de una temporada a partir de sus resúmenes diarios."""
    e = {k: [] for k in ETAPAS}
    for d in dias:
        k = etapa_de(int(d["f"][5:7]))
        if k:
            e[k].append(d)
    r, b, c = e["receso"], e["brotacion_flor"], e["cosecha"]
    s = lambda l, k: sum(x[k] for x in l) if l else None
    n = lambda l, f: sum(map(f, l)) if l else None
    m = lambda l, k: s(l, k) / len(l) if l else None
    return {
        "horas_frio": s(r, "hf"),
        "heladas_primavera": n(b, lambda x: x["tn"] <= p["helada"]),
        "t_primavera": m(b, "tm"),
        "tmax_cosecha": m(c, "tx"),
        "dias_calor": n(c, lambda x: x["tx"] > p["calor"]),
        "vpd_cosecha": m(c, "vpd"),
        "horas_vpd": s(c, "hv"),
        "hr_cosecha": m(c, "hr"),
        "lluvia_anual": s(dias, "pp"),
        "lluvia_primavera": s(b, "pp"),
        "lluvia_cosecha": s(c, "pp"),
        "dias_lluvia_cosecha": n(c, lambda x: x["pp"] >= p["dia_lluvia"]),
        "horas_botrytis": s(c, "hb"),
        "balance_cosecha": s(c, "pp") - s(c, "et0") if c else None,
        "radiacion_cosecha": m(c, "rs"),
    }


def dia_temporada(f):
    return (f - date(temporada_de(f), MES_INICIO, 1)).days
