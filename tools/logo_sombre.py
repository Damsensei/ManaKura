"""Logo complet pour l'interface, clair et sombre, depuis « Charte graphique » (référence, jamais modifiée).

Sombre : mêmes formes ; seul le violet foncé des lettres, illisible sur ce fond, est éclairci. La maison ne change pas.
Usage : python tools/logo_sombre.py      (Pillow et numpy, seulement pour refaire les images)
"""
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
LETTERS = 0.27            # part de la largeur occupée par la maison, à gauche du M
LIGHT = np.array([250, 226, 249])

logo = Image.open(ROOT / "Charte graphique/PNG/ManaKura-Complet.png").convert("RGBA")
logo = logo.crop(logo.getchannel("A").getbbox())


def save(image, name):
    image.resize((800, round(image.height * 800 / image.width)), Image.LANCZOS).save(
        ROOT / "app/static" / name, "WEBP", quality=88, alpha_quality=95, method=6)


pixels = np.asarray(logo).astype(float)
r, g, b = pixels[..., 0], pixels[..., 1], pixels[..., 2]
purple = np.clip((b - g) / 25, 0, 1)
dark = np.clip((185 - np.maximum(r, b)) / 100, 0, 1)
y, x = np.mgrid[0:logo.height, 0:logo.width] / np.array([logo.height, logo.width])[:, None, None]
letters = (x > LETTERS) & (y < .86) & ~((x < .37) & (y < .42))   # ni la maison, ni la branche, ni le trait
weight = purple * dark * letters
pixels[..., :3] += (LIGHT - pixels[..., :3]) * weight[..., None]
save(logo, "brand-full.webp")
save(Image.fromarray(pixels.round().astype("uint8"), "RGBA"), "brand-full-dark.webp")
