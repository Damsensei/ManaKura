/* Paramètres › Synchronisation, collection pas encore reliée : avec quel serveur, sous quel compte, et quoi synchroniser.
   Mêmes écrans dans l'application Android et sur un serveur Docker, qui peut se relier à un autre. Rien ne part vers
   ManaKura.fr avant qu'on le choisisse, et aucun mot de passe n'est demandé s'il ne répond pas.
   Contrats : POST /api/liaison/verifier, /connexion, /rattacher (app/link.py). */

import { send } from "../core/api.js";
import { isApp } from "../core/android.js";
import { currentCollection, loadCollections, openCollection } from "../core/collections.js";
import { Button, Check, Field, Notice, guard, h, input, select, toast } from "../core/ui.js";
import { card, form, settingsRow, submit } from "./parametres-common.js";

/** « SM-A546B », « Pixel 8 »…, ou l'adresse du serveur : nom affiché dans la liste des appareils de l'autre côté. */
export const deviceName = () => (isApp ? navigator.userAgent.match(/Android [\d.]+; ([^;)]+?)(?: Build|;|\))/)?.[1] || "Téléphone Android" : `Serveur ${location.hostname}`).slice(0, 60);
export const addressInput = (value = "") => input({ name: "url", inputmode: "url", autocapitalize: "none", autocomplete: "off", spellcheck: "false", required: true, placeholder: "192.168.1.10:10020", value });

/** Adresse vérifiée, certificat privé confirmé par l'utilisateur. → { origin, fingerprint }, ou null. */
export async function checkServer(url, button, confirmCertificate) {
  const found = await guard(button, () => send("/api/liaison/verifier", "POST", { url }, { noQueue: true }));
  return !found || (found.fingerprint && !await confirmCertificate(found)) ? null : found;
}

/** Carte « Synchroniser avec ». `codes` : cartes des autres moyens (code, invitation) ; `confirmCertificate` : voir parametres-synchro.js. */
export function chooserCard({ hub, codes, confirmCertificate, redraw }) {
  const here = currentCollection()?.name || "Ma collection";
  const next = h("div", { class: "stack", "aria-live": "polite" });
  const show = (...nodes) => {
    next.replaceChildren(...nodes);
    next.querySelector("input, select")?.focus({ preventScroll: true });
    next.scrollIntoView({ block: "nearest" });
  };
  const tools = { confirmCertificate, redraw, show };
  const choices = [
    { icon: "globe", label: hub.name, hint: "Sur Internet, avec votre compte : accessible de partout", key: "hub", run: async (e) => {
      const server = await checkServer(hub.origin, e.currentTarget, confirmCertificate);
      if (server) show(signInForm({ ...tools, hub, server }));
    } },
    { icon: "home", label: isApp ? "Mon serveur" : "Un autre serveur", hint: "Son adresse IP ou son nom, avec votre compte", key: "serveur", run: () => show(signInForm(tools)) },
    { icon: "plug", label: isApp ? "J'ai un code ou une invitation" : "J'ai un code", hint: "Donné par le serveur", key: "code", run: () => show(...codes()) },
  ];
  return h("div", { class: "stack" }, card("Synchroniser avec", isApp
    ? "Facultatif : sans serveur, tout reste sur ce téléphone. Il en faut un pour partager une collection ou la retrouver sur un autre appareil."
    : `Facultatif : relie « ${here} » à un autre serveur. Vous la modifiez d'un côté ou de l'autre, les deux restent à jour.`,
  h("ul", { class: "list settings-actions" }, choices.map((c) => settingsRow({ icon: c.icon, label: c.label, hint: c.hint, onClick: c.run, data: { choice: c.key } })))), next);
}

/** Appareil déjà relié : recevoir d'autres collections du même serveur, avec son compte. */
export function moreCard({ state, confirmCertificate, redraw }) {
  const next = h("div", { class: "stack", "aria-live": "polite" });
  const place = state.origin === state.hub?.origin ? state.hub.name : new URL(state.origin).hostname;
  const show = (node) => { next.replaceChildren(node); next.querySelector("input")?.focus({ preventScroll: true }); next.scrollIntoView({ block: "nearest" }); };
  const open = async (e) => {
    const server = await checkServer(state.origin, e.currentTarget, confirmCertificate);
    if (server) show(signInForm({ hub: { name: place }, server, confirmCertificate, redraw, show, account: state.account }));
  };
  return h("div", { class: "stack" }, card("Vos autres collections", `Ce téléphone n'a que celles qu'il a reçues. Connectez-vous à ${place} pour choisir les autres : vous passerez ensuite de l'une à l'autre d'un geste.`,
    h("div", { class: "btn-row" }, Button({ label: "Recevoir d'autres collections", icon: "download", onClick: open }))), next);
}

function signInForm({ hub, server: ready, confirmCertificate, redraw, show, account = "" }) {
  const url = hub ? null : addressInput();
  return card(hub ? `Se connecter à ${hub.name}` : "Se connecter à un serveur", "Le nom et le mot de passe que vous utilisez sur son site. Le mot de passe n'est pas enregistré ici.",
    form(async (data, button) => {
      const server = ready || await checkServer(url.value, button, confirmCertificate);
      if (!server) return;
      const found = await guard(button, () => send("/api/liaison/connexion", "POST", { url: server.origin, fingerprint: server.fingerprint,
        username: String(data.get("username")).trim(), password: String(data.get("password")), collection: currentCollection().id }, { noQueue: true })); // jamais dans la file hors ligne : elle est enregistrée
      if (found) show(pickForm({ found, place: hub?.name || new URL(server.origin).hostname, redraw }));
    },
    hub ? null : Field({ label: "Adresse du serveur", control: url, help: "La même que dans le navigateur." }),
    Field({ label: "Nom de connexion", control: input({ name: "username", value: account || "", autocomplete: "username", autocapitalize: "none", spellcheck: "false", required: true, maxlength: "100" }) }),
    Field({ label: "Mot de passe", control: input({ name: "password", type: "password", autocomplete: "current-password", required: true, maxlength: "200" }) }),
    h("div", { class: "form-actions" }, submit("Continuer"))));
}

/** Compte reconnu : que devient la collection affichée, et lesquelles du serveur recevoir à part. */
function pickForm({ found, place, redraw }) {
  const { local, can_create: canCreate } = found;
  const free = found.collections.filter((c) => !c.here);
  const mergeable = free.filter((c) => c.role !== "lecteur");
  const options = [canCreate ? ["creer", `L'ajouter à ${place}`] : null, ...mergeable.map((c) => [c.id, `La réunir avec « ${c.name} »`]), ["", "La garder ici seulement"]].filter(Boolean);
  const known = found.collections.filter((c) => c.here).map((c) => c.name);
  const possible = !local.linked && options.length > 1;
  const fate = possible ? select({ name: "here", value: canCreate && (!local.empty || !free.length) ? "creer" : "" }, options) : null;
  const boxes = free.map((c) => {
    const box = Check({ label: c.role === "lecteur" ? `${c.name} (consultation)` : c.name, name: "receive", checked: isApp || local.empty });
    box.querySelector("input").value = c.id;
    return box;
  });
  const follow = () => boxes.forEach((box) => { const field = box.querySelector("input"); field.disabled = field.value === fate?.value; });
  fate?.addEventListener("change", follow);
  follow();
  const title = `Connecté à ${place} : ${found.account}`;
  if (!possible && !free.length) {
    return card(title, null, Notice({ text: known.length ? `Tout est déjà synchronisé : ${known.join(", ")}.`
      : "Ce compte n'ouvre encore aucune collection, et ce serveur n'autorise pas à en ajouter. Demandez à son administrateur." }));
  }
  return card(title, "Choisissez ce qui se synchronise. Une copie de sécurité est faite avant le premier échange.",
    form(async (data, button) => {
      const done = await guard(button, () => send("/api/liaison/rattacher", "POST", { collection: local.id, here: fate?.value || null, receive: data.getAll("receive"), name: deviceName() }, { noQueue: true }));
      if (!done) return;
      await loadCollections();
      toast("C'est relié : premier échange en cours.", { tone: "success" });
      if (done.collection === currentCollection()?.id) redraw(); else await openCollection(done.collection, { force: true, target: "/collection" });
    },
    fate ? Field({ label: `« ${local.name} », ${isApp ? "sur ce téléphone" : "sur ce serveur"}`, control: fate, help: "Réunir garde les tomes des deux côtés." }) : null,
    boxes.length ? h("fieldset", { class: "field stack-s" }, h("legend", { class: "field-label", text: `À recevoir de ${place}, chacune à part` }), boxes) : null,
    known.length ? h("p", { class: "small muted", text: `Déjà synchronisées : ${known.join(", ")}.` }) : null,
    h("div", { class: "form-actions" }, submit("Synchroniser"))));
}

/** Page ouverte sur ManaKura.fr : il n'a pas à se relier à lui-même. */
export const hubCard = (hub, username) => card(`Vous êtes sur ${hub.name}`, "Vos collections sont ici : ce site est le serveur avec lequel vos autres appareils se synchronisent.",
  h("p", { class: "small" }, "Sur un téléphone ou sur votre propre serveur : Paramètres › Synchronisation › ", h("strong", { text: hub.name }), ", puis ", username ? ["votre nom ", h("strong", { text: username })] : "votre nom", " et votre mot de passe."));
