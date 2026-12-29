"""Temperaturas cardinales por cultivo para grados día, con su fuente.

tb: base (°C). tu: umbral superior (°C) o None si la fuente no lo informa.
ref: fecha (mes, día) aproximada de inicio de cosecha en el sur de Chile. Es un supuesto
que solo fija dónde se mide el adelanto; no proviene de las fuentes citadas.
P25 = Paredes et al. 2025, Agric. Water Manage. 319:109755, doi 10.1016/j.agwat.2025.109755
"""
P25 = "en Paredes et al. 2025"
CULTIVOS = {
    "frambuesa": ("Frambuesa", 6.0, 25.0, (12, 15), "Black et al. 2008, HortScience 43:2000",
                  "Ajustada a floración de 117 genotipos de Rubus. Para primera cosecha de 'Autumn Bliss' se publicó 1,7 °C."),
    "arandano": ("Arándano alto", 7.0, None, (12, 20), f"NeSmith 2012, {P25}", "Flor a fruto maduro. Otra fuente: 5,6 °C."),
    "cerezo": ("Cerezo", 4.5, 25.0, (12, 10), f"Cittadini 2008 y Zapata 2012, {P25}", "'Bing'. Otras fuentes: 4 °C."),
    "frutilla": ("Frutilla", 3.0, 30.0, (11, 20), f"Døving y Måge 2001, Krüger 2012, {P25}", "Ciclo completo."),
    "manzano": ("Manzano", 4.0, 36.0, (3, 1), f"Drepper et al. 2020, {P25}", "Otra fuente fija el superior en 25,5 °C."),
    "peral": ("Peral", 4.0, 36.0, (2, 15), f"Drepper et al. 2020, {P25}", "Varía de 4 a 8,2 °C según variedad."),
    "ciruelo": ("Ciruelo", 6.0, 25.0, (1, 25), f"Samperio et al. 2014, {P25}", "Ciruelo japonés. Rango publicado: 2,2 a 6,2 °C."),
    "duraznero": ("Duraznero y nectarino", 7.0, 35.0, (1, 25), f"DeJong y Goudriaan 1989, {P25}",
                  "Rango publicado: 2,2 a 7 °C."),
    "vid": ("Vid vinífera", 10.0, None, (3, 25), f"varios estudios, {P25}", "Base clásica. Un estudio usa 6 °C con superior 38 °C."),
    "kiwi": ("Kiwi", 10.0, None, (4, 15), f"Spano et al. 1997, {P25}", "'Hayward'. Otra fuente: 8,2 °C."),
    "nogal": ("Nogal", 5.5, None, (4, 1), f"Soleimani et al. 2024, {P25}", "'Chandler', brotación a cosecha."),
    "avellano": ("Avellano europeo", 2.0, None, (2, 25), "Črepinšek et al. 2012, Int. J. Biometeorol.",
                 "Ajustada a floración en Eslovenia; no hay base validada a cosecha. Úsala con cautela."),
}
AB = f"Anzanello y Biasi 2016, {P25}"
PROPIA = "Sin base propia publicada que haya encontrado: usa la de la especie."
# clave: [(nombre, tb o None, tu o None, (mes, día) o None, fuente, nota)]; None hereda de la especie.
# Las fechas de cosecha son aproximaciones editables, igual que en CULTIVOS.
VARIEDADES = {
    "frambuesa": [("Heritage", None, None, (2, 20), "", PROPIA + " Fecha: cosecha de otoño."),
                  ("Meeker", None, None, (12, 20), "", PROPIA),
                  ("Autumn Bliss", 1.7, 22.4, (2, 10), "Acta Horticulturae 505 (ISHS)",
                   "Ajustada a primera cosecha; 22,4 °C es el óptimo publicado.")],
    "arandano": [("Duke", None, None, (12, 5), "", PROPIA), ("Legacy", None, None, (12, 25), "", PROPIA),
                 ("Brigitta", None, None, (1, 5), "", PROPIA),
                 ("Ojo de conejo", 7.0, None, (1, 20), f"NeSmith 2006, {P25}", "Flor a fruto maduro.")],
    "cerezo": [("Bing", 4.5, 25.0, (12, 10), f"Cittadini et al. 2008, {P25}", "Ciclo completo."),
               ("Lapins", 4.5, 25.0, (12, 18), "Guía australiana de cerezo 2017", "Usa 4 a 4,5 °C."),
               ("Prime Giant", 4.0, 25.0, (12, 5), f"Blanco et al. 2020, {P25}", "Ciclo completo."),
               ("Regina", None, None, (1, 5), "", PROPIA), ("Kordia", None, None, (12, 28), "", PROPIA)],
    "frutilla": [("Senga Sengana", 3.0, 30.0, None, f"Døving y Måge 2001, {P25}", "Ciclo completo."),
                 ("Korona", 3.0, 30.0, None, f"Døving y Måge 2001, {P25}", "Ciclo completo."),
                 ("Albion", None, None, None, "", PROPIA), ("Monterey", None, None, None, "", PROPIA)],
    "manzano": [("Golden Smoothee", 4.0, 25.5, (3, 1), f"Marsal et al. 2013, {P25}", "Ciclo completo."),
                ("Gala", None, None, (2, 15), "", PROPIA), ("Fuji", None, None, (4, 5), "", PROPIA)],
    "peral": [("Packham's Triumph", 8.2, 36.0, (2, 20), AB, "Variedad tardía."),
              ("Smith", 4.4, 36.0, (1, 25), AB, "Variedad temprana."),
              ("Conference", 4.0, 25.5, (2, 20), f"Marsal y Stöckle 2012, {P25}", "Ciclo completo.")],
    "ciruelo": [("Angeleno", 6.0, 25.0, (3, 5), f"Samperio et al. 2014, {P25}", "Variedad tardía."),
                ("Red Beaut", 6.0, 25.0, (12, 20), f"Samperio et al. 2014, {P25}", "Variedad temprana."),
                ("Letícia", 6.2, 25.0, (2, 10), AB, "Variedad tardía."),
                ("Gulf Blaze", 2.2, 25.0, (12, 10), AB, "Variedad temprana.")],
    "duraznero": [("Eragil", 6.3, 35.0, (2, 20), AB, "Variedad tardía."),
                  ("Tropic Beauty", 2.2, 35.0, (12, 1), AB, "Variedad temprana."),
                  ("Cal Red", 7.0, 35.0, (1, 25), f"Grossman y DeJong 1994, {P25}", "Ciclo completo.")],
    "vid": [("Sangiovese", 10.0, None, (3, 25), f"Bindi et al. 1997, {P25}", "Enero a madurez, hemisferio norte."),
            ("Pinot noir", None, None, (3, 20), "", PROPIA), ("Chardonnay", None, None, (3, 20), "", PROPIA),
            ("Thompson Seedless", 10.0, None, (2, 15), f"Verdugo-Vásquez et al. 2017, {P25}", "Brotación a cosecha, en Chile."),
            ("Red Globe", 10.0, None, (3, 10), f"Verdugo-Vásquez et al. 2017, {P25}", "Brotación a cosecha, en Chile.")],
    "kiwi": [("Hayward", 10.0, None, (4, 15), f"Spano et al. 1997, {P25}", "Otra fuente: 8,2 °C."),
             ("Golden King", 4.3, None, (3, 25), AB, "Variedad temprana.")],
    "nogal": [("Chandler", 5.5, None, (4, 1), f"Soleimani et al. 2024, {P25}", "Otra fuente: 5 °C."),
              ("Serr", None, None, (3, 20), "", PROPIA)],
    "avellano": [("Barcelona", None, None, (2, 25), "", PROPIA), ("Tonda di Giffoni", None, None, (3, 1), "", PROPIA)],
}
CAMPOS = ("nombre", "tb", "tu", "ref", "fuente", "nota")


def cultivo(clave, variedad="", propias=(), ajustes=None):
    """Parámetros del cultivo o variedad. propias: [{nombre, tb, tu, ref}] del usuario. ajustes: cambios a mano."""
    c = dict(zip(CAMPOS, CULTIVOS[clave]), clave=clave, variedad="")
    c["especie"] = c["nombre"]
    for v in VARIEDADES.get(clave, []):
        if v[0] == variedad:
            propio = v[1] is not None
            c.update(variedad=variedad, nombre=variedad, ref=v[3] or c["ref"], nota=v[5])
            if propio:
                c.update(tb=v[1], tu=v[2], fuente=v[4])
    for v in propias:
        if v["nombre"] == variedad:
            c.update(variedad=variedad, nombre=variedad, tb=v["tb"], tu=v["tu"], ref=tuple(v["ref"]),
                     fuente="Ingresada por ti", nota="Valores a tu criterio.")
    c["publicado"] = c["tb"], c["tu"], c["ref"]
    a = ajustes or {}
    c.update({k: a[k] for k in ("tb", "tu") if k in a})
    if "ref" in a:
        c["ref"] = tuple(a["ref"])
    c["ajustado"] = (c["tb"], c["tu"], c["ref"]) != c["publicado"]
    return c
