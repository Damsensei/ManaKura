"""Captures d'écran de la documentation (navigateur, données fictives) : clair et sombre, 1440 px et 390 px.

Usage : python tools/captures.py <dossier de sortie> [--port 8813]      (pip install -r requirements-dev.txt)
Relire les images, puis les copier dans docs/images. Deux lancements le même jour donnent les mêmes fichiers.
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
HEADERS = {"X-Requested-With": "fetch"}
LOGIN = {"username": "admin", "password": "motdepasse-dev"}
# {sid}, {vid} : une série et son tome 2, possédé et lu.
SCREENS = {
    "ordinateur": ((1440, 900), [("accueil", "/"), ("personnage", "/personnage"), ("collection", "/collection"), ("fiche", "/serie/{sid}/tome/{vid}"),
                                 ("statistiques", "/stats"), ("sauvegardes", "/parametres/sauvegardes")]),
    "telephone": ((390, 844), [("accueil", "/"), ("personnage", "/personnage"), ("collection", "/collection"), ("fiche", "/serie/{sid}"), ("achats", "/achats"),
                               ("magasin", "/magasin"), ("ventes", "/collection/ventes?liste=doubles"), ("importer", "/parametres/transfert")]),
}
UNDER_HEADER = """() => scrollBy(0, document.querySelector('#view nav.tabs').getBoundingClientRect().top
    - document.querySelector('.app-header').getBoundingClientRect().bottom - 16)"""


def shoot(browser, base, out, theme, kind):
    (width, height), screens = SCREENS[kind]
    mobile = kind == "telephone"
    errors = []
    context = browser.new_context(base_url=base, viewport={"width": width, "height": height}, color_scheme=theme, locale="fr-FR",
                                  is_mobile=mobile, has_touch=mobile, device_scale_factor=2 if mobile else 1, service_workers="block")
    context.add_init_script("if (location.host) localStorage.setItem('mt4:magasin-aide-vue', '1')")
    assert context.request.post("/api/login", data=LOGIN, headers=HEADERS).ok
    assert context.request.put("/api/settings", data={"monthly_budget": 250}, headers=HEADERS).ok
    data = context.request.get("/api/data").json()
    tome = min((v for v in data["volumes"] if v["state"] == "possede" and v["number"] == 2 and v["read"]), key=lambda v: (v["series"], v["id"]))
    series = next(e["series_id"] for e in data["editions"] if e["id"] == tome["edition_id"])
    page = context.new_page()
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("request", lambda r: errors.append(f"requête externe : {r.url}") if r.url.startswith("http") and not r.url.startswith(base) else None)
    for name, route in screens:
        page.goto("about:blank")
        page.goto("/#" + route.format(sid=series, vid=tome["id"]))
        page.locator("#view:not([aria-busy])").wait_for()
        page.wait_for_timeout(1200)
        if name == "fiche" and not mobile:
            page.evaluate(UNDER_HEADER)
            page.wait_for_timeout(400)
        assert page.evaluate("document.fonts.check('16px \"Inter\"') && document.documentElement.scrollWidth <= innerWidth"), (name, kind)
        assert not page.locator("#view .skeleton, #view .error-state").count(), (name, kind)
        page.screenshot(path=out / f"{name}-{kind}-{'clair' if theme == 'light' else 'sombre'}.png")
    context.close()
    assert not errors, errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--port", default="8813")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    base, data = f"http://127.0.0.1:{args.port}", tempfile.mkdtemp()
    subprocess.run([sys.executable, "tools/devdata.py", "--profile", "complexe", "--data-dir", data], cwd=ROOT, check=True, capture_output=True)
    env = {**os.environ, "DATA_DIR": data, "SCHEDULER_ENABLED": "false", "COOKIE_SECURE": "false", "ADMIN_USER": LOGIN["username"],
           "ADMIN_PASSWORD": LOGIN["password"], "SESSION_SECRET": "d" * 40, "MANGACOLLEC_USER": ""}
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", args.port], cwd=ROOT, env=env,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(base + "/health", timeout=1)
                break
            except OSError:
                time.sleep(.2)
        with sync_playwright() as p:
            # Chromium complet, en français : les champs de date affichent jj/mm/aaaa.
            browser = p.chromium.launch(channel="chromium", args=["--lang=fr-FR"], env={**os.environ, "LANGUAGE": "fr", "LANG": "fr_FR.UTF-8"})
            for theme in ("light", "dark"):
                for kind in SCREENS:
                    shoot(browser, base, args.out, theme, kind)
    finally:
        server.terminate()
        server.wait()
        shutil.rmtree(data, ignore_errors=True)
    print(f"{len(list(args.out.glob('*.png')))} captures dans {args.out}")


if __name__ == "__main__":
    main()
