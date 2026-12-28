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
CAMPOS = ("nombre", "tb", "tu", "ref", "fuente", "nota")


def cultivo(clave):
    return dict(zip(CAMPOS, CULTIVOS[clave]), clave=clave)
