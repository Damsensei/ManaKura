"""Contrastes calculés des thèmes clair et sombre, indépendamment du navigateur."""
import re
import unittest
from pathlib import Path

CSS = Path(__file__).resolve().parents[1] / "app/static/v4/css/tokens.css"


def rgb(value):
    return [int(value[i:i + 2], 16) / 255 for i in (1, 3, 5)]


def luminance(value):
    linear = [x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in value]
    return sum(x * w for x, w in zip(linear, (.2126, .7152, .0722)))


def contrast(a, b):
    lo, hi = sorted((luminance(a), luminance(b)))
    return (hi + .05) / (lo + .05)


class BrandContrastTests(unittest.TestCase):
    def test_theme_contrast(self):
        css = CSS.read_text(encoding="utf-8")
        for selector, mix in ((":root {", .12), (':root[data-theme="dark"] {', .16)):
            block = css.split(selector, 1)[1].split("}", 1)[0]
            colors = {k: rgb(v) for k, v in re.findall(r"(--[\w-]+):\s*(#[\da-fA-F]{6})", block)}
            with self.subTest(theme=selector):
                surface, bg = colors["--surface"], colors["--bg"]
                for key in ("--text", "--muted", "--brand", "--brand-coral"):
                    for base in (surface, bg):
                        self.assertGreaterEqual(contrast(colors[key], base), 4.5, key)
                self.assertGreaterEqual(contrast(colors["--brand-ink"], colors["--brand"]), 4.5)
                for base in (surface, bg):
                    self.assertGreaterEqual(contrast(colors["--border-strong"], base), 3)
                for key, fg in colors.items():
                    if key.startswith("--st-"):
                        soft = [mix * x + (1 - mix) * y for x, y in zip(fg, surface)]
                        self.assertGreaterEqual(contrast(fg, soft), 4.5, key)
                        self.assertGreaterEqual(contrast(fg, colors["--on-state"]), 4.5, key)
                    if key.startswith("--viz-"):
                        self.assertGreaterEqual(contrast(fg, surface), 3, key)
