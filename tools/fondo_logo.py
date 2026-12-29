"""Pone el logo sobre un cielo de noche: azul muy oscuro con pocas estrellas pequeñas.

Uso: python tools/fondo_logo.py LOGO_SOBRE_NEGRO.jpg
Escribe recursos/icono*.png e inicio.png.
"""
import random, sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

NOCHE = np.array((6, 12, 34))  # azul casi negro
R = Path(__file__).resolve().parents[1] / "recursos"
a = np.asarray(Image.open(sys.argv[1]).convert("RGB")).astype(float)
ys, xs = np.where(a.max(2) > 40)
a = a[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
# el logo viene sobre negro: cuánto de cada píxel es dibujo, para cambiar el negro por noche sin bordes oscuros
alfa = np.clip((a.max(2, keepdims=True) - 12) / 150, 0, 1)
logo = Image.fromarray(np.clip(a + NOCHE * (1 - alfa), 0, 255).astype(np.uint8))
mascara = Image.fromarray((alfa[..., 0] * 255).astype(np.uint8))


def cielo(n, semilla, libre=None):
    """Fondo azul con un leve brillo al centro y estrellas de 1 a 2 px. libre: máscara donde no van estrellas."""
    rnd = random.Random(semilla)
    y, x = np.mgrid[0:n, 0:n] / n - .5
    luz = np.clip(1 - np.hypot(x, y) * 1.6, 0, 1)[..., None]
    c = Image.fromarray((NOCHE + luz * np.array((6, 10, 26))).astype(np.uint8))
    est = Image.new("L", (n, n), 0)
    d = ImageDraw.Draw(est)
    for _ in range(int(n * n / 5200)):
        px, py = rnd.random() * n, rnd.random() * n
        r = n / 1024 * rnd.choice((.7, .9, 1.1, 1.1, 1.5, 2.1))
        d.ellipse((px - r, py - r, px + r, py + r), fill=rnd.randint(150, 255))
    if libre is not None:
        est = Image.fromarray((np.asarray(est) * (1 - np.asarray(libre) / 255)).astype(np.uint8))
    c.paste(Image.new("RGB", (n, n), (255, 255, 250)), (0, 0), est)
    return c


def ubicar(n, alto):
    """Logo y su máscara centrados en un cuadro de n px."""
    h = int(n * alto); w = int(logo.width * h / logo.height)
    lg, mk = Image.new("RGB", (n, n)), Image.new("L", (n, n))
    lg.paste(logo.resize((w, h), Image.LANCZOS), ((n - w) // 2, (n - h) // 2))
    mk.paste(mascara.resize((w, h), Image.LANCZOS), ((n - w) // 2, (n - h) // 2))
    return lg, mk


def sin_estrellas(mk, n):
    """Zona de la huella y un poco alrededor, para no poner estrellas entre los surcos."""
    m = mk.resize((n // 4, n // 4)).filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(3)).resize((n, n))
    return m.point(lambda v: min(255, v * 4))


def lienzo(n, alto, semilla):
    lg, mk = ubicar(n, alto)
    c = cielo(n, semilla, sin_estrellas(mk, n))
    c.paste(lg, (0, 0), mk.point(lambda v: min(255, v * 2)))
    return c


lienzo(512, .86, 1).save(R / "icono.png")
lg, mk = ubicar(432, .60)  # ícono adaptable: logo transparente encima, cielo debajo
frente = lg.convert("RGBA"); frente.putalpha(mk.point(lambda v: min(255, v * 2)))
frente.save(R / "icono_frente.png")
cielo(432, 2, sin_estrellas(mk, 432)).save(R / "icono_fondo.png")
lienzo(1024, .62, 3).save(R / "inicio.png", optimize=True)
