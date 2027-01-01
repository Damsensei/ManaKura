"""Dossier docs/personnage : matrices et illustrations, tirées de l'application. Ne rien modifier là-bas à la main.

Usage : python tools/personnage.py            matrices et tableaux (bibliothèque standard)
        python tools/personnage.py --images   et les portraits, en SVG et PNG (pip install -r requirements-dev.txt)

La source reste app/static/v4 : classes/*.json pour les règles, core/portrait.js pour les dessins. tests/test_personnage_docs.py
échoue si le dossier ne suit plus.
"""
import argparse
import functools
import http.server
import json
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "app" / "static" / "v4"
OUT = ROOT / "docs" / "personnage"
LEVELS = (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 15, 20, 25, 30, 40, 50, 75, 99, 100)
FAMILIES = ("Combat", "Protection", "Soin", "Soutien", "Magie", "Exploration", "Agilité", "Tactique", "Savoir", "aucune")
HEX = """(list) => { const c = new OffscreenCanvas(1, 1).getContext('2d', { willReadFrequently: true }); return list.map((v) => {
  c.clearRect(0, 0, 1, 1); c.fillStyle = v; c.fillRect(0, 0, 1, 1);
  return '#' + [...c.getImageData(0, 0, 1, 1).data].slice(0, 3).map((n) => n.toString(16).padStart(2, '0')).join(''); }); }"""
DRAW = """async ([label, cat]) => {
  const { Portrait } = await import('/v4/core/portrait.js');
  const el = Portrait({ size: 'l', character: { class: { archetype: { family: label }, bonus: cat ? [{ companion: 'Chat' }] : [] } } });
  document.body.replaceChildren(el);
  const probe = document.createElement('i'); el.append(probe);
  const color = (value) => { probe.style.color = value; return getComputedStyle(probe).color; };
  const paths = [...el.querySelectorAll('path')].map((p) => { const s = getComputedStyle(p); return { d: p.getAttribute('d'), transform: p.getAttribute('transform'), fill: s.fill, stroke: s.stroke, width: s.strokeWidth, dash: s.strokeDasharray, opacity: s.opacity }; });
  return { paths, sky: [color('color-mix(in srgb, var(--aura) 55%, var(--brand-mana))'), color('var(--brand-mana)')] };
}"""


def matrices():
    return {path.name: path.read_bytes().replace(b"\r\n", b"\n") for path in sorted((SOURCE / "classes").glob("*.json"))}


def table(head, rows):
    return "\n".join(["| " + " | ".join(head) + " |", "|" + " --- |" * len(head), *("| " + " | ".join(str(c) for c in row) + " |" for row in rows)])


def needed(level):
    return json.loads(matrices()["07-progression.json"])["niveaux"]["seuils"][level - 1]


def tables():
    """Les matrices en tableaux, pour les lire sans ouvrir le JSON."""
    raw = {name[:2]: json.loads(data) for name, data in matrices().items()}
    bases, classes = raw["01"]["bases"], raw["03"]["classes"]
    label = {c["id"]: c["libelle"] for c in classes}
    thousands = lambda n: f"{n:,}".replace(",", " ")
    parts = [
        "# Tableaux du personnage", "Fichier produit par `python tools/personnage.py` : ne pas le modifier. Règles et explications : [README](README.md).",
        "## Niveaux", table(["Niveau", "XP à atteindre", "XP pour le suivant", "Réserve de mana"], [[n, thousands(needed(n)), thousands(needed(n + 1) - needed(n)) if n < 100 else "Ascendance · 150", thousands(100 + 10 * (n - 1))] for n in LEVELS]),
        "## Démographie → classe de base", f"Appliquée à partir de {raw['01']['seuil']} séries.", table(["Démographie", "Classe de base"], [[b["libelle"], b["classe"]] for b in bases]),
        "## Genre → archétype", table(["Genre", "Archétype", "Poids"], [[g["genre"], label.get(g["archetype"], "aucun"), g["poids"]] for g in sorted(raw["02"]["genres"], key=lambda g: (label.get(g["archetype"], "~"), -g["poids"], g["genre"]))]),
        "## Archétype et démographie → titre", table(["Famille", "Archétype", *(b["libelle"] for b in bases)], [[c["famille"], c["libelle"], *(c["titres"][b["code"]] for b in bases)] for c in classes]),
        "## Archétype → rôle, et effet du pouvoir sans technique", table(["Archétype", "Rôle"], [[c["libelle"], c["role"]] for c in classes]),
        "## Titres en plus", table(["Titre", "Compagnon", "Séries requises", "Part de la collection", "Parmi"], [[b["titre"], b["familier"], b["seuil"], f"{b['part'] * 100:.0f} %", ", ".join(s["titre"] for s in b["series"])] for b in raw["04"]["bonus"]]),
        "## Caractéristique → familles", table(["Caractéristique", "Familles"], [[c["libelle"], ", ".join(c["familles"])] for c in raw["05"]["caracteristiques"]]),
    ]
    return "\n\n".join(parts) + "\n"


def drawings(page, base):
    """{nom: svg} des dix portraits et du compagnon, couleurs écrites en clair. `base` sert app/static à sa racine."""
    page.route("**/export.html", lambda route: route.fulfill(content_type="text/html", body="<!DOCTYPE html><link rel=stylesheet href=/v4/css/tokens.css><link rel=stylesheet href=/v4/css/components.css><body>"))
    page.goto(f"{base}/export.html")
    found = {}
    for family, cat in [(f, False) for f in FAMILIES] + [("aucune", True)]:
        drawn = page.evaluate(DRAW, [family, cat])
        colors = sorted({c for p in drawn["paths"] for c in (p["fill"], p["stroke"]) if c != "none"} | set(drawn["sky"]))
        hexa = dict(zip(colors, page.evaluate(HEX, colors)))
        lines = []
        for p in drawn["paths"]:
            attrs = [f'd="{p["d"]}"', f'fill="{hexa.get(p["fill"], "none")}"']
            if p["stroke"] != "none":
                attrs.append(f'stroke="{hexa[p["stroke"]]}" stroke-width="{p["width"].removesuffix("px")}" stroke-linecap="round" stroke-linejoin="round"')
                if p["dash"] != "none":
                    attrs.append(f'stroke-dasharray="{p["dash"].replace("px", "").replace(",", "")}"')
            if p["opacity"] != "1":
                attrs.append(f'opacity="{p["opacity"]}"')
            if p["transform"]:
                attrs.append(f'transform="{p["transform"]}"')
            lines.append(f"  <path {' '.join(attrs)}/>")
        name = "compagnon-chat" if cat else {"Agilité": "agilite"}.get(family, family.lower())
        sky, night = (hexa[c] for c in drawn["sky"])
        found[name] = "\n".join(['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 300" width="480" height="600">',
                                 f'  <defs><radialGradient id="fond" cx=".5" cy=".4" r=".78"><stop stop-color="{sky}"/><stop offset="1" stop-color="{night}"/></radialGradient></defs>',
                                 '  <rect width="240" height="300" fill="url(#fond)"/>', *lines, "</svg>", ""])
    return found


class Quiet(http.server.SimpleHTTPRequestHandler):
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript"}

    def log_message(self, *args):
        pass


def images():
    from playwright.sync_api import sync_playwright
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(ROOT / "app" / "static")))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    folder = OUT / "illustrations"
    folder.mkdir(parents=True, exist_ok=True)
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page(viewport={"width": 480, "height": 600})
            found = drawings(page, f"http://127.0.0.1:{server.server_port}")
            bare = '<!DOCTYPE html><style>body{margin:0}svg{display:block}main{display:grid;grid-template-columns:repeat(5,240px);gap:16px;padding:16px;background:#fff}main svg{width:240px;height:300px;border-radius:16px}</style>'
            for name, svg in found.items():
                (folder / f"{name}.svg").write_text(svg, encoding="utf-8", newline="\n")
                page.set_content(bare + svg)
                page.screenshot(path=folder / f"{name}.png")
            page.set_viewport_size({"width": 1296, "height": 648})
            page.set_content(bare + "<main>" + "".join(s.replace('"fond"', f'"fond-{n}"').replace("#fond)", f"#fond-{n})") for n, s in found.items() if n != "compagnon-chat") + "</main>")
            page.screenshot(path=folder / "planche.png")
            browser.close()
    finally:
        server.shutdown()
    return len(found)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--images", action="store_true")
    args = parser.parse_args()
    (OUT / "matrices").mkdir(parents=True, exist_ok=True)
    for name, data in matrices().items():
        (OUT / "matrices" / name).write_bytes(data)
    (OUT / "TABLEAUX.md").write_text(tables(), encoding="utf-8", newline="\n")
    print("Matrices et tableaux à jour." + (f" {images()} dessins exportés." if args.images else ""))


if __name__ == "__main__":
    main()
