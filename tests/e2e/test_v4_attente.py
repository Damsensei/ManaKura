"""Serveur muet : la requête part, aucune réponse n'arrive. Un chargement finit toujours par un message et « Réessayer »,
jamais par un squelette sans fin. L'horloge de la page est avancée : pas d'attente réelle.

Lancement : E2E=1 python -m unittest tests.e2e.test_v4_attente -v
"""
import contextlib
import unittest

from tests.e2e import test_e2e as base

try:
    from playwright.sync_api import Error as base_error
except ImportError:
    base_error = Exception

H = {"X-Requested-With": "fetch"}
PAGES = ("lecture", "lecture/a-commencer", "lecture/historique", "lecture/terminees", "collection/prets", "collection/doublons", "collection/ventes", "collection/createurs", "collection/idees",
         "achats", "achats/envies", "achats/budget", "achats/plan", "stats", "stats/lecture", "stats/finances", "createur/local:x", "decouverte/1", "histoire", "magasin",
         "parametres/donnees", "parametres/collections", "parametres/transfert", "parametres/sauvegardes", "parametres/synchro", "parametres/prix",
         "parametres/connecteurs", "parametres/notifications", "parametres/apparence", "parametres/compte", "parametres/aide", "parametres/mises-a-jour", "parametres/avance",
         "parametres/ecarts")
SETTLED = "() => !document.querySelector('#view .skeleton, #view[aria-busy]') && document.querySelector('#view').innerText.trim() !== ''"
WAITING = "() => [...document.querySelectorAll('#view .skeleton')].map((e) => e.parentElement.className)"


@unittest.skipUnless(base.os.getenv("E2E") == "1" and base.sync_playwright, "E2E=1 et Playwright requis")
class SilentServerTests(unittest.TestCase):
    setUpClass = classmethod(base.BrowserTests.setUpClass.__func__)
    tearDownClass = classmethod(base.BrowserTests.tearDownClass.__func__)
    seed = classmethod(base.BrowserTests.seed.__func__)

    def context(self):
        context = self.browser.new_context(base_url=self.base, viewport={"width": 390, "height": 844}, service_workers="block")
        self.addCleanup(context.close)
        context.request.post("/api/login", data={"username": "admin", "password": base.PASSWORD}, headers=H)
        page = context.new_page()
        page.clock.install()
        return context, page

    def silence(self, page, pattern="**/api/**"):
        """Requêtes retenues sans réponse ; renvoie de quoi rétablir le serveur."""
        held = []
        page.route(pattern, held.append)

        def restore():
            page.unroute(pattern)
            for route in held:
                with contextlib.suppress(base_error):  # requête déjà abandonnée par la page
                    route.abort()
        return restore

    def pass_time(self, page):
        """Avance l'horloge de la page jusqu'à ce que plus rien ne charge. Une machine occupée met plus de temps réel à charger
        un module ou à lancer une requête : l'horloge a pu passer avant, d'où les tours en plus. Un vrai squelette sans fin
        est encore là au dernier."""
        for turn in range(40):
            page.clock.run_for(35000)
            page.wait_for_timeout(50)
            if turn >= 3 and page.evaluate(SETTLED):  # une page peut enchaîner deux lectures
                return

    def test_every_page_gives_up_waiting(self):
        for route in (*PAGES, "serie/{id}", "serie/{id}/casting", "serie/{id}/univers", "serie/{id}/infos"):
            with self.subTest(route=route):
                context, page = self.context()
                series = context.request.get("/api/data").json()["editions"][0]["series_id"]
                page.goto("/")
                page.locator("#view [data-widget]").first.wait_for()
                restore = self.silence(page)
                page.evaluate("document.querySelectorAll('#view > *').forEach((e) => { e.dataset.before = ''; })")
                page.goto("/#/" + route.format(id=series))
                page.locator("#view > :not([data-before])").first.wait_for()  # la page demandée, plus l'accueil
                self.pass_time(page)
                self.assertEqual(page.evaluate(WAITING), [])
                self.assertNotEqual(page.locator("#view").inner_text().strip(), "")
                restore()

    def test_home_blocks_give_up_waiting(self):
        context, page = self.context()
        page.add_init_script("localStorage.setItem('mt4:prefs', JSON.stringify({ home: { shown: ['lecture'] } }))")  # un widget qui lit le serveur
        restore = self.silence(page, lambda url: "/api/" in url and not url.endswith(("/api/data", "/api/todos", "/api/status")))
        with page.expect_request("**/api/preferences"):  # partie avant d'avancer l'horloge, sinon rien n'expire
            page.goto("/")
        page.locator("#view .home > .skeleton, #view .home > * > .skeleton").first.wait_for()  # préférences attendues : jamais un écran vide
        self.assertEqual(page.locator("#view [data-widget]").count(), 0)
        page.clock.run_for(35000)  # disposition de l'appareil
        page.locator("#view [data-widget] .skeleton").first.wait_for()
        self.pass_time(page)
        self.assertEqual(page.evaluate(WAITING), [])
        page.locator("#view [data-widget] .error-state").get_by_text("ne répond pas").first.wait_for()
        restore()

    def test_first_load_then_retry(self):
        context, page = self.context()
        restore = self.silence(page, "**/api/data")
        page.goto("/", wait_until="commit")
        page.locator("#view .skeleton").first.wait_for()
        self.pass_time(page)
        page.get_by_text("ne répond pas").first.wait_for()
        restore()
        page.get_by_role("button", name="Réessayer").click()
        page.locator("#view [data-widget]").first.wait_for()

    def test_settings_then_retry(self):
        context, page = self.context()
        page.goto("/")
        page.locator("#view [data-widget]").first.wait_for()
        restore = self.silence(page, "**/api/sources")
        page.goto("/#/parametres/connecteurs")
        page.locator("#view .skeleton").first.wait_for()
        page.clock.run_for(20000)
        self.assertEqual(page.locator("#view .error-state").count(), 0)  # lent n'est pas en panne
        self.pass_time(page)
        page.locator("#view .error-state").get_by_text("ne répond pas").wait_for()
        restore()
        page.get_by_role("button", name="Réessayer").click()
        page.locator("#view").get_by_text("Votre collection est la référence").wait_for()


if __name__ == "__main__":
    unittest.main()
