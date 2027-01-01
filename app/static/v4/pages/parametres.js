/* Paramètres — chaque réglage existe à un seul endroit, dans la rubrique où il sert.
   Quatre groupes, le quotidien d'abord (GROUPS) ; une rubrique par fichier dès qu'elle est
   longue : profil, parametres-transfert, -sauvegardes, -synchro, -services (tous les connecteurs), -maj, -aide.
   « Écarts entre sources » n'est listé que si un import est relié (#/parametres/ecarts) ; les anciennes adresses
   mènent à la rubrique qui les a reprises (ALIASES ; « #/profil » : core/router.js).
   Routes : #/parametres (toutes les rubriques, à toutes les tailles), #/parametres/<rubrique>. Aucun menu dans la barre latérale. */

import * as store from "../core/store.js";
import { COLLECTION_HEADER, get, send } from "../core/api.js";
import { href } from "../core/router.js";
import {
  Button, Check, CollectionTarget, EmptyState, ErrorState, Field, Meter, Modal, Notice, PageHead, Segmented, Skeleton, Switch, Tag,
  confirmDialog, guard, h, icon, input, select, toast,
} from "../core/ui.js";
import { date, dateTime, num, plural, toNumber } from "../core/format.js";
import { card, form, isExpert, numberInput, saveSettings, setExpert, settingsGroup, settingsRow, submit } from "./parametres-common.js";
import { renderHelp } from "./parametres-aide.js";
import { renderCredits } from "./parametres-credits.js";
import { renderGlossary } from "./parametres-lexique.js";
import { renderUpdates } from "./parametres-maj.js";
import { renderSync } from "./parametres-synchro.js";
import { renderTransfer } from "./parametres-transfert.js";
import { renderVault } from "./parametres-sauvegardes.js";
import { apiTokenCard, renderConnectors, servicesCard } from "./parametres-services.js";
import { render as renderProfile } from "./profil.js";
import { isApp } from "../core/android.js";
import { currentCollection, isReadOnly, isViewer, onCollections, viewerSection } from "../core/collections.js";
import { diffState } from "../core/nav.js";

export { isExpert };

const SECTIONS = [
  { id: "profil", label: "Profil et collections", hint: isApp ? "Vos collections, les profils de ce téléphone" : "Vos collections, les accès, votre mot de passe", icon: "user", page: renderProfile },
  { id: "apparence", label: "Apparence", hint: "Thème clair ou sombre, langue des résumés", icon: "palette", render: renderAppearance },
  { id: "notifications", label: "Notifications", hint: "Discord, e-mail, rappels de sortie", icon: "bell", render: renderNotifications },
  { id: "mises-a-jour", label: "Mises à jour", hint: `Version ${document.querySelector('meta[name="app-version"]')?.content.split(" ")[0] || ""}`, icon: "refresh", render: renderUpdates },
  { id: "transfert", label: "Importer / Exporter", hint: "CSV, Excel, autres plateformes", icon: "upload", render: renderTransfer },
  { id: "sauvegardes", label: "Sauvegardes", hint: "Sauvegarder, planifier, restaurer", icon: "download", render: renderVault },
  { id: "synchro", label: "Synchronisation", hint: isApp ? "Avec ManaKura.fr ou votre serveur" : "Téléphones, ManaKura.fr ou un autre serveur", icon: "sync", render: renderSync },
  { id: "connecteurs", label: "Connecteurs", hint: "Toutes les sources, ce qu'elles apportent", icon: "plug", render: renderConnectors },
  { id: "prix", label: "Prix et boutiques", hint: "Boutiques, surveillance, estimation", icon: "euro", render: renderPrices },
  { id: "lexique", label: "Lexique", hint: "Les mots de l'application, expliqués simplement", icon: "book-open", render: renderGlossary },
  { id: "credits", label: "Crédits", hint: "Illustrateurs, sources, polices et logiciels", icon: "star", render: renderCredits },
  { id: "aide", label: "Aide et diagnostic", hint: "Guides, signaler un problème, diagnostic", icon: "info", render: renderHelp },
  { id: "avance", label: "Avancé", hint: "Jeton d'API, autres outils, maintenance", icon: "terminal", render: renderAdvanced },
];
// Groupes et ordre d'affichage.
const GROUPS = [
  { id: "general", label: "Général", sections: ["profil", "apparence", "notifications"] },
  { id: "donnees", label: "Mes données", sections: ["transfert", "sauvegardes", "synchro"] },
  { id: "sources", label: "Sources et prix", sections: ["connecteurs", "prix"] },
  { id: "application", label: "Application", sections: ["lexique", "aide", "mises-a-jour", "avance", "credits"] },
];
// Listé seulement quand un import est relié.
const HIDDEN = [
  { id: "ecarts", label: "Écarts entre sources", icon: "sync", render: renderDiffs },
];
const ALIASES = { rapport: "aide", application: "mises-a-jour", donnees: "sauvegardes", compte: "profil", collections: "profil" };
const findSection = (id) => SECTIONS.find((s) => s.id === (ALIASES[id] || id)) || HIDDEN.find((s) => s.id === id) || null;

// Réglages de la collection : dans une collection partagée en lecture ou archivée, il n'y a rien à y faire.
const OWNED = new Set(["prix", "connecteurs", "notifications", "avance", "ecarts"]);

// Clés, téléphones et sauvegardes : à l'Admin (app/access.py). Un Utilisateur ne voit pas ces rubriques.
const ADMIN_ONLY = new Set(["sauvegardes", "synchro", "avance"]);
const listed = (id) => (isViewer() ? viewerSection(id) : currentCollection()?.role !== "contributeur" || !ADMIN_ONLY.has(id));

let token = 0;

export function render(root, params, ctx) {
  const section = findSection(params.section);
  if (!section) return renderIndex(root);
  if (section.page) return section.page(root, params, ctx);
  ctx.setTitle(`${section.label} · Paramètres`);
  const content = h("div", { class: "settings-content" });
  root.append(h("div", { class: "page" }, PageHead({ title: section.label, back: { href: "#/parametres", label: "Paramètres" } }), content));
  drawSection(section, content, params);
  let locked = isReadOnly();
  return onCollections(() => { if (locked !== isReadOnly()) { locked = isReadOnly(); drawSection(section, content, params); } });
}

/** Toutes les rubriques, groupées. « Écarts entre sources » s'ajoute à Sources et prix, après les connecteurs, quand un import
    est relié, avec le nombre d'écarts à arbitrer (R2). */
function renderIndex(root) {
  const row = (s, extra = null) => settingsRow({ icon: s.icon, label: s.label, hint: s.hint, href: href("/parametres", s.id), extra });
  const nav = h("nav", { class: "settings-nav", "aria-label": "Rubriques des paramètres" });
  const draw = () => {
    const { available, count } = diffState();
    const diffRow = available || count ? row({ ...HIDDEN[0], hint: count ? "À arbitrer avec vos collections importées" : "Comparer avec vos collections importées" },
      count ? h("span", { class: "nav-badge", title: `${count} écart(s) à arbitrer`, text: num(count) }) : null) : null;
    const groups = GROUPS.map((g) => ({ ...g, sections: g.sections.filter(listed) })).filter((g) => g.sections.length);
    nav.replaceChildren(...groups.map((group) => settingsGroup({ id: group.id, label: group.label,
      rows: group.sections.flatMap((s) => [row(findSection(s)), s === "connecteurs" ? diffRow : null]) })));
  };
  draw();
  const stop = onCollections(draw); // la liste des collections peut arriver après la page
  window.addEventListener("mt4:diffs-state", draw);
  root.append(h("div", { class: "page" }, PageHead({ title: "Paramètres" }), nav));
  return () => { stop(); window.removeEventListener("mt4:diffs-state", draw); };
}

async function drawSection(section, content, params = {}) {
  const mine = ++token;
  if (isReadOnly() && OWNED.has(section.id)) {
    content.replaceChildren(h("h2", { class: "sr-only", text: section.label }), Notice({ text: "Ces réglages appartiennent à la collection et ne se modifient pas en lecture seule." }));
    return;
  }
  content.replaceChildren(Skeleton({ kind: "lines", count: 6 }));
  try {
    const nodes = await section.render(() => drawSection(section, content), params);
    if (mine !== token) return;
    // La rangée des collections est masquée dans Paramètres : la page dit elle-même laquelle elle règle.
    content.replaceChildren(h("h2", { class: "sr-only", text: section.label }), ...[OWNED.has(section.id) && section.id !== "ecarts" ? CollectionTarget({ label: "Réglages de la collection" }) : null, nodes].flat().filter(Boolean));
  } catch (error) {
    if (mine !== token) return;
    // Droit manquant : réessayer n'y changerait rien.
    content.replaceChildren(error.status === 403 ? Notice({ text: error.message }) : ErrorState({ message: error.message, onRetry: () => drawSection(section, content, params) }));
  }
}

// ------------------------------------------------------------------ Budget, prix et boutiques
async function renderPrices(redraw) {
  const st = store.settings();
  const expert = isExpert();

  // Prix des tomes : une seule cascade côté serveur (Catalog.price_info) ; le barème de dernier
  // recours est fixe, par catégorie, daté. Seul le coefficient occasion reste réglable.
  const estimation = card("Estimation des prix", "Pour valoriser votre collection quand aucun prix n'est connu.",
    h("details", { class: "disclosure" }, h("summary", { text: "D'où vient le prix d'un tome" }), h("p", { class: "muted small", text: "Un tome vaut le dernier prix neuf relevé en boutique, sinon le prix que vous avez saisi pour son édition (fiche série), sinon son prix Google Books, sinon le tarif éditeur BnF de sa catégorie, sinon le barème fixe de sa catégorie. Le même prix sert partout (valeur, statistiques, plan d'achat) et n'est jamais confondu avec ce que vous avez payé." })),
    form(async (data, button) => {
      const ok = await saveSettings({ used_ratio: toNumber(data.get("ratio")) ?? 0 }, button, "Réglages enregistrés : valeurs recalculées.");
      if (ok) store.load({ force: true }).catch(() => {});
    },
    h("div", { class: "form-grid form-grid--compact" },
      Field({ label: "Coefficient occasion", control: numberInput("ratio", st.used_ratio, { max: "2" }), help: "0,55 = un tome d'occasion vaut 55 % du neuf." })),
    h("div", { class: "form-actions" }, submit())));

  const { secrets = {} } = await store.loadStatus().catch(() => ({})) || {};
  const ebayKey = Boolean(secrets.ebay_client_id?.set && secrets.ebay_client_secret?.set);
  const shops = (st.shops || []).map((s) => ({ ...s }));
  const shopList = h("ul", { class: "list" });
  const drawShops = () => shopList.replaceChildren(...shops.map((s, i) => h("li", { class: "list-row" },
    h("span", { class: "list-row-main" }, h("span", { text: s.name }),
      h("span", { class: "row" }, Tag(s.condition === "occasion" ? "Occasion" : "Neuf", { tone: s.condition === "occasion" ? "loan" : "owned", icon: s.condition === "occasion" ? "refresh" : "package" }),
        s.preview === "ebay" && !ebayKey ? Tag("Clé à saisir", { tone: "loan", icon: "alert", title: "Clé eBay : Paramètres › Connecteurs" })
          : s.auto ? Tag("Comparée", { tone: "brand", icon: "euro" }) : Tag("Lien seulement", { icon: "external" }),
        s.search_url ? Tag("Recherche directe", { icon: "store" }) : null)),
    Button({ label: `Modifier ${s.name}`, icon: "edit", variant: "ghost", iconOnly: true, onClick: () => editShop(shops, i, drawShops, expert) }))));
  drawShops();
  const shopsCard = card("Boutiques", "Proposées sur chaque tome et en mode magasin : prix comparé, ou simple lien.",
    shopList,
    h("div", { class: "form-actions" },
      Button({ label: "Ajouter une boutique", icon: "plus", onClick: () => { shops.push({ id: `boutique${shops.length + 1}`, name: "Nouvelle boutique", condition: "neuf", url: "https://", auto: false, preview: "", browser_ua: false }); editShop(shops, shops.length - 1, drawShops, expert, true); } }),
      Button({ label: "Enregistrer les boutiques", variant: "primary", onClick: (e) => saveShops(shops, e.currentTarget, redraw) })),
    h("details", { class: "disclosure" }, h("summary", { text: "Comment les prix sont lus" }),
      h("p", { class: "muted small", text: "{isbn}, {isbn10} et {query} (série + tome, ou saisie en magasin) sont remplacés dans l'adresse. Quand vous lancez un relevé, ManaKura se présente aux boutiques avec l'identité de votre navigateur suivie de « ManaKura » (jamais vos cookies) ; un site qui refuse reste un lien." })));
  const budgetLink = h("p", { class: "muted small" }, "Budget mensuel, frais de port et budgets par série : ",
    h("a", { href: "#/achats/budget", text: "Achats › Budget" }), ".");
  const services = await servicesCard("Où chercher les prix", "Sans ces services, ManaKura garde vos prix saisis et les tarifs éditeur.", ["shops", "ebay"]);
  return [services, await watchCard(redraw), shopsCard, estimation, budgetLink];
}

/** Surveillance des prix (GET|POST /api/prices/watch, app/price_watch.py) : quelques tomes à acheter, à intervalle régulier. */
async function watchCard(redraw) {
  const st = store.settings();
  const watch = await get("/api/prices/watch", { noQueue: true });
  const last = watch.last;
  const state = h("p", { class: "small", dataset: { testid: "veille-etat" } });
  const draw = (w) => { state.textContent = w.running ? `Passage en cours : ${w.done ?? 0} sur ${plural(w.total ?? 0, "tome")}.`
    : `${last ? `Dernier passage le ${dateTime(last.at)} : ${plural(last.checked, "tome relu", "tomes relus")}, ${plural(last.found, "prix trouvé", "prix trouvés")}${last.refused.length ? `, refus : ${last.refused.join(", ")}` : ""}. ` : "Aucun passage pour l'instant. "}${plural(w.waiting, "tome")} à relire.`; };
  draw(watch);
  const follow = async () => {
    let w = await get("/api/prices/watch", { noQueue: true });
    while (w.running && state.isConnected) { draw(w); await new Promise((r) => { setTimeout(r, 2000); }); if (state.isConnected) w = await get("/api/prices/watch", { noQueue: true }); }
    if (state.isConnected) redraw();
  };
  if (watch.running) follow().catch(() => {});
  const whole = (name, value, min, max) => numberInput(name, value, { min: String(min), max: String(max), step: "1", required: true });
  return card("Surveillance des prix", "ManaKura relit tout seul, à petite dose, le prix des tomes de votre liste d'achats et des envies qui ont une alerte occasion. Jamais toute la collection. Une boutique qui refuse est laissée tranquille jusqu'au passage suivant.",
    watch.available ? null : Notice({ tone: "warn", text: "Le service « Boutiques » est inactif : aucun prix n'est lu. Activez-le dans Paramètres › Connecteurs." }),
    form((data, button) => saveSettings({ price_watch_enabled: data.get("watch") === "on", price_watch_hours: Number(data.get("hours")), price_watch_count: Number(data.get("count")), price_cache_days: Number(data.get("cache")) }, button, "Surveillance enregistrée.").then((ok) => { if (ok) redraw(); }),
      Switch({ name: "watch", label: "Relire les prix régulièrement", checked: Boolean(st.price_watch_enabled) }),
      h("div", { class: "form-grid" },
        Field({ label: "Toutes les (heures)", control: whole("hours", st.price_watch_hours, 6, 720), help: "24 = une fois par jour." }),
        Field({ label: "Tomes par passage", control: whole("count", st.price_watch_count, 1, 30), help: "30 au plus." }),
        Field({ label: "Garder un prix (jours)", control: whole("cache", st.price_cache_days, 1, 60), help: "3 = 72 heures. Plus récent, un prix n'est jamais relu ; plus ancien, il reste affiché avec sa date." })),
      h("div", { class: "form-actions" }, submit(),
        Button({ label: "Lancer maintenant", icon: "refresh", attrs: { disabled: watch.running || !watch.available || !watch.waiting }, onClick: (e) => guard(e.currentTarget, async () => { await send("/api/prices/watch", "POST", {}, { noQueue: true }); await follow(); }) }))),
    state);
}

function editShop(shops, index, redrawList, expert, isNew = false) {
  const s = shops[index];
  const f = {
    name: input({ name: "name", value: s.name, required: true, maxlength: "60" }),
    id: input({ name: "id", value: s.id, required: true, pattern: "[a-z0-9_\\-]{1,40}", maxlength: "40" }),
    condition: select({ name: "condition", value: s.condition }, [["neuf", "Neuf"], ["occasion", "Occasion"]]),
    url: input({ name: "url", type: "url", value: s.url, required: true, maxlength: "500" }),
    buy: input({ name: "buy_url", type: "url", value: s.buy_url || "", maxlength: "500", placeholder: "facultatif" }),
    preview: select({ name: "preview", value: s.preview || "" }, [["", "Automatique"], ["jsonld", "Données produit"], ["fnac", "FNAC"], ["abebooks", "AbeBooks"], ["vinted", "Vinted"], ["ebay", "eBay (API)"]]),
    search: input({ name: "search_url", type: "url", value: s.search_url || "", maxlength: "500", placeholder: "https://exemple.fr/recherche?q={query}" }),
  };
  const auto = h("input", { type: "checkbox", checked: Boolean(s.auto) });
  const ua = h("input", { type: "checkbox", checked: Boolean(s.browser_ua) });
  Modal({
    title: isNew ? "Nouvelle boutique" : `Modifier ${s.name}`,
    content: h("div", { class: "stack" },
      Field({ label: "Nom", control: f.name }),
      Field({ label: "Adresse de recherche", control: f.url, help: "Ex. https://exemple.fr/recherche?q={isbn}" }),
      Field({ label: "Fiche produit directe", control: f.buy, help: "Facultatif, avec {isbn}, {isbn10} ou {asin} (Amazon : …/dp/{asin})." }),
      Field({ label: "Recherche directe (mode magasin)", control: f.search, help: "{query} = titre ou ISBN saisi en magasin. Laisser vide = pas de recherche directe (lien seulement). Un site qui refuse la lecture automatique reste un simple lien." }),
      h("div", { class: "form-grid" }, Field({ label: "État", control: f.condition }), Field({ label: "Lecture de la page", control: f.preview })),
      h("label", { class: "check" }, auto, h("span", { text: "Comparer les prix dans cette boutique (à votre demande et par la surveillance ; conditions d’utilisation du site à vérifier)" })),
      expert ? h("label", { class: "check" }, ua, h("span", { text: "Relevés automatiques : se présenter comme un navigateur, suivi de « ManaKura ». Les relevés que vous lancez utilisent déjà votre navigateur." })) : null,
      expert ? Field({ label: "Identifiant technique", control: f.id }) : null),
    actions: [
      isNew ? null : { label: "Supprimer", variant: "danger", icon: "trash", onClick: (_e, m) => { shops.splice(index, 1); m.close(); redrawList(); toast("Boutique retirée : pensez à enregistrer."); } },
      { label: "Annuler", variant: "ghost", onClick: (_e, m) => { if (isNew) { shops.splice(index, 1); } m.close(); redrawList(); } },
      { label: "Valider", variant: "primary", onClick: (_e, m) => {
        if (!f.url.value.startsWith("https://") || f.url.value.length < 10) { toast("L'adresse doit commencer par https://", { tone: "error" }); return; }
        const search = f.search.value.trim();
        if (search && (!search.startsWith("https://") || !/\{(query|isbn)\}/.test(search))) { f.search.setAttribute("aria-invalid", "true"); toast("Recherche directe : adresse en https:// contenant {query}.", { tone: "error" }); return; }
        const id = (expert ? f.id.value : s.id).trim().toLowerCase().replace(/[^a-z0-9_-]/g, "-").slice(0, 40) || `boutique${index + 1}`;
        shops[index] = { ...s, id, name: f.name.value.trim() || s.name, condition: f.condition.value, url: f.url.value.trim(),
          buy_url: f.buy.value.trim() || undefined, search_url: search, preview: f.preview.value, auto: auto.checked, browser_ua: expert ? ua.checked : Boolean(s.browser_ua) };
        m.close(); redrawList(); toast("Modifié : pensez à enregistrer les boutiques.");
      } },
    ].filter(Boolean),
  });
}

async function saveShops(shops, button, redraw) {
  // search_url toujours envoyée ("" = pas de recherche directe) : sinon le serveur reprendrait la valeur par défaut.
  const clean = shops.filter((s) => s.id && s.url?.length > 8).map(({ id, name, condition, url, auto, preview, browser_ua, buy_url, search_url }) =>
    ({ id, name, condition, url, auto: Boolean(auto), preview: preview || "", browser_ua: Boolean(browser_ua), ...(buy_url ? { buy_url } : {}), search_url: search_url || "" }));
  const ok = await saveSettings({ shops: clean }, button, "Boutiques enregistrées.");
  if (ok) redraw();
}

// ------------------------------------------------------------------ Notifications
async function renderNotifications(redraw) {
  const status = await store.loadStatus({ force: true });
  const st = store.settings();
  const services = await servicesCard("Où les recevoir", "Discord pour les alertes ; e-mail pour envoyer votre classeur ou vos listes.", ["discord", "smtp"]);
  const alerts = card("Alertes", "Rappels de sortie, nouveaux tomes et nouvelles éditions, occasions sous votre seuil et récapitulatif du budget, dans votre salon Discord.",
    status.discord ? null : Notice({ text: "Aucun salon relié : les alertes ne partent pas. Touchez Discord, ci-dessus, pour coller l'adresse du webhook." }),
    form((data, button) => saveSettings({
      notify_enabled: data.get("enabled") === "on", notify_new_volumes: data.get("newvol") === "on",
      notify_new_editions: data.get("newed") === "on", notify_target_price: data.get("target") === "on",
      notify_days_before: String(data.get("days") || "").split(/[,;\s]+/).filter(Boolean).map(Number).filter((n) => Number.isInteger(n) && n >= 0 && n <= 60),
      upcoming_days: Number(data.get("upcoming")) || 90,
    }, button, "Notifications enregistrées."),
    h("div", { class: "stack-s" },
      Switch({ name: "enabled", label: "Envoyer les alertes", checked: Boolean(st.notify_enabled) }),
      Switch({ name: "newvol", label: "Nouveaux tomes annoncés", checked: Boolean(st.notify_new_volumes) }),
      Switch({ name: "newed", label: "Nouvelle édition d'une série possédée", checked: Boolean(st.notify_new_editions) }),
      Switch({ name: "target", label: "Occasion sous votre seuil (Achats › Envies)", checked: Boolean(st.notify_target_price) })),
    h("div", { class: "form-grid" },
      Field({ label: "Rappels (jours avant la sortie)", control: input({ name: "days", value: (st.notify_days_before || []).join(", "), placeholder: "7, 0" }), help: "0 = le jour même. Séparés par des virgules." }),
      Field({ label: "Horizon des sorties à venir (jours)", control: input({ name: "upcoming", type: "number", min: "1", max: "730", value: st.upcoming_days ?? 90 }) })),
    h("div", { class: "form-actions" }, submit())),
    h("div", { class: "btn-row" }, [["test", "Envoyer un message de test", "bell"], ["releases", "Envoyer les alertes dues", "calendar"], ["budget", "Récapitulatif du budget", "euro"]].map(([action, label, ico]) =>
      Button({ label, icon: ico, size: "small", attrs: { disabled: !status.discord, title: status.discord ? null : "Reliez d'abord Discord" },
        onClick: (e) => guard(e.currentTarget, async () => { const r = await send(`/api/notify/${action}`, "POST", {}); toast(`${plural(r.sent ?? 0, "message envoyé", "messages envoyés")}.`, { tone: "success" }); }) }))));

  return [services, alerts];
}

// ------------------------------------------------------------------ Écarts entre sources
// GET /api/sources/diff, POST /api/sources/diff/decisions (app/sources_diff.py). Rien n'est écrit
// sur les sites : « Garder ManaKura » met l'écart dans la liste à reporter, que la synchronisation
// suivante vérifie et ferme d'elle-même.
function diffLabel(item) {
  const where = [item.series_title, item.edition_title].filter(Boolean).join(" — ");
  if (item.kind === "volume") return `${where} — t. ${item.number ?? "?"}`;
  if (item.kind === "box") return `${where} — ${item.box_title}`;
  return `${where} — suivi de l'édition`;
}

const refOf = (item) => ({ kind: item.kind, ref_id: item.ref_id });

async function decideDiffs(button, source, choice, items, redraw) {
  const r = await guard(button, () => send("/api/sources/diff/decisions", "POST", { source: source.id, choice, items: items.map(refOf) }));
  if (!r) return;
  const notes = [];
  if (r.not_pushable) notes.push(`${plural(r.not_pushable, "élément créé", "éléments créés")} dans ManaKura, absent${r.not_pushable > 1 ? "s" : ""} de ${source.name}`);
  if (r.archived) notes.push(`${plural(r.archived, "élément gardé", "éléments gardés")} dans une collection archivée, qui ne se modifie pas`);
  if (r.unplaced) notes.push(`${plural(r.unplaced, "élément laissé", "éléments laissés")} tel${r.unplaced > 1 ? "s" : ""} quel${r.unplaced > 1 ? "s" : ""} : à ajouter à la main dans la bonne collection`);
  if (r.skipped) notes.push(`${plural(r.skipped, "écart déjà résolu", "écarts déjà résolus")}`);
  toast(`${plural(r.applied, "écart traité", "écarts traités")}${notes.length ? ` (${notes.join(", ")})` : ""}.`, { tone: "success" });
  if (choice === "source") await store.load({ force: true });
  window.dispatchEvent(new CustomEvent("mt4:diffs")); // pastille du menu latéral
  redraw();
}

/** Report guidé : une série à la fois (ouvrir la page du site, valider, suivante), puis synchronisation
    de vérification. Rien n'est écrit sur le site par ManaKura : c'est vous, connecté, qui validez. */
function ReportGuide(source, verify, redraw) {
  const groups = source.outgoing;
  let i = 0;
  const box = h("div", { class: "stack-s" });
  const open = (group) => { if (group?.url) window.open(group.url, "_blank", "noopener,noreferrer"); };
  function draw() {
    if (i >= groups.length) {
      box.replaceChildren(
        h("p", { class: "small" }, h("strong", { text: "Tout est reporté. " }), `Lancez la vérification : ManaKura relit ${source.name} et confirme chaque changement.`),
        h("div", { class: "btn-row" },
          Button({ label: "Synchroniser pour vérifier", icon: "sync", variant: "primary", onClick: () => verify.click() }),
          Button({ label: "Recommencer", variant: "ghost", onClick: () => { i = 0; draw(); } })));
      return;
    }
    const group = groups[i];
    box.replaceChildren(
      h("p", { class: "small muted", text: `Série ${i + 1} sur ${groups.length}` }),
      Meter({ value: i, max: groups.length, label: `${i} séries reportées sur ${groups.length}` }),
      h("p", {}, h("strong", { text: group.series_title })),
      h("ul", { class: "small report-guide-lines" }, group.lines.map((line) => h("li", { text: line }))),
      h("div", { class: "btn-row" },
        group.url ? Button({ label: `Ouvrir sur ${source.name}`, icon: "external", onClick: () => open(group) }) : h("span", { class: "small muted", text: "Pas de lien direct : cherchez la série sur le site." }),
        Button({ label: "C'est fait, suivante", icon: "check", variant: "primary", onClick: () => { i += 1; draw(); open(groups[i]); } }),
        Button({ label: "Passer", variant: "ghost", onClick: () => { i += 1; draw(); } })));
  }
  draw();
  open(groups[0]);
  return h("section", { class: "card report-guide-card", "aria-live": "polite" }, h("h3", { text: `Mise à jour de ${source.name}` }), box);
}

async function renderDiffs(redraw) {
  const data = await get("/api/sources/diff");
  const all = data.collections || [];
  const several = all.length > 1;
  const names = all.map((c) => (c.archived ? `${c.name} (archivée)` : c.name)).join(", ");
  const parts = [Notice({ text: `${several ? `Comparé à l'ensemble de vos collections : ${names}.` : "ManaKura compare votre collection à la dernière lecture de chaque site synchronisé."} Rien n'est écrit sur les sites : les changements à reporter sont listés avec un lien, puis la synchronisation suivante vérifie qu'ils sont faits.` })];
  const closed = data.unavailable || [];
  if (closed.length) parts.push(Notice({ tone: "warn", text: `${closed.length > 1 ? "Collections illisibles" : "Collection illisible"} pour le moment : ${closed.join(", ")}. Seuls les écarts certains sont affichés.` }));
  if (data.partial) parts.push(Notice({ tone: "warn", text: "Ce téléphone ne compare que les collections qu'il a reçues. Si d'autres sont restées sur le serveur, faites plutôt ces choix là-bas." }));
  const placeOf = (item) => (several && item.collections?.length ? ` · ${item.collections.join(", ")}` : "");
  for (const source of data.sources) {
    if (!source.available) {
      parts.push(card(source.name, source.reason, h("div", {}, Button({ label: "Gérer les connecteurs", icon: "plug", href: "#/parametres/connecteurs" }))));
      continue;
    }
    const synced = source.last_sync ? `Dernière lecture ${dateTime(source.last_sync)}.` : "Jamais lu.";
    const verify = Button({ label: "Synchroniser pour vérifier", icon: "sync", onClick: (e) => guard(e.currentTarget, async () => {
      // La lecture se fait dans la collection reliée au site, pas forcément celle qui est ouverte.
      for (const id of source.readers || [null]) await send("/api/sync", "POST", { mode: "rapide" }, id ? { headers: { [COLLECTION_HEADER]: id } } : {});
      window.dispatchEvent(new CustomEvent("mt4:sync"));
      toast("Synchronisation lancée : rouvrez cette page à la fin pour voir les reports vérifiés.");
    }) });

    if (!source.counts.total) {
      parts.push(card(source.name, synced, h("div", { class: "row" }, Tag("Identique à ManaKura", { tone: "read", icon: "check" })), h("div", {}, verify)));
      continue;
    }

    // À reporter sur le site : une ligne par série, lien direct vers sa page.
    if (source.outgoing.length) {
      const pushed = source.items.filter((i) => i.decision === "push");
      const update = Button({ label: `Mettre à jour ${source.name}`, icon: "upload", variant: "primary", onClick: async () => {
        const n = source.outgoing.length;
        if (!await confirmDialog({ title: `Voulez-vous mettre à jour ${source.name} ?`,
          text: `${plural(n, "série à modifier", "séries à modifier")}. ManaKura ouvre chaque page ${source.name} dans un nouvel onglet, connecté avec votre compte : vous validez le changement, puis « C'est fait, suivante ». À la fin, la synchronisation vérifie que tout est bien reporté.`,
          confirmLabel: "Oui, mettre à jour" })) return;
        reportGuide.replaceChildren(ReportGuide(source, verify, redraw));
        reportGuide.hidden = false;
        reportGuide.scrollIntoView({ block: "nearest" });
      } });
      const reportGuide = h("div", { class: "report-guide", hidden: true });
      parts.push(card(`À reporter sur ${source.name} (${source.counts.push})`,
        `Cliquez sur « Mettre à jour ${source.name} » : chaque page à modifier s'ouvre à tour de rôle, puis la synchronisation retire de la liste ce qui est fait.`,
        h("div", { class: "btn-row" }, update), reportGuide,
        h("ul", { class: "list" }, source.outgoing.map((group) => h("li", { class: "list-row outbox-row" },
          h("span", { class: "list-row-main" }, h("strong", { text: group.series_title }), ...group.lines.map((line) => h("small", { text: line }))),
          h("div", { class: "btn-row" },
            group.url ? Button({ label: `Ouvrir sur ${source.name}`, icon: "external", size: "small", href: group.url, attrs: { target: "_blank", rel: "noopener noreferrer" } }) : null,
            Button({ label: "Annuler", variant: "ghost", size: "small", onClick: (e) => decideDiffs(e.currentTarget, source, "reset", pushed.filter((i) => (i.series_id || "") === (group.series_id || "")), redraw) }))))),
        h("div", {}, verify)));
    }

    // Écarts à arbitrer : sélection puis choix commun.
    const open = source.items.filter((i) => !i.decision);
    if (open.length) {
      const checks = open.map((item) => ({ item, box: h("input", { type: "checkbox" }) }));
      const selected = () => checks.filter((c) => c.box.checked).map((c) => c.item);
      const act = (choice) => async (e) => {
        const items = selected();
        if (!items.length) { toast("Cochez au moins un écart."); return; }
        if (choice === "source") {
          const lost = items.filter((i) => i.manakura && !i.source).length;
          if (lost && !await confirmDialog({ title: `Reprendre ${source.name} ?`, text: `${plural(lost, "élément sera retiré", "éléments seront retirés")} de ManaKura pour correspondre à ${source.name}.`, confirmLabel: "Reprendre", danger: true })) return;
        }
        decideDiffs(e.currentTarget, source, choice, items, redraw);
      };
      const all = Check({ label: "Tout sélectionner", onChange: (checked) => { for (const c of checks) c.box.checked = checked; } });
      parts.push(card(`Écarts à arbitrer avec ${source.name} (${open.length})`, synced,
        h("div", { class: "btn-row" }, all),
        h("ul", { class: "list" }, checks.map(({ item, box }) => h("li", { class: "list-row" },
          h("label", { class: "check" }, box, h("span", { class: "list-row-main" },
            h("strong", { text: diffLabel(item) }),
            h("small", { text: `ManaKura : ${item.manakura_label} · ${source.name} : ${item.source_label}${placeOf(item)}` }))),
          item.series_removed ? Tag("Série retirée", { tone: "unreleased", title: "Série retirée de votre collection ManaKura" }) : null,
          item.pushable ? null : Tag(`Absent de ${source.name}`, { tone: "missing", title: "Créé dans ManaKura : ne peut pas être reporté" })))),
        h("div", { class: "btn-row" },
          Button({ label: "Garder ManaKura", icon: "check", variant: "primary", title: `Ajoute à la liste « À reporter sur ${source.name} »`, onClick: act("push") }),
          Button({ label: `Reprendre ${source.name}`, icon: "download", title: `ManaKura prend la valeur de ${source.name}`, onClick: act("source") }),
          Button({ label: "Ignorer", variant: "ghost", title: "Écart assumé : il n'est plus proposé", onClick: act("ignore") }))));
    }

    const ignored = source.items.filter((i) => i.decision === "ignore");
    if (ignored.length) {
      parts.push(card(`Écarts ignorés (${ignored.length})`, null,
        h("ul", { class: "list" }, ignored.map((item) => h("li", { class: "list-row" },
          h("span", { class: "list-row-main" }, h("span", { text: diffLabel(item) }),
            h("small", { text: `ManaKura : ${item.manakura_label} · ${source.name} : ${item.source_label}${placeOf(item)}` })),
          Button({ label: "Ne plus ignorer", variant: "ghost", size: "small", onClick: (e) => decideDiffs(e.currentTarget, source, "reset", [item], redraw) }))))));
    }
  }
  return parts;
}

// ------------------------------------------------------------------ Apparence
async function renderAppearance() {
  const language = store.settings().content_language || "fr";
  const languageCard = card("Langue des résumés", "Résumés des séries et des œuvres découvertes. Seule la langue choisie est affichée : sans résumé dans cette langue, la fiche l'indique.",
    Segmented({ label: "Langue des résumés", value: language, options: [
      { value: "fr", label: "Français" }, { value: "en", label: "Anglais" },
    ], onChange: (lang) => saveSettings({ content_language: lang }, null, `Résumés en ${lang === "fr" ? "français" : "anglais"}.`) }),
    h("p", { class: "muted small", text: "Français : Wikipédia FR (connecteur Wikipédia). Anglais : AniList (connecteur AniList)." }));
  languageCard.dataset.write = ""; // réglage de la collection ; le thème, lui, est propre à l'appareil
  const choice = () => Segmented({ label: "Thème", value: window.Theme?.get?.() || "auto", options: [
    { value: "auto", label: "Automatique", icon: "refresh" }, { value: "light", label: "Clair", icon: "palette" }, { value: "dark", label: "Sombre", icon: "palette" },
  ], onChange: (mode) => { window.Theme?.set?.(mode); toast(`Thème : ${{ auto: "automatique (système)", light: "clair", dark: "sombre" }[mode]}.`); } });
  const theme = h("div", {}, choice());
  // Le bouton de l'en-tête change aussi le thème : le choix affiché suit, sans perdre le clavier s'il vient d'ici.
  const follow = () => {
    if (!theme.isConnected) window.removeEventListener("mt4:theme", follow);
    else if (!theme.contains(document.activeElement)) theme.replaceChildren(choice());
  };
  window.addEventListener("mt4:theme", follow);
  return [card("Thème", "Mémorisé sur cet appareil.", theme,
    h("p", { class: "muted small", text: "« Automatique » suit le réglage clair/sombre de votre téléphone ou ordinateur." })), languageCard];
}

// ------------------------------------------------------------------ Avancé
async function renderAdvanced(redraw) {
  const expert = isExpert();
  const toggle = card("Options avancées", "Pour l'auto-hébergement et les intégrations. Rien de tout cela n'est nécessaire au quotidien.",
    Switch({ label: "Afficher les options avancées", checked: expert, onChange: (on) => { setExpert(on); redraw(); } }));
  const token = apiTokenCard(await store.loadStatus({ force: true }).catch(() => ({})), redraw);
  if (!expert) return [token, toggle];

  // Système, journal (→ Aide et diagnostic) et détail des connecteurs (parametres-services.js) ont déménagé.
  const [outbox, enrich] = await Promise.all([get("/api/outbox").catch(() => []), get("/api/enrich").catch(() => ({}))]);
  // Report ⇄ : autres outils où reporter ses changements.
  const tools = (store.settings().tools || []).map((t) => ({ ...t }));
  const toolList = h("div", { class: "stack-s" });
  const toolRow = (t) => h("div", { class: "row tool-row" },
    h("input", { type: "checkbox", name: "active", checked: Boolean(t.active), "aria-label": `Activer ${t.name}`, class: "tool-check" }),
    h("div", { class: "grow tool-name" }, input({ name: "name", value: t.name, maxlength: "60", "aria-label": "Nom" })),
    h("div", { class: "grow tool-url" }, input({ name: "url", value: t.url, maxlength: "500", "aria-label": "Adresse ({query} = titre)" })),
    h("input", { type: "hidden", name: "id", value: t.id }));
  tools.forEach((t) => toolList.append(toolRow(t)));
  const report = card("Report vers d'autres outils (⇄)", "Après une modification, ManaKura propose de la reporter dans ces outils. {query} = titre de la série, {mangacollec} = page MangaCollec.",
    form(async (_data, button, el) => {
      const list = [...el.querySelectorAll(".tool-row")].map((row) => ({
        id: row.querySelector("[name=id]").value, name: row.querySelector("[name=name]").value.trim(),
        url: row.querySelector("[name=url]").value.trim(), active: row.querySelector("[name=active]").checked,
      })).filter((t) => t.name && t.url.length > 8);
      await saveSettings({ tools: list }, button, "Outils enregistrés.");
    }, toolList, h("div", { class: "form-actions" },
      Button({ label: "Ajouter un outil", icon: "plus", onClick: () => toolList.append(toolRow({ id: `outil${toolList.children.length + 1}`, name: "Nouvel outil", url: "https://", active: true })) }),
      submit())));

  const pending = outboxCard(outbox, redraw);

  const maintenance = card("Maintenance", null,
    h("div", { class: "btn-row" },
      Button({ label: enrich.running ? `Enrichissement en cours ${enrich.done}/${enrich.total}` : "Enrichir les fiches maintenant", icon: "refresh", attrs: { disabled: Boolean(enrich.running) },
        onClick: (e) => guard(e.currentTarget, async () => { await send("/api/enrich", "POST", {}); toast("Enrichissement lancé (connecteurs actifs uniquement)."); redraw(); }) }),
      Button({ label: "Réafficher les idées écartées", icon: "star", onClick: (e) => guard(e.currentTarget, async () => { const r = await send("/api/suggestions/restore", "POST", {}); toast(`${plural(r.restored ?? 0, "idée réaffichée", "idées réaffichées")}.`, { tone: "success" }); store.revalidate({ delay: 0 }); }) }),
      Button({ label: "Recharger les données", icon: "sync", onClick: (e) => guard(e.currentTarget, () => store.load({ force: true }), { success: "Données rechargées." }) })));

  return [token, toggle, pending, report, maintenance];
}

/** Changements à reporter (GET /api/outbox) : liens vers chaque outil, « Fait » par outil ou pour tout l'élément. */
function outboxCard(items, redraw) {
  const done = (id, tool, button) => guard(button, async () => {
    await send(`/api/outbox/${encodeURIComponent(id)}/done`, "POST", { tool: tool || null });
    window.dispatchEvent(new CustomEvent("mt4:outbox"));
    redraw();
  });
  const allDone = items.length ? Button({ label: "Tout marquer fait", icon: "check", size: "small", onClick: async (e) => {
    if (!await confirmDialog({ title: "Tout marquer fait ?", text: `${plural(items.length, "changement")} disparaîtront de la liste, pour tous les outils.`, confirmLabel: "Tout marquer fait" })) return;
    await guard(e.currentTarget, async () => {
      for (const it of items) await send(`/api/outbox/${encodeURIComponent(it.id)}/done`, "POST", { tool: null });
      window.dispatchEvent(new CustomEvent("mt4:outbox"));
      redraw();
    }, { success: "Liste de report vidée." });
  } }) : null;
  return h("section", { class: "card stack", id: "report" },
    h("div", { class: "row-between" }, h("div", { class: "stack-s" }, h("h3", { text: `À reporter (${num(items.length)})` }),
      h("p", { class: "muted small", text: "Changements faits ici à recopier dans vos autres outils (activés ci-dessous)." })), allDone),
    items.length ? h("ul", { class: "list" }, items.map((it) => h("li", { class: "list-row outbox-row" },
      h("div", { class: "list-row-main" },
        h("span", {}, h("strong", { text: it.label }), ` · ${it.action_label}`),
        h("small", { text: [it.detail, dateTime(it.created_at), it.done.length ? `déjà fait : ${it.done.join(", ")}` : null].filter(Boolean).join(" · ") }),
        h("div", { class: "btn-row" }, it.links.map((l) => h("span", { class: "row" },
          h("a", { class: "btn btn--ghost btn--small", href: l.url, target: "_blank", rel: "noopener noreferrer" }, icon("external"), ` ${l.name}`),
          Button({ label: `Fait sur ${l.name}`, icon: "check", size: "small", variant: "ghost", onClick: (e) => done(it.id, l.tool, e.currentTarget) }))))),
      Button({ label: "Fait", icon: "check", size: "small", title: "Marquer fait pour tous les outils", onClick: (e) => done(it.id, null, e.currentTarget) }))))
      : EmptyState({ icon: "sync", title: "Rien à reporter", text: "Les ajouts, possessions et retraits apparaîtront ici tant qu'un outil de report est activé." }));
}

