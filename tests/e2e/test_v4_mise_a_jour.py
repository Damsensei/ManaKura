"""Mise à jour en un geste : application Android simulée (pont et moteur factices), carte du serveur.

Lancement : E2E=1 python -m unittest tests.e2e.test_v4_mise_a_jour -v"""
import unittest
from datetime import datetime, timedelta, timezone

from tests.e2e import test_e2e as base

NEW = {"version": "9.9.9", "code": 9999, "size": 26_000_000, "sha256": "a" * 64, "newer": True, "started": False, "problem": None, "source": "github"}
# Ce que répond Android : non autorisé d'abord, puis une installation annulée. Chaque appel est noté dans `window.calls`.
BRIDGE = """{ const phone = { code: 1, allowed: false, notify: window.name !== 'muet', silent: true, metered: true, installed: false, result: null };
  window.calls = [];
  const back = () => setTimeout(() => window.dispatchEvent(new Event('mt4:retour')), 50);
  window.MangaTrackApp = { postMessage(m) { if (typeof m !== 'string') return;
    const { t, id } = JSON.parse(m); let value = null; window.calls.push(t);
    if (t === 'update') value = { ...phone };
    if (t === 'update-allow') { phone.allowed = true; value = true; back(); }
    if (t === 'update-notify') { value = true; phone.notify = true; back(); }
    if (t === 'install') { phone.result = window.quiet ? 'Installation bloquée par ce téléphone (protection ou règle de l\\'appareil).' : 'Installation annulée. Le fichier vérifié est gardé : vous pouvez recommencer.'; value = true; if (!window.quiet) back(); }
    setTimeout(() => this.onmessage({ data: JSON.stringify({ id, value }) })); } }; }"""


@unittest.skipUnless(base.os.getenv("E2E") == "1" and base.sync_playwright, "E2E=1 et Playwright requis")
class UpdateTests(unittest.TestCase):
    setUpClass = classmethod(base.BrowserTests.setUpClass.__func__)
    tearDownClass = classmethod(base.BrowserTests.tearDownClass.__func__)
    seed = classmethod(base.BrowserTests.seed.__func__)
    open = base.BrowserTests.open
    settle = base.BrowserTests.settle
    assert_no_overflow = base.BrowserTests.assert_no_overflow

    def phone(self, path="/#/", **own):
        context, page, external, errors = self.open(390, 844)
        page.set_default_timeout(8000)
        page.add_init_script(BRIDGE)
        state = {"phone": True, "admin": True, "installed": {"version": "0.13.2", "code": 1302}, "auto": False, "notify": True, "download": True, "wifi": True, "install": False,
                 "checked_at": None, "error": None, "retry_at": None, "latest": None, "ready": None, "postponed": False, "served": None, "releases_url": "",
                 "progress": {"running": False, "done": 0, "total": 0, "error": None}, "offer": NEW, "asked": [], **own}

        def engine(route):
            request, path = route.request, route.request.url.split("/application")[-1]
            if request.method != "GET":
                state["asked"].append((path or "réglages", request.post_data_json))
            if request.method == "PUT":
                values = request.post_data_json
                state["postponed"] = bool(values.get("postpone")) or state["postponed"]
                state.update({k: values[k] for k in ("auto", "notify") if k in values})
            elif path == "/verifier":
                state.update(latest=state["offer"], checked_at="2099-01-01T00:00:00+00:00")
            elif path == "/telecharger":
                state["progress"] = {"running": True, "done": 1000, "total": NEW["size"], "error": None}
            elif state["progress"]["running"]:  # fini à la lecture suivante
                state["progress"] = {**state["progress"], "running": False}
                state["ready"] = {k: NEW[k] for k in ("code", "version", "size", "sha256")}
            route.fulfill(json={k: v for k, v in state.items() if k not in ("asked", "offer")})
        page.route("**/api/versions/application**", engine)
        page.route("**/api/liaison", lambda r: r.fulfill(json={"linked": False}))
        page.goto(path)
        page.reload()
        self.settle(page)
        return context, page, state, external, errors

    def test_one_button_from_the_home_page(self):
        context, page, state, external, errors = self.phone()
        try:
            # Rien n'est cherché sans accord ; la question n'est posée qu'une fois.
            notice = page.locator("[data-testid=maj]")
            notice.get_by_text("Être prévenu des nouvelles versions").wait_for()
            self.assertEqual(state["asked"], [])
            self.assert_no_overflow(page, "question")
            notice.get_by_role("button", name="Oui, me prévenir").click()
            notice.get_by_text("MangaTrack 9.9.9 est disponible").wait_for()
            self.assertEqual(state["asked"][0], ("réglages", {"auto": True}))
            self.assertIn("update-plan", page.evaluate("window.calls"))
            page.screenshot(path=str(base.SHOTS / "maj-accueil-390.png"))
            notice.get_by_role("button", name="Mettre à jour").click()
            dialog = page.get_by_role("dialog", name="Mettre à jour")
            dialog.get_by_text("Pas de Wi-Fi").wait_for()  # forfait mobile : demandé avant de télécharger
            self.assertNotIn("/telecharger", [a[0] for a in state["asked"]])
            dialog.get_by_role("button", name="Télécharger").click()
            dialog.get_by_role("button", name="Ouvrir le réglage d'Android").click()
            dialog.get_by_text("Installation annulée").wait_for()
            self.assert_no_overflow(page, "fenêtre")
            page.screenshot(path=str(base.SHOTS / "maj-fenetre-390.png"))
            # Un essai de plus ne retélécharge rien ; un refus muet d'Android est montré aussi.
            page.evaluate("window.quiet = true")
            dialog.get_by_role("button", name="Réessayer").click()
            dialog.get_by_text("Installation bloquée").wait_for()
            self.assertEqual([a[0] for a in state["asked"]].count("/telecharger"), 1)
            self.assertEqual(page.evaluate("window.calls.filter((c) => c === 'install').length"), 2)
            dialog.get_by_role("button", name="Fermer").click()
            notice.get_by_text("déjà téléchargée").wait_for()
            notice.get_by_role("button", name="Plus tard").click()
            notice.wait_for(state="detached")
            page.reload()
            self.settle(page)
            page.wait_for_timeout(500)
            self.assertEqual(notice.count(), 0)
            self.assertEqual((external, errors), ([], []))
        finally:
            context.close()

    def test_home_page_searches_again_after_an_hour(self):
        """Une version peut suivre l'autre le même jour ; avant une heure, ou sur le forfait mobile en Wi-Fi seul, rien n'est demandé."""
        ago = lambda minutes: (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()
        for minutes, wifi, expected in ((90, False, True), (30, False, False), (90, True, False)):
            with self.subTest(minutes=minutes, wifi=wifi):
                context, page, state, _external, _errors = self.phone(auto=True, wifi=wifi, checked_at=ago(minutes))
                try:
                    page.wait_for_timeout(600)
                    self.assertEqual("/verifier" in [a[0] for a in state["asked"]], expected)
                    self.assertEqual(page.get_by_text("MangaTrack 9.9.9 est disponible").count(), int(expected))
                finally:
                    context.close()

    def test_refusal_is_remembered_and_nothing_is_searched(self):
        context, page, state, _external, _errors = self.phone()
        try:
            page.get_by_role("button", name="Non merci").click()
            page.reload()
            self.settle(page)
            page.wait_for_timeout(500)
            self.assertEqual(page.locator("[data-testid=maj]").count(), 0)
            self.assertEqual(state["asked"], [])
        finally:
            context.close()

    def test_settings_page_button(self):
        for offer, expected in ((None, "MangaTrack est à jour (version 0.13.2)"), ({**NEW, "problem": "Votre serveur est plus ancien."}, "Votre serveur est plus ancien.")):
            with self.subTest(expected):
                context, page, state, _external, _errors = self.phone("/#/parametres/mises-a-jour", offer=offer)
                try:
                    page.get_by_role("button", name="Rechercher une mise à jour").click()
                    dialog = page.get_by_role("dialog", name="Mettre à jour")
                    dialog.get_by_text(expected).wait_for()
                    self.assertEqual([a[0] for a in state["asked"]], ["/verifier"])  # rien n'est pris sans accord
                    dialog.get_by_role("button", name="Fermer").click()
                    page.get_by_role("button", name="Mettre à jour vers 9.9.9" if offer else "Rechercher une mise à jour").wait_for()
                    self.assert_no_overflow(page, "aide")
                finally:
                    context.close()

    def test_notification_can_be_allowed_and_switched_off(self):
        context, page, state, external, errors = self.phone(auto=True, latest=NEW, checked_at="2099-01-01T00:00:00+00:00")
        try:
            home = page.locator("[data-testid=maj]")
            home.get_by_text("MangaTrack 9.9.9 est disponible").wait_for()
            # Android refuse les notifications : dit clairement, avec de quoi les autoriser.
            page.evaluate("window.name = 'muet'")
            page.goto("/#/parametres/mises-a-jour")
            page.reload()
            self.settle(page)
            page.get_by_text("Android bloque les notifications").wait_for()
            self.assert_no_overflow(page, "bloquées")
            page.screenshot(path=str(base.SHOTS / "maj-reglages-390.png"), full_page=True)
            page.get_by_role("button", name="Autoriser les notifications").click()
            page.get_by_text("Android bloque les notifications").wait_for(state="detached")
            self.assertIn("update-notify", page.evaluate("window.calls"))
            # Coupé : ni notification (moteur), ni annonce sur l'accueil. Le bouton de mise à jour reste.
            switch = page.get_by_role("switch", name="Me prévenir quand une version est disponible")
            self.assertTrue(switch.is_checked())
            page.get_by_text("Me prévenir quand une version est disponible").click()
            page.wait_for_function("!document.querySelectorAll('.settings-content [role=switch]')[1].checked")
            self.assertEqual(state["asked"][-1], ("réglages", {"notify": False}))
            page.get_by_role("button", name="Mettre à jour vers 9.9.9").wait_for()
            page.goto("/#/")
            page.reload()
            self.settle(page)
            page.wait_for_timeout(500)
            self.assertEqual(home.count(), 0)
            # Notification touchée : l'application ouverte va à la rubrique.
            page.evaluate("window.dispatchEvent(new Event('mt4:maj', { cancelable: true }))")
            page.wait_for_url("**/#/parametres/mises-a-jour")
            self.assertEqual((external, errors), ([], []))
        finally:
            context.close()

    def test_permission_is_asked_once_on_the_home_page(self):
        context, page, state, _external, _errors = self.phone(auto=True, checked_at="2099-01-01T00:00:00+00:00")
        try:
            page.evaluate("window.name = 'muet'")
            page.reload()
            self.settle(page)
            notice = page.locator("[data-testid=maj]")
            notice.get_by_text("Recevoir une notification").wait_for()
            notice.get_by_role("button", name="Non merci").click()
            page.reload()
            self.settle(page)
            page.wait_for_timeout(500)
            self.assertEqual(notice.count(), 0)
            self.assertNotIn("update-notify", page.evaluate("window.calls"))
            self.assertEqual(state["asked"], [])
        finally:
            context.close()

    def test_server_message_can_be_switched_off(self):
        context, page, _external, _errors = self.open(390, 844)
        try:
            page.route("**/api/system/update", lambda r: r.fulfill(json={"enabled": True, "current": "0.15.0", "repo": "Damsensei/MangaTrack", "update_available": True, "error": None, "checked_at": None,
                                                                        "releases_url": "https://example.org", "latest": {"version": "9.9.9", "name": None, "notes": "", "url": None, "published_at": None}}))
            page.goto("/#/parametres/mises-a-jour")
            page.reload()
            message = page.get_by_text("Nouvelle version de MangaTrack disponible : 9.9.9")
            message.wait_for()
            page.get_by_text("Me prévenir sur cet appareil").click()
            page.evaluate("localStorage.removeItem('mt4:maj-annoncee')")
            page.reload()
            self.settle(page)
            page.wait_for_timeout(800)
            self.assertEqual(message.count(), 0)
            self.assertFalse(page.get_by_role("switch", name="Me prévenir sur cet appareil").is_checked())
        finally:
            context.close()

    def test_server_command_can_be_copied(self):
        context, page, _external, _errors = self.open(390, 844)
        try:
            page.route("**/api/system/update", lambda r: r.fulfill(json={"enabled": True, "current": "0.13.2", "repo": "Damsensei/MangaTrack", "update_available": True, "error": None, "checked_at": None,
                                                                        "releases_url": "https://example.org", "latest": {"version": "9.9.9", "name": None, "notes": "", "url": None, "published_at": None}}))
            page.goto("/#/parametres/mises-a-jour")
            page.reload()
            self.settle(page)
            self.assertIn("docker compose up -d --build", page.get_by_label("Commande de mise à jour").input_value())
            # Le site ne gère que sa version ; de l'application, il ne reste que le numéro.
            self.assertEqual(page.locator(".settings-content .card").count(), 1)
            page.locator(".settings-content dt", has_text="Application Android").wait_for()
            self.assertEqual(page.get_by_role("button", name="Télécharger").count(), 0)
            self.assert_no_overflow(page, "commande")
        finally:
            context.close()


if __name__ == "__main__":
    unittest.main()
