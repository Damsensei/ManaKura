/* Paramètres › Synchronisation.
   - Dans l'application Android : serveur associé (facultatif), échange, écarts à trancher.
     Routes : /api/liaison (app/link.py).
   - Sur un serveur : installer l'application, associer un téléphone, révoquer.
     Routes : /api/appareils (app/devices.py). */

import * as store from "../core/store.js";
import * as offline from "../core/offline.js";
import { get, send } from "../core/api.js";
import { isApp, pendingLink } from "../core/android.js";
import { Button, EmptyState, Field, Modal, Notice, Tag, confirmDialog, guard, h, input, toast } from "../core/ui.js";
import { dateTime, num, plural } from "../core/format.js";
import { card, form, submit } from "./parametres-common.js";

const MOBILE_DOC = "https://github.com/Damsensei/MangaTrack/blob/main/docs/MOBILE.md";
const docLink = (text) => h("a", { href: MOBILE_DOC, target: "_blank", rel: "noopener noreferrer", text });

export const renderSync = (redraw) => (isApp ? renderPhone(redraw) : renderServer(redraw));

// ------------------------------------------------------------------ dans l'application Android
async function renderPhone(redraw) {
  const [state, link] = await Promise.all([get("/api/liaison"), pendingLink()]);
  if (!state.linked) return [joinCard(link, redraw)];
  const conflicts = state.conflicts ? await get("/api/liaison/conflits") : [];
  return [
    link?.code ? Notice({ tone: "warn", text: `Ce téléphone est déjà associé à ${state.origin}. Dissociez-le d'abord pour changer de serveur.` }) : null,
    linkedCard(state, redraw), conflicts.length ? conflictsCard(conflicts, redraw) : null,
  ];
}

function joinCard(link, redraw) {
  const url = input({ name: "url", inputmode: "url", autocapitalize: "none", autocomplete: "off", spellcheck: "false", required: true, placeholder: "192.168.1.10:10020", value: link?.url || "" });
  const code = input({ name: "code", autocapitalize: "characters", autocomplete: "off", spellcheck: "false", required: true, minlength: "8", maxlength: "20", placeholder: "ABCDE-FGHJK", value: link?.code || "" });
  return card("Synchroniser avec un serveur", "Facultatif : MangaTrack fonctionne entièrement sur ce téléphone. Avec un serveur MangaTrack, vos deux collections restent identiques, même après des modifications hors ligne.",
    form(async (_data, button) => {
      const found = await guard(button, () => send("/api/liaison/verifier", "POST", { url: url.value }));
      if (!found) return;
      if (found.fingerprint && !await confirmCertificate(found)) return;
      const done = await guard(button, () => send("/api/liaison", "POST", { url: found.origin, code: code.value, fingerprint: found.fingerprint, name: deviceName() }));
      if (!done) return;
      toast("Téléphone associé : premier échange en cours.", { tone: "success" });
      redraw();
    },
    Field({ label: "Adresse du serveur", control: url, help: "La même que dans le navigateur de l'ordinateur." }),
    Field({ label: "Code d'association", control: code, help: "Sur le serveur : Paramètres › Synchronisation › Associer un téléphone." }),
    h("div", { class: "form-actions" }, submit("Associer"))));
}

/** « SM-A546B », « Pixel 8 »… : nom affiché dans la liste des téléphones du serveur. */
const deviceName = () => (navigator.userAgent.match(/Android [\d.]+; ([^;)]+?)(?: Build|;|\))/)?.[1] || "Téléphone Android").slice(0, 60);

function confirmCertificate({ origin, fingerprint }) {
  return Modal({
    title: "Certificat privé",
    content: h("div", { class: "stack" },
      h("p", { text: `${origin} utilise son propre certificat, comme prévu par l'installation Docker de MangaTrack. Continuez si vous êtes sur votre réseau : ce téléphone n'acceptera ensuite que ce certificat.` }),
      h("p", { class: "small muted" }, "Empreinte SHA-256, à comparer si vous avez un doute (", docLink("comment faire"), ") :"),
      h("code", { class: "fingerprint", text: fingerprint })),
    actions: [{ label: "Annuler", variant: "ghost", value: false }, { label: "Faire confiance", variant: "primary", value: true }],
  }).closed.then((v) => v === true);
}

function linkedCard(state, redraw) {
  const exchange = (answer) => (e) => guard(e.currentTarget, async () => {
    const after = await send("/api/liaison/echanger", "POST", answer ? { answer } : {});
    if (after.error && !after.blocked) toast(after.error, { tone: "error" });
    else if (!after.blocked) toast(after.sent + after.received ? `Échange terminé : ${num(after.sent)} envoyés, ${num(after.received)} reçus.` : "Tout est déjà à jour.", { tone: "success" });
    await store.revalidate({ delay: 0 });
    redraw();
  });
  const status = state.running ? Tag("Échange en cours…", { icon: "sync" })
    : state.error ? Tag("En attente", { tone: "loan", icon: "alert" })
      : state.conflicts ? Tag(plural(state.conflicts, "écart à trancher", "écarts à trancher"), { tone: "loan", icon: "alert" }) : Tag("À jour", { tone: "read", icon: "check" });
  if (state.running) setTimeout(() => { if (location.hash.includes("/parametres/synchro")) redraw(); }, 2000);
  const gone = state.blocked && (state.blocked.direction === "recus"
    ? { text: `${plural(state.blocked.count, "élément présent", "éléments présents")} sur ce téléphone n'existe plus sur le serveur. C'est normal après un grand tri ; pas après une restauration du serveur.`,
      keep: "Les garder et les renvoyer", follow: "Les supprimer ici aussi" }
    : { text: `${plural(state.blocked.count, "élément présent", "éléments présents")} sur le serveur n'existe plus sur ce téléphone.`,
      keep: "Les reprendre du serveur", follow: "Les supprimer du serveur aussi" });
  return card("Synchronisation", "Automatique quand l'application est ouverte et que le serveur est joignable. Hors ligne, vos modifications attendent ici.",
    gone ? Notice({ tone: "warn", text: gone.text }, h("div", { class: "btn-row" },
      Button({ label: gone.keep, variant: "primary", onClick: exchange("garder") }),
      Button({ label: gone.follow, variant: "danger", onClick: exchange("suivre") })))
      : state.error ? Notice({ tone: "warn", text: state.error }, state.outdated === "application"
        ? h("div", { class: "btn-row" }, Button({ label: "Mettre l'application à jour", icon: "download", variant: "primary", href: "#/parametres/mises-a-jour" })) : null) : null,
    h("dl", { class: "kv" },
      h("dt", { text: "Serveur" }), h("dd", { text: state.origin }),
      h("dt", { text: "État" }), h("dd", {}, status),
      h("dt", { text: "Dernier échange" }), h("dd", { text: state.last_ok ? dateTime(state.last_ok) : "Pas encore" })),
    h("div", { class: "btn-row" },
      Button({ label: "Synchroniser maintenant", icon: "sync", variant: "primary", attrs: { disabled: state.running }, onClick: exchange() }),
      Button({ label: "Dissocier", icon: "x", variant: "ghost", onClick: async (e) => {
        const button = e.currentTarget;
        if (!await confirmDialog({ title: "Dissocier ce téléphone ?", text: "Votre collection reste sur le téléphone et sur le serveur, mais elles ne seront plus synchronisées.", confirmLabel: "Dissocier" })) return;
        await guard(button, () => send("/api/liaison", "DELETE"), { success: "Téléphone dissocié." });
        redraw();
      } })));
}

const FIELD_NAMES = {
  paid_price: "Prix payé", purchase_date: "Date d'achat", purchased_at: "Date d'achat", shop: "Boutique", condition: "État", special: "Particularités",
  location: "Emplacement", note: "Note", rating: "Note sur 10", priority: "Priorité", favorite: "Favori", wish: "Envie", used_target: "Prix d'occasion visé",
  status: "Statut", price: "Prix", label: "Libellé", name: "Nom", title: "Titre", owned: "Possédé", following: "Suivi", value: "Valeur", amount: "Montant",
  unit_price: "Prix unitaire", returned_at: "Rendu le", lent_at: "Prêté le", borrower: "Emprunteur", read_at: "Lu le", release_date: "Sortie",
  target_price: "Prix visé", ordered_at: "Commandé le", received_at: "Reçu le", expected_at: "Attendu le", shipping: "Port", refund: "Remboursement",
  sold_price: "Prix de revente", sold_at: "Vendu le", isbn: "ISBN", number: "Numéro", image_url: "Couverture", gift: "Liste cadeaux",
};
const YES_NO = new Set(["favorite", "wish", "owned", "following", "gift"]);

function shown(field, value) {
  if (value === null || value === undefined || value === "") return "vide";
  if (YES_NO.has(field)) return Number(value) > 0 ? "oui" : "non";
  const text = String(value);
  return /^[[{]/.test(text) || text.length > 120 ? "version modifiée" : text.replace(/^"|"$/g, "");
}

function conflictsCard(conflicts, redraw) {
  const decide = (choice, item) => (e) => guard(e.currentTarget, async () => {
    await send("/api/liaison/conflits", "POST", item ? { choice, table: item.table, key: item.key } : { choice });
    toast("Choix enregistré : il partira au prochain échange.", { tone: "success" });
    await store.revalidate({ delay: 0 });
    redraw();
  });
  const row = (c) => h("li", { class: "stack-s sync-conflict" },
    h("strong", { text: c.label }),
    c.deleted ? h("p", { class: "small", text: c.deleted === "telephone" ? "Supprimé sur ce téléphone, modifié sur le serveur." : "Modifié sur ce téléphone, supprimé sur le serveur." })
      : h("dl", { class: "kv" }, c.fields.flatMap((f) => [h("dt", { text: FIELD_NAMES[f.name] || f.name }),
        h("dd", { text: `téléphone : ${shown(f.name, f.mine)} · serveur : ${shown(f.name, f.theirs)}` })])),
    h("ul", { class: "small stack-s list-plain" }, [["Garder le téléphone", c.effects.telephone], ["Garder le serveur", c.effects.serveur]].map(([label, effect]) => (
      h("li", {}, h("strong", { text: `${label} : ` }), effect)))),
    h("div", { class: "btn-row" },
      Button({ label: "Garder le téléphone", size: "small", onClick: decide("telephone", c) }),
      Button({ label: "Garder le serveur", size: "small", onClick: decide("serveur", c) })));
  return card(plural(conflicts.length, "écart à trancher", "écarts à trancher"), "Le téléphone et le serveur se contredisent. Rien ne change tant que vous n'avez pas choisi.",
    h("ul", { class: "stack list-plain" }, conflicts.slice(0, 50).map(row)),
    conflicts.length > 50 ? h("p", { class: "small muted", text: `… et ${num(conflicts.length - 50)} autres.` }) : null,
    conflicts.length > 1 ? h("p", { class: "small muted", text: "« Tout garder » applique le même choix à chaque écart, avec l'effet indiqué sur sa ligne." }) : null,
    conflicts.length > 1 ? h("div", { class: "btn-row" },
      Button({ label: "Tout garder du téléphone", variant: "ghost", onClick: decide("telephone") }),
      Button({ label: "Tout garder du serveur", variant: "ghost", onClick: decide("serveur") })) : null);
}

// ------------------------------------------------------------------ sur un serveur
async function renderServer(redraw) {
  const [mobile, devices] = await Promise.all([get("/api/mobile").catch(() => null), get("/api/appareils")]);
  return [installCard(mobile?.apk), devicesCard(devices, redraw)];
}

function installCard(apk) {
  const prompt = offline.getInstallPrompt();
  const ios = /iphone|ipad|ipod/i.test(navigator.userAgent);
  return card("Installer sur un téléphone", "MangaTrack complet sur le téléphone, avec ou sans serveur. Votre collection y reste, même hors ligne.",
    apk ? h("div", { class: "btn-row" }, Button({ label: `Télécharger (${num(Math.round(apk.size / 1e6))} Mo)`, icon: "download", variant: "primary", href: apk.url, attrs: { download: "MangaTrack.apk" } }),
      h("span", { class: "small muted", text: `Version ${apk.version}, Android 10 ou plus récent` }))
      : Notice({ text: "Ce serveur ne contient pas l'application : téléchargez-la sur GitHub." }),
    h("p", { class: "small" }, h("strong", { text: ios ? "Votre iPhone ou iPad : " : "iPhone, iPad : " }), "ouvrez cette page dans Safari, puis Partager › « Sur l'écran d'accueil ». Le serveur reste nécessaire."),
    prompt ? h("div", { class: "btn-row" }, Button({ label: "Installer la version web", icon: "download", variant: "ghost", onClick: async () => { prompt.prompt(); await prompt.userChoice.catch(() => {}); } })) : null,
    h("p", { class: "muted small" }, docLink("Guide du téléphone")));
}

function devicesCard(devices, redraw) {
  const pairing = h("div", { "aria-live": "polite" });
  const android = /android/i.test(navigator.userAgent);
  const pair = (e) => guard(e.currentTarget, async () => {
    const { code, minutes } = await send("/api/appareils/code", "POST", {});
    const target = `mangatrack://synchro?url=${encodeURIComponent(location.origin)}&code=${encodeURIComponent(code)}`;
    pairing.replaceChildren(Notice({ text: `Dans l'application : Paramètres › Synchronisation. Code valable ${minutes} minutes, pour un seul téléphone.` },
      h("dl", { class: "kv" }, h("dt", { text: "Adresse" }), h("dd", {}, h("code", { text: location.origin })),
        h("dt", { text: "Code" }), h("dd", {}, h("strong", { class: "pair-code", text: code }))),
      android ? h("div", { class: "btn-row" }, Button({ label: "Ouvrir l'application de ce téléphone", icon: "external", variant: "primary", href: target })) : null));
    pairing.scrollIntoView({ block: "center" });
  });
  const list = devices.map((d) => h("li", { class: "list-row" },
    h("span", { class: "list-row-main" }, h("span", { text: d.name }),
      h("small", { text: d.last_seen ? `Vu ${dateTime(d.last_seen)}${d.version ? ` · version ${d.version}` : ""}` : `Associé ${dateTime(d.created_at)}` })),
    Button({ label: "Révoquer", size: "small", variant: "danger", onClick: async (e) => {
      const button = e.currentTarget;
      if (!await confirmDialog({ title: `Révoquer « ${d.name} » ?`, text: "Ce téléphone ne pourra plus lire ni modifier ce serveur. Sa copie de la collection reste sur lui.", confirmLabel: "Révoquer", danger: true })) return;
      await guard(button, () => send(`/api/appareils/${d.id}`, "DELETE"), { success: "Téléphone révoqué." });
      redraw();
    } })));
  return card("Téléphones associés", "Un téléphone associé échange ses modifications avec ce serveur. S'il est perdu, révoquez-le.",
    devices.length ? h("ul", { class: "list" }, list) : EmptyState({ icon: "sync", title: "Aucun téléphone associé" }),
    h("div", { class: "btn-row" }, Button({ write: true, label: "Associer un téléphone", icon: "plus", variant: devices.length ? "secondary" : "primary", onClick: pair })), pairing);
}
