/* Paramètres — services extérieurs : interrupteur, clé, webhook, serveur d'envoi et pseudo dans la ligne du service.
   Chaque service se règle dans la rubrique où il sert (retour utilisateur du 29/12) : boutiques et eBay dans Prix et
   boutiques, Discord et e-mail dans Notifications, jeton GitHub dans Aide et diagnostic, les autres dans Services
   connectés. Routes : /api/connectors, /api/sources, /api/account/integrations, /api/account/smtp, /api/account/api-token. */

import * as store from "../core/store.js";
import { get, send } from "../core/api.js";
import { Button, Field, Menu, Notice, Switch, Tag, confirmDialog, guard, h, input, select, toast } from "../core/ui.js";
import { date, dateTime, num, plural } from "../core/format.js";
import { card, form, numberInput, submit } from "./parametres-common.js";

// ------------------------------------------------------------------ Services connectés
/** Valeur secrète d'un service (runtime.SECRETS) : jamais réaffichée, seulement « enregistrée » ou non.
 *  Une valeur imposée par le déploiement (variable d'environnement ou fichier) n'est pas modifiable ici. */
const KEYS = {
  googlebooks: { id: "google_books_api_key", name: "Clé", label: "Clé Google Books", placeholder: "AIza…", pattern: "[\\w\\-]+",
    help: "Facultative : sans clé, Google Books limite vite le nombre de recherches. Console Google Cloud › API et services › Identifiants (API Books activée)." },
  ebay: { id: "ebay_client_id", name: "Clé", label: "Clé eBay", required: true, fields: [
    { id: "ebay_client_id", label: "Identifiant (App ID)", pattern: "[\\w.\\-]+" },
    { id: "ebay_client_secret", label: "Secret (Cert ID)", pattern: "[\\w.\\-]+", help: "Clés de production, gratuites : developer.ebay.com › Application Keys. Sans elles, eBay reste un simple lien. Aucun compte acheteur n'est utilisé." }] },
  github: { id: "github_token", name: "Jeton", label: "Jeton GitHub (signalements)", placeholder: "github_pat_…", pattern: "(github_pat|ghp)_[A-Za-z0-9_]+",
    help: "Facultatif : permet à « Aide et diagnostic » de créer directement un ticket, même si la vérification des mises à jour est inactive. Jeton « fine-grained » limité au dépôt MangaTrack, permission Issues : lecture et écriture, rien d'autre." },
  discord: { id: "discord_webhook", name: "Webhook", label: "Adresse du webhook", type: "url", required: true, placeholder: "https://discord.com/api/webhooks/…",
    help: "Discord › Paramètres du salon › Intégrations › Webhooks. Les alertes à envoyer se choisissent juste en dessous." },
};

/** Services réglés dans une autre rubrique : chacun est là où il sert, et nulle part ailleurs. */
const ELSEWHERE = new Set(["shops", "ebay", "discord", "smtp", "github"]);
const GROUPS = [
  { title: "Séries et informations", ids: ["mangacollec", "anilist", "mangaupdates", "wikipedia"] },
  { title: "Livres et ISBN", ids: ["bnf", "googlebooks", "openlibrary"] },
];

async function loadServices() {
  const [list, sources, smtp, status] = await Promise.all([get("/api/connectors"), get("/api/sources"),
    get("/api/account/smtp").catch((error) => { if (error.status === 403) return null; throw error; }), // propriétaire seulement
    store.loadStatus({ force: true }).catch(() => ({}))]);
  return { list, sources, smtp, status };
}

/** Carte des services utiles à une rubrique (Notifications, Prix et boutiques, Aide) : interrupteur, clé et détails. */
export async function servicesCard(title, intro, ids, redraw, { toggle = true } = {}) {
  const loaded = await loadServices();
  const rows = ids.map((id) => loaded.list.find((c) => c.id === id)).filter(Boolean);
  return card(title, intro, h("ul", { class: "list" }, rows.map((c) => serviceRow(c, { ...loaded, redraw, toggle }))));
}

export async function renderConnectors(redraw) {
  const loaded = await loadServices();
  const here = loaded.list.filter((c) => !ELSEWHERE.has(c.id));
  const groups = GROUPS.map((g) => ({ title: g.title, items: here.filter((c) => g.ids.includes(c.id)) }));
  const known = new Set(GROUPS.flatMap((g) => g.ids));
  groups.at(-1).items.push(...here.filter((c) => !known.has(c.id)));
  const c = loaded.sources.counts || {};
  return [
    h("section", { class: "card stack" }, h("p", { class: "muted small", text: "Sites consultés pour compléter vos séries. Tout est facultatif : un service inactif ne fait aucune requête." }),
      groups.map((g) => h("div", { class: "stack-s" }, h("h3", { class: "h3", text: g.title }),
        h("ul", { class: "list" }, g.items.map((c) => serviceRow(c, { ...loaded, redraw })))))),
    h("p", { class: "muted small", text: `Dans MangaTrack : ${plural(c.local_series || 0, "série créée", "séries créées")}, ${plural(c.local_follows || 0, "édition suivie", "éditions suivies")}, ${plural(c.local_possessions || 0, "tome possédé", "tomes possédés")}. Votre collection est la référence.` }),
    h("p", { class: "muted small" }, "Ailleurs : ", h("a", { href: "#/parametres/prix", text: "boutiques et eBay" }), " · ", h("a", { href: "#/parametres/notifications", text: "Discord et e-mail" }), "."),
  ];
}

function serviceRow(c, { sources, smtp, status, redraw, toggle = true }) {
  const key = KEYS[c.id];
  const states = key ? (key.fields || [key]).map((f) => status.secrets?.[f.id] || {}) : [];
  const secret = key ? { set: states.every((x) => x.set), locked: states.some((x) => x.locked) } : null;
  const health = c.last_error && (!c.last_ok || c.last_error_at > c.last_ok)
    ? Tag("Erreur récente", { tone: "missing", icon: "alert", title: c.last_error })
    : c.last_ok ? Tag("Fonctionne", { tone: "read", icon: "check", title: `Dernier succès : ${dateTime(c.last_ok)}` }) : null;
  const own = c.id === "mangacollec" ? mangacollecPane(c, sources, status, redraw) : key ? secretPane(key, secret, redraw)
    : c.id === "smtp" && smtp ? smtpPane(smtp, redraw) : null;
  const summary = key ? `${key.name} et détails` : c.id === "mangacollec" ? "Profil et détails" : c.id === "smtp" ? "Serveur et détails" : "Détails";
  return h("li", { class: "list-row connector-row", dataset: { connector: c.id } },
    h("div", { class: "list-row-main" },
      h("span", { class: "row" }, h("strong", { text: c.name }), c.enabled ? health : null,
        secret?.set ? Tag(`${key.name} enregistré${key.name === "Clé" ? "e" : ""}`, { tone: "read", icon: "check" }) : key?.required && c.enabled ? Tag(`${key.name} à saisir`, { tone: "loan", icon: "alert" }) : null,
        c.id === "mangacollec" && sources.mangacollec?.user ? Tag(sources.mangacollec.user, { icon: "user", title: "Pseudo MangaCollec" }) : null,
        c.id === "mangacollec" && c.enabled && !sources.mangacollec?.user ? Tag("Pseudo à saisir", { tone: "loan", icon: "alert" }) : null),
      h("small", { text: c.capabilities.map((x) => x.label).join(" · ") }),
      h("details", { class: "disclosure connector-details" }, h("summary", { "aria-label": `${c.name} : ${summary}`, text: summary }),
        h("div", { class: "stack-s" }, own,
          h("dl", { class: "kv small" },
            h("dt", { text: "Conditions" }), h("dd", { text: c.terms || "—" }),
            h("dt", { text: "Dernier succès" }), h("dd", { text: c.last_ok ? dateTime(c.last_ok) : "jamais" }),
            h("dt", { text: "Dernière erreur" }), h("dd", { text: c.last_error ? `${dateTime(c.last_error_at)} — ${c.last_error}` : "—" }))))),
    !toggle ? null : c.always_on ? Tag("Source de base", { tone: "read", icon: "check", title: "Toujours active" })
      : Switch({ label: c.enabled ? "Actif" : "Inactif", checked: c.enabled, onChange: (checked, e) => toggleService(c, checked, e.target, sources, redraw) }));
}

async function toggleService(c, checked, box, sources, redraw) {
  const mc = c.id === "mangacollec";
  // Couper MangaCollec retire de la collection les tomes qui n'ont pas été adoptés : confirmation.
  if (mc && !checked && sources.counts?.mangacollec_possessions && !await confirmDialog({ title: "Désactiver MangaCollec ?",
    text: "Sans « Adopter en local » au préalable, ses tomes, coffrets et suivis disparaissent de la collection (réversible en réactivant).", confirmLabel: "Désactiver", danger: true })) {
    box.checked = true;
    return;
  }
  box.disabled = true;
  await guard(null, async () => {
    try { await send(`/api/connectors/${encodeURIComponent(c.id)}`, "PUT", { enabled: checked }); } catch (error) { box.checked = !checked; throw error; } finally { box.disabled = false; }
    toast(`${c.name} ${checked ? "activé" : "désactivé"}.`, { tone: "success" });
    if (mc) await store.load({ force: true });
    redraw();
  });
}

/** Saisie de la clé, du jeton ou du webhook d'un service. */
function secretPane(key, secret, redraw) {
  if (secret.locked) return h("div", {}, Tag(`${key.label} : défini par le déploiement`, { icon: "shield" }));
  const fields = key.fields || [key];
  const save = async (values, button, message) => {
    const ok = await guard(button, () => send("/api/account/integrations", "PUT", values), { success: message });
    if (ok) { await store.loadStatus({ force: true }); redraw(); }
  };
  return form((data, button) => {
    const values = Object.fromEntries(fields.map((f) => [f.id, String(data.get(f.id) || "").trim()]));
    if (Object.values(values).some((value) => !value)) { toast(fields.length > 1 ? "Remplissez tous les champs." : "Saisissez une valeur.", { tone: "error" }); return; }
    save(values, button, `${key.label} : enregistré.`);
  }, fields.map((f) => Field({ label: f.label, help: f.help, control: input({ name: f.id, type: f.type || "password", autocomplete: "off", spellcheck: "false", pattern: f.pattern, maxlength: "300",
    placeholder: secret.set ? "Déjà enregistré — nouvelle valeur pour remplacer" : f.placeholder }) })),
  h("div", { class: "form-actions" }, submit(secret.set ? "Remplacer" : "Enregistrer"),
    secret.set ? Button({ label: "Retirer", variant: "danger", onClick: (e) => save(Object.fromEntries(fields.map((f) => [f.id, ""])), e.currentTarget, `${key.label} : retiré.`) }) : null));
}

/** Serveur d'envoi (GET|PUT|DELETE /api/account/smtp). Mot de passe jamais réaffiché ; changer de serveur le redemande. */
const SMTP_SECURITY = [["starttls", "STARTTLS (port 587)"], ["ssl", "SSL/TLS (port 465)"], ["none", "Aucune (réseau local)"]];
function smtpPane(smtp, redraw) {
  const test = smtp.configured ? form((data, button) => guard(button, () => send("/api/account/smtp/test", "POST", { to: String(data.get("to") || "").trim() }, { noQueue: true }), { success: "E-mail de test envoyé." }),
    Field({ label: "Envoyer un e-mail de test à", control: input({ name: "to", type: "email", required: true, autocomplete: "email", value: smtp.default_to || smtp.sender }) }),
    h("div", { class: "form-actions" }, submit("Tester"))) : null;
  if (smtp.locked) return h("div", { class: "stack-s" }, Tag(`Défini par le déploiement : ${smtp.host}`, { icon: "shield" }), test);
  const port = numberInput("port", smtp.port, { min: "1", max: "65535", step: "1", required: true });
  const security = select({ name: "security", value: smtp.security }, SMTP_SECURITY);
  security.addEventListener("change", () => { port.value = { starttls: "587", ssl: "465", none: "25" }[security.value]; });
  return h("div", { class: "stack-s" }, form(async (data, button) => {
    const text = (name) => String(data.get(name) || "").trim();
    const ok = await guard(button, () => send("/api/account/smtp", "PUT", { host: text("host"), port: Number(data.get("port")), security: data.get("security"), user: text("user"),
      password: String(data.get("password") || "") || null, sender: text("sender"), default_to: text("default_to") }, { noQueue: true }), { success: "Serveur d'envoi enregistré." });
    if (ok) { await store.loadStatus({ force: true }); redraw(); }
  }, h("div", { class: "form-grid" },
    Field({ label: "Serveur", control: input({ name: "host", required: true, maxlength: "253", value: smtp.host, placeholder: "smtp.gmail.com", autocomplete: "off", spellcheck: "false" }) }),
    Field({ label: "Sécurité", control: security }),
    Field({ label: "Port", control: port }),
    Field({ label: "Identifiant", control: input({ name: "user", maxlength: "254", value: smtp.user, autocomplete: "off", spellcheck: "false" }), help: "Souvent votre adresse. Vide si le serveur n'en demande pas." }),
    Field({ label: "Mot de passe", control: input({ name: "password", type: "password", maxlength: "500", autocomplete: "new-password", placeholder: smtp.password_set ? "Déjà enregistré — à remplir pour remplacer" : "" }), help: "Gmail et Outlook : un mot de passe d'application, pas celui du compte." }),
    Field({ label: "Adresse d'expédition", control: input({ name: "sender", type: "email", required: true, maxlength: "254", value: smtp.sender }) }),
    Field({ label: "Destinataire habituel", control: input({ name: "default_to", type: "email", maxlength: "254", value: smtp.default_to }), help: "Facultatif : proposé à chaque envoi." })),
  h("div", { class: "form-actions" }, submit(),
    smtp.configured ? Button({ label: "Retirer", variant: "danger", onClick: async (e) => {
      const ok = await guard(e.currentTarget, () => send("/api/account/smtp", "DELETE", undefined, { noQueue: true }), { success: "Serveur d'envoi retiré." });
      if (ok) { await store.loadStatus({ force: true }); redraw(); }
    } }) : null)), test);
}

/** Lecture suspecte (la source se vide d'un coup) : rien n'a été effacé, l'utilisateur tranche. */
function shrunkNotice({ losses }) {
  const names = { possessions: "tomes", follows: "éditions suivies", box_possessions: "coffrets" };
  const text = Object.entries(losses).map(([table, [before, after]]) => `${num(after)} ${names[table]} au lieu de ${num(before)}`).join(", ");
  return Notice({ tone: "warn", text: `Rien n'a été effacé, mais MangaCollec montre soudain ${text}. Vérifiez votre profil sur le site avant d'accepter.` },
    Button({ label: "Accepter cette baisse", variant: "danger", onClick: async (e) => {
      const button = e.currentTarget;
      if (!await confirmDialog({ title: "Accepter cette baisse ?", text: `Les tomes, suivis ou coffrets qui ne sont plus sur MangaCollec quitteront votre collection (${text}). Vos ajouts faits dans MangaTrack restent. Une copie de la base est gardée.`, confirmLabel: "Accepter", danger: true })) return;
      if (await guard(button, () => send("/api/sync", "POST", { mode: "rapide", accept: true }, { noQueue: true }))) window.dispatchEvent(new CustomEvent("mt4:sync"));
    } }));
}

/** Profil MangaCollec : pseudo, synchronisation, adoption en local. */
function mangacollecPane(c, sources, status, redraw) {
  const mc = sources.mangacollec || {};
  const count = sources.counts?.mangacollec_possessions || 0;
  return h("div", { class: "stack-s" },
    mc.changed ? Notice({ tone: "warn", text: `MangaCollec a changé ses pages (constaté le ${date(mc.changed.since)}, dernier essai le ${date(mc.changed.tried)}). Votre collection est intacte et reste utilisable : gardez ce service actif, il n'y a rien à faire. Les tomes cochés là-bas, les nouveaux tomes et les dates de sortie ne sont plus mis à jour. MangaTrack réessaie une fois par jour.` }) : null,
    mc.shrunk ? shrunkNotice(mc.shrunk) : null,
    mc.user ? h("p", { class: "muted small", text: `Profil ${mc.user} · ${plural(count, "tome")} · synchronisé ${date(mc.last_sync)}` }) : null,
    status.account?.user_locked ? Tag("Pseudo choisi sur le serveur synchronisé", { icon: "sync" }) : form(async (data, button) => {
      const user = String(data.get("mc") || "").trim();
      if (user === status.user) { toast("Ce compte est déjà utilisé."); return; }
      if (count && !await confirmDialog({ title: "Changer de compte MangaCollec ?",
        text: `${count > 1 ? `Les ${count} tomes venant` : "Le tome venant"} de « ${status.user} » ${count > 1 ? "seront remplacés" : "sera remplacé"} par la collection de « ${user} ». Pour les garder, annulez et utilisez d'abord « Adopter en local ». Vos ajouts, notes et achats ne changent pas.`,
        confirmLabel: "Changer de compte" })) return;
      const res = await guard(button, () => send("/api/account/integrations", "PUT", { mangacollec_user: user }, { noQueue: true }));
      if (!res) return;
      if (res.sync_started) window.dispatchEvent(new CustomEvent("mt4:sync"));
      toast(res.sync_started ? `Compte « ${user} » enregistré : lecture de sa collection en cours.` : `Compte « ${user} » enregistré.`, { tone: "success" });
      await store.loadStatus({ force: true });
      redraw();
    }, Field({ label: "Pseudo MangaCollec (profil public)", control: input({ name: "mc", value: status.user || "", required: true, pattern: "[\\w.\\-]+", maxlength: "60" }), help: "Modifiable à tout moment. Le profil doit être public." }),
    h("div", { class: "form-actions" }, submit())),
    h("div", { class: "btn-row" },
      count ? Button({ label: "Adopter en local", icon: "download", title: "Copie suivis et possessions dans votre collection : vous pourrez ensuite désactiver MangaCollec sans rien perdre.",
        onClick: (e) => guard(e.currentTarget, async () => { const r = await send("/api/sources/mangacollec/adopt", "POST", {}); toast(`Adopté : ${r.summary}.`, { tone: "success" }); await store.load({ force: true }); redraw(); }) }) : null,
      c.enabled && mc.user ? Button({ label: "Synchroniser…", icon: "sync", attrs: { "aria-haspopup": "menu" }, onClick: (e) => syncMenu(e.currentTarget) }) : null,
      c.enabled && mc.user ? Button({ label: "Voir les écarts", icon: "list", href: "#/parametres/ecarts" }) : null));
}

/** Jeton d'API personnel (lecture seule) : affiché une seule fois, à la création (app/auth.py). */
export function apiTokenCard(status, redraw) {
  const created = status.account?.api_token_created;
  const shown = h("div", { class: "stack-s", "aria-live": "polite" });
  const create = async (button) => {
    if (created && !await confirmDialog({ title: "Remplacer le jeton ?", text: "L'ancien jeton cesse aussitôt de fonctionner.", confirmLabel: "Remplacer" })) return;
    const res = await guard(button, () => send("/api/account/api-token", "POST", {}, { noQueue: true }));
    if (!res) return;
    await store.loadStatus({ force: true });
    const field = input({ name: "api-token", readonly: true, value: res.token, on: { focus: (e) => e.target.select() } });
    shown.replaceChildren(
      Notice({ tone: "warn", text: "Copiez ce jeton maintenant : il ne sera plus jamais affiché." }),
      Field({ label: "Votre jeton", control: field }),
      h("div", { class: "form-actions" }, Button({ label: "Copier", icon: "copy", onClick: async () => {
        try { await navigator.clipboard.writeText(res.token); toast("Jeton copié.", { tone: "success" }); } catch { field.focus(); toast("Copie impossible : sélectionnez le jeton et copiez-le."); }
      } }), Button({ label: "Terminé", variant: "ghost", onClick: redraw })));
  };
  return card("Accès depuis un autre outil", "Jeton d'API personnel, pour lire vos données depuis un autre outil (Home Assistant, script). Lecture seule : collection, liste d'achats, envies, budget, lectures, statistiques. Jamais les exports, sauvegardes ou réglages du compte.",
    h("div", { class: "row" }, created ? Tag(`Créé le ${date(created)}`, { tone: "read", icon: "check" }) : Tag("Aucun jeton", { tone: "unreleased", icon: "info" })),
    h("p", { class: "field-help" }, "À envoyer dans l'en-tête ", h("code", { text: "Authorization: Bearer <jeton>" }), ", par exemple vers ", h("code", { text: "/api/stats" }), "."),
    shown,
    h("div", { class: "form-actions" }, Button({ label: created ? "Remplacer le jeton" : "Créer un jeton", icon: "plus", onClick: (e) => create(e.currentTarget) }),
      created ? Button({ label: "Révoquer", variant: "danger", onClick: (e) => guard(e.currentTarget, async () => {
        await send("/api/account/api-token", "DELETE", undefined, { noQueue: true });
        await store.loadStatus({ force: true });
        redraw();
      }, { success: "Jeton révoqué." }) }) : null));
}

/** Choix du mode de synchronisation ; la fin est signalée par main.js (événement mt4:sync). */
function syncMenu(anchor) {
  const run = (mode, label) => guard(anchor, async () => {
    await send("/api/sync", "POST", { mode });
    window.dispatchEvent(new CustomEvent("mt4:sync"));
    toast(`Synchronisation ${label} lancée : un message s'affichera à la fin.`);
  });
  Menu(anchor, [
    { label: "Rapide", hint: "Possessions et nouveautés seulement", icon: "sync", onClick: () => run("rapide", "rapide") },
    { label: "Complète", hint: "Possessions, éditions et tomes", icon: "refresh", onClick: () => run("complet", "complète") },
    { label: "Tout relire", hint: "Ignore le cache : plus long", icon: "download", onClick: () => run("force", "intégrale") },
  ]);
}
