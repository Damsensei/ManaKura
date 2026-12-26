/* Paramètres — chaque réglage existe à un seul endroit (R-12 ; audit 2026-12, lot 4).
   Rubriques : Collection et données · Prix et boutiques · Services connectés · Notifications ·
   Apparence · Compte · Aide et diagnostic (parametres-aide.js) · Avancé (interrupteur : report ⇄, maintenance).
   « Écarts entre sources » reste joignable (#/parametres/ecarts) sans figurer dans la liste ; les
   anciennes adresses #/parametres/rapport et #/parametres/application mènent à « Aide et diagnostic ».
   Routes : #/parametres (liste sur mobile, 1re rubrique sur grand écran), #/parametres/<rubrique>. */

import * as store from "../core/store.js";
import * as offline from "../core/offline.js";
import { download, get, request, send } from "../core/api.js";
import { href } from "../core/router.js";
import {
  Button, Check, EmptyState, ErrorState, Field, Menu, Meter, Modal, Notice, PageHead, Segmented, Skeleton, Switch, Tag,
  confirmDialog, guard, h, icon, input, select, textarea, toast,
} from "../core/ui.js";
import { date, dateTime, num, plural, toNumber } from "../core/format.js";
import { card, form, isExpert, numberInput, saveSettings, setExpert, submit } from "./parametres-common.js";
import { renderHelp } from "./parametres-aide.js";
import { renderSync } from "./parametres-synchro.js";
import { renderCollections } from "./parametres-collections.js";
import { renderTransfer } from "./parametres-transfert.js";
import { renderVault } from "./parametres-sauvegardes.js";
import { isApp } from "../core/android.js";
import { diffState } from "../core/nav.js";

export { isExpert };

const SECTIONS = [
  { id: "donnees", label: "Collection et données", hint: "Importer, exporter, sauvegarder, partager", icon: "database", render: renderData },
  { id: "collections", label: "Collections et comptes", hint: "Plusieurs collections, profils, partage", icon: "books", render: renderCollections },
  { id: "transfert", label: "Importer / Exporter", hint: "CSV, Excel, autres plateformes", icon: "upload", render: renderTransfer },
  { id: "sauvegardes", label: "Sauvegardes", hint: "Sauvegarder, planifier, restaurer", icon: "download", render: renderVault },
  { id: "synchro", label: "Synchronisation", hint: isApp ? "Avec un serveur MangaTrack, facultatif" : "Application Android, téléphones associés", icon: "sync", render: renderSync },
  { id: "prix", label: "Prix et boutiques", hint: "Boutiques, surveillance, estimation", icon: "euro", render: renderPrices },
  { id: "connecteurs", label: "Services connectés", hint: "Sites, clés et webhook, au même endroit", icon: "plug", render: renderConnectors },
  { id: "notifications", label: "Notifications", hint: "Discord, e-mail", icon: "bell", render: renderNotifications },
  { id: "apparence", label: "Apparence", hint: "Thème, langue des résumés", icon: "palette", render: renderAppearance },
  { id: "compte", label: "Compte", hint: "Mot de passe, déconnexion", icon: "user", render: renderAccount, web: true },
  { id: "aide", label: "Aide et diagnostic", hint: "Signaler un problème, diagnostic, mises à jour", icon: "alert", render: renderHelp },
  { id: "avance", label: "Avancé", hint: "Report vers d'autres outils, maintenance", icon: "terminal", render: renderAdvanced },
].filter((s) => !(isApp && s.web)); // pas de compte dans l'application Android
// Joignables par adresse sans figurer dans la liste : écarts (lien depuis MangaCollec et le menu),
// anciennes rubriques fusionnées dans « Aide et diagnostic ».
const HIDDEN = [
  { id: "ecarts", label: "Écarts entre sources", icon: "sync", render: renderDiffs },
];
const ALIASES = { rapport: "aide", application: "aide" };
const findSection = (id) => SECTIONS.find((s) => s.id === (ALIASES[id] || id)) || HIDDEN.find((s) => s.id === id) || null;

const wide = () => window.matchMedia("(min-width: 1024px)").matches;
let token = 0;

export function render(root, params, ctx) {
  const section = findSection(params.section);
  const current = section || (wide() ? SECTIONS[0] : null);
  if (current) ctx.setTitle(`${current.label} · Paramètres`);

  // Sans barre latérale (téléphone, tablette), « Écarts entre sources » s'ajoute en tête de liste
  // quand une source synchronisée est disponible, avec le nombre d'écarts à arbitrer (R2).
  const row = (s, badge = null) => h("li", {},
    h("a", { class: "list-row settings-link", href: href("/parametres", s.id), "aria-current": current?.id === s.id ? "page" : null },
      h("span", { class: "settings-ico" }, icon(s.icon)),
      h("span", { class: "list-row-main" }, h("span", { text: s.label }), h("small", { text: s.hint })),
      badge, icon("chevron-right", "ico-s settings-chevron")));
  const list = h("ul", { class: "list" });
  const drawList = () => {
    const { available, count } = diffState();
    const diffRow = available || count ? row({ ...HIDDEN[0], hint: count ? "Écarts à arbitrer avec les sites synchronisés" : "Comparer MangaTrack et les sites synchronisés" },
      count ? h("span", { class: "nav-badge", title: `${count} écart(s) à arbitrer`, text: num(count) }) : null) : null;
    list.replaceChildren(...[diffRow, ...SECTIONS.map((s) => row(s))].filter(Boolean));
  };
  drawList();
  window.addEventListener("mt4:diffs-state", drawList);
  const nav = h("nav", { class: "settings-nav", "aria-label": "Rubriques des paramètres" }, list);

  const content = h("div", { class: "settings-content" });
  const layout = h("div", { class: ["settings-layout", current ? "has-section" : "is-index"] }, nav, content);
  root.append(h("div", { class: "page" },
    PageHead(current && !wide() ? { title: current.label, back: { href: "#/parametres", label: "Paramètres" } } : { title: "Paramètres" }),
    layout));
  if (current) drawSection(current, content);
  // Passage mobile ⇄ grand écran : la liste ou la rubrique doit rester cohérente.
  const mq = window.matchMedia("(min-width: 1024px)");
  const onChange = () => { if (!section) { root.replaceChildren(); render(root, params, ctx); } };
  mq.addEventListener("change", onChange);
  return () => { mq.removeEventListener("change", onChange); window.removeEventListener("mt4:diffs-state", drawList); };
}

async function drawSection(section, content) {
  const mine = ++token;
  content.replaceChildren(Skeleton({ kind: "lines", count: 6 }));
  try {
    const nodes = await section.render(() => drawSection(section, content));
    if (mine !== token) return;
    content.replaceChildren(h("h2", { class: "sr-only", text: section.label }), ...[nodes].flat().filter(Boolean));
  } catch (error) {
    if (mine !== token) return;
    content.replaceChildren(ErrorState({ message: error.message, onRetry: () => drawSection(section, content) }));
  }
}

// ------------------------------------------------------------------ Ma collection et données
/** Aperçu d'import : données personnelles qui seront reprises (lu, prix payé, emplacement, note). */
function personalLine(personal) {
  if (!personal) return null;
  const parts = [[personal.read, "marqué lu", "marqués lus"], [personal.paid, "prix payé", "prix payés"],
    [personal.location, "emplacement", "emplacements"], [personal.note, "note", "notes"]]
    .filter(([n]) => n).map(([n, one, many]) => plural(n, one, many));
  return parts.length ? h("li", {}, `Données personnelles reprises : ${parts.join(" · ")}`) : null;
}

async function renderData(redraw) {
  const [sources, status] = await Promise.all([get("/api/sources"), store.loadStatus().catch(() => ({}))]);
  const c = sources.counts || {};
  const report = h("div", { class: "stack-s", "aria-live": "polite" });

  // Import : aperçu d'abord (aucune écriture), puis confirmation explicite.
  async function preview(run, label) {
    const r = await run({ preview: true });
    let unown = false;
    const lines = [
      h("li", {}, `${plural(r.added, "tome deviendra possédé", "tomes deviendront possédés")} · ${plural(r.already, "déjà possédé", "déjà possédés")}`),
      r.to_create?.length ? h("li", {}, `${plural(r.to_create.length, "série créée", "séries créées")} : ${r.to_create.slice(0, 6).map((x) => x.title).join(", ")}${r.to_create.length > 6 ? "…" : ""}`) : null,
      r.unmatched_count ? h("li", {}, `${plural(r.unmatched_count, "ligne non reconnue", "lignes non reconnues")} : ${r.unmatched.slice(0, 8).join(" · ")}`) : null,
      r.conflicts_count ? h("li", {}, `${plural(r.conflicts_count, "conflit")} : ${r.conflicts.slice(0, 8).join(" · ")}`) : null,
      personalLine(r.personal),
      r.personal_conflicts?.length ? h("li", {}, `${plural(r.personal_conflicts.length, "prix payé non importé", "prix payés non importés")} (déjà un autre montant) : ${r.personal_conflicts.slice(0, 4).join(" · ")}`) : null,
      r.ignored_columns?.length ? h("li", {}, `${plural(r.ignored_columns.length, "colonne non importée", "colonnes non importées")} : ${r.ignored_columns.join(", ")}`) : null,
    ];
    const modal = Modal({
      title: `Aperçu de l'import — ${label}`,
      content: h("div", { class: "stack" },
        Notice({ text: "Rien n'est encore enregistré. Vérifiez puis confirmez." }),
        h("ul", { class: "stack-s import-summary" }, lines),
        r.conflicts_count ? Check({ label: `Appliquer aussi les ${r.conflicts_count} « non possédé » (retire ces tomes de la collection)`, onChange: (v) => { unown = v; } }) : null),
      actions: [
        { label: "Annuler", variant: "ghost", value: false },
        { label: "Importer", variant: "primary", onClick: async (e, m) => {
          const done = await guard(e.currentTarget, () => run({ preview: false, unown }));
          if (!done) return;
          m.close(true);
          report.replaceChildren(Notice({ tone: done.unmatched_count || done.conflicts_count ? "warn" : "ok", text: done.summary || "Import terminé." }));
          toast("Import terminé.", { tone: "success" });
          store.revalidate({ delay: 0 });
        } },
      ],
    });
    return modal.closed;
  }

  const createBox = h("input", { type: "checkbox", name: "create", checked: true });
  const fileInput = h("input", { type: "file", accept: ".csv,.txt,.xlsx", class: "sr-only", id: "import-file" });
  fileInput.addEventListener("change", () => guard(null, async () => {
    const file = fileInput.files[0];
    fileInput.value = "";
    if (!file) return;
    const xlsx = file.name.toLowerCase().endsWith(".xlsx");
    const body = xlsx ? await file.arrayBuffer() : await file.text();
    const run = ({ preview: p, unown }) => request(`/api/import/${xlsx ? "xlsx" : "csv"}?create=${createBox.checked}&name=${encodeURIComponent(file.name.slice(0, 80))}${p ? "&preview=true" : ""}${unown ? "&allow_unown=true" : ""}`,
      { method: "POST", body, headers: { "Content-Type": xlsx ? "application/octet-stream" : "text/csv" } }).then((r) => r.json());
    await preview(run, file.name);
  }));
  const isbnArea = textarea({ name: "text", rows: "3", placeholder: "Un ISBN par ligne : ces tomes seront marqués possédés", minlength: "10" });

  const importCard = card("Importer", "Fichier CSV ou Excel (colonnes Série, Tome, ISBN, Possédé, Éditeur — par exemple l'export d'un autre site), ou simple liste d'ISBN.",
    h("div", { class: "btn-row" },
      h("label", { class: "btn btn--primary", for: "import-file" }, icon("upload"), "Choisir un fichier…"), fileInput,
      h("label", { class: "check" }, createBox, h("span", { text: "Créer les séries inconnues" }))),
    form((data, button) => {
      const text = String(data.get("text") || "").trim();
      if (text.length < 10) { toast("Collez au moins un ISBN.", { tone: "error" }); return; }
      guard(button, () => preview(({ preview: p }) => send(`/api/import/isbn${p ? "?preview=true" : ""}`, "POST", { text }), "liste d'ISBN"));
    }, Field({ label: "Liste d'ISBN", control: isbnArea }), h("div", {}, Button({ label: "Vérifier la liste", type: "submit" }))),
    report,
    sources.imports?.length ? h("details", { class: "disclosure" }, h("summary", { text: `Historique des imports (${sources.imports.length})` }),
      h("ul", { class: "list" }, sources.imports.map((i) => h("li", { class: "list-row" }, h("span", { class: "list-row-main" }, h("span", { text: i.label }), h("small", { text: `${dateTime(i.at)} · ${i.summary}` })))))) : null);

  const exportCard = card("Exporter", "Toute votre collection, réimportable ici ou ailleurs.",
    h("div", { class: "btn-row" },
      Button({ label: "Collection (CSV)", icon: "download", onClick: (e) => guard(e.currentTarget, () => download("/api/export/collection.csv", "collection.csv")) }),
      Button({ label: "Classeur Excel complet", icon: "download", onClick: (e) => guard(e.currentTarget, () => download("/api/export/workbook.xlsx", "collection.xlsx")) }),
      status.mail ? Button({ label: "Envoyer par e-mail", icon: "mail", onClick: () => mailDialog(status) }) : null),
    status.mail ? null : h("p", { class: "muted small" }, "Pour envoyer le classeur par e-mail : ", h("a", { href: "#/parametres/connecteurs", text: "régler le serveur d'envoi (Services connectés)" }), "."));

  const restoreInput = h("input", { type: "file", accept: "application/json,.json", class: "sr-only", id: "restore-file" });
  restoreInput.addEventListener("change", () => guard(null, async () => {
    const file = restoreInput.files[0];
    restoreInput.value = "";
    if (!file) return;
    const ok = await confirmDialog({ title: "Restaurer cette sauvegarde ?", text: `Vos données personnelles (liste d'achats, notes, exemplaires, prêts, saisies locales, réglages) seront remplacées par celles de « ${file.name} ».`, confirmLabel: "Restaurer", danger: true });
    if (!ok) return;
    const r = await request("/api/backup/restore", { method: "POST", body: await file.text(), headers: { "Content-Type": "application/json" } }).then((x) => x.json());
    const parts = Object.entries(r.restored || {}).filter(([, n]) => n).map(([k, n]) => `${k} ${n}`);
    toast(`Restauré : ${parts.join(", ") || "rien"}.`, { tone: "success" });
    await store.load({ force: true });
    redraw();
  }));
  const backupCard = card("Sauvegardes", "Tout ce qui est à vous tient dans la sauvegarde personnelle. Rangez-la où vous voulez (cloud, NAS…). Sauvegarde automatique chaque nuit, sans mot de passe ni clé, si un dossier de sauvegarde est configuré sur le serveur.",
    h("div", { class: "btn-row" },
      Button({ label: "Sauvegarde personnelle (.json)", icon: "download", variant: "primary", onClick: (e) => guard(e.currentTarget, () => download("/api/backup/personal.json", "mangatrack-perso.json")) }),
      h("label", { class: "btn", for: "restore-file" }, icon("upload"), "Restaurer…"), restoreInput),
    h("details", { class: "disclosure" }, h("summary", { text: "Base complète (.db)" }),
      h("div", { class: "stack-s" },
        // Téléchargement par défaut expurgé (backup.sqlite_bytes(include_secrets=False), validation 4.0 P2).
        Notice({ tone: "info", text: "Copie de toute la base (catalogue, collection, dépenses, réglages), sans les secrets : compte et mot de passe, clé de session, webhook Discord, clés et jetons en sont retirés. Restaurée, elle ramène à l'assistant de première installation (compte à recréer)." }),
        h("div", {}, Button({ label: "Télécharger la base complète", icon: "download", onClick: (e) => guard(e.currentTarget, () => download("/api/backup/full.sqlite", "mangatrack.db")) })))));

  const summary = Notice({ text: `Dans MangaTrack : ${plural(c.local_series || 0, "série créée", "séries créées")}, ${plural(c.local_follows || 0, "édition suivie", "éditions suivies")}, ${plural(c.local_possessions || 0, "tome possédé", "tomes possédés")}. Votre collection est la référence ; les sites externes ne sont que des sources facultatives.` });
  return [summary, importCard, exportCard, backupCard];
}

function mailDialog(status) {
  const to = input({ name: "to", type: "email", required: true, multiple: true, value: status.mail_default_to || "", autocomplete: "email" });
  const subject = input({ name: "subject", value: "Ma collection manga", maxlength: "200" });
  Modal({
    title: "Envoyer le classeur",
    content: h("div", { class: "stack" }, Field({ label: "Destinataire(s)", control: to, help: "Séparez plusieurs adresses par une virgule." }), Field({ label: "Objet", control: subject })),
    actions: [{ label: "Annuler", variant: "ghost", value: false }, { label: "Envoyer", variant: "primary", icon: "mail", onClick: async (e, m) => {
      const list = to.value.split(/[,;\s]+/).filter(Boolean);
      if (!list.length) { toast("Indiquez au moins une adresse.", { tone: "error" }); return; }
      const ok = await guard(e.currentTarget, () => send("/api/mail", "POST", { to: list, subject: subject.value || "Ma collection manga" }));
      if (ok) { m.close(true); toast("Classeur envoyé.", { tone: "success" }); }
    } }],
  });
}

// ------------------------------------------------------------------ Budget, prix et boutiques
async function renderPrices(redraw) {
  const st = store.settings();
  const expert = isExpert();

  // Prix des tomes : une seule cascade côté serveur (Catalog.price_info) ; le barème de dernier
  // recours est fixe, par catégorie, daté. Seul le coefficient occasion reste réglable.
  const estimation = card("Estimation des prix", "Un tome vaut le dernier prix neuf relevé en boutique, sinon le prix que vous avez saisi pour son édition (fiche série), sinon son prix Google Books, sinon le tarif éditeur BnF de sa catégorie, sinon le barème fixe de sa catégorie. Le même prix sert partout (valeur, statistiques, plan d'achat) et n'est jamais confondu avec ce que vous avez payé.",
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
        s.preview === "ebay" && !ebayKey ? Tag("Clé à saisir", { tone: "loan", icon: "alert", title: "Services connectés › eBay" })
          : s.auto ? Tag("Comparée", { tone: "brand", icon: "euro" }) : Tag("Lien seulement", { icon: "external" }),
        s.search_url ? Tag("Recherche directe", { icon: "store" }) : null)),
    Button({ label: `Modifier ${s.name}`, icon: "edit", variant: "ghost", iconOnly: true, onClick: () => editShop(shops, i, drawShops, expert) }))));
  drawShops();
  const shopsCard = card("Boutiques", "Liens et comparaison des prix des tomes, relevés de prix et recherche directe du mode magasin. {isbn}, {isbn10} et {query} (série + tome, ou saisie en magasin) sont remplacés dans l'adresse. Quand vous lancez un relevé, MangaTrack se présente aux boutiques avec l'identité de votre navigateur suivie de « MangaTrack » (jamais vos cookies) ; un site qui refuse reste un lien.",
    shopList,
    h("div", { class: "form-actions" },
      Button({ label: "Ajouter une boutique", icon: "plus", onClick: () => { shops.push({ id: `boutique${shops.length + 1}`, name: "Nouvelle boutique", condition: "neuf", url: "https://", auto: false, preview: "", browser_ua: false }); editShop(shops, shops.length - 1, drawShops, expert, true); } }),
      Button({ label: "Enregistrer les boutiques", variant: "primary", onClick: (e) => saveShops(shops, e.currentTarget, redraw) })));
  const budgetLink = h("p", { class: "muted small" }, "Budget mensuel, frais de port et budgets par série : ",
    h("a", { href: "#/achats/budget", text: "Achats › Budget" }), ".");
  return [shopsCard, await watchCard(redraw), estimation, budgetLink];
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
  return card("Surveillance des prix", "MangaTrack relit tout seul, à petite dose, le prix des tomes de votre liste d'achats et des envies qui ont une alerte occasion. Jamais toute la collection. Une boutique qui refuse est laissée tranquille jusqu'au passage suivant.",
    watch.available ? null : Notice({ tone: "warn", text: "Le service « Boutiques » est inactif : aucun prix n'est lu." }, h("p", {}, h("a", { href: "#/parametres/connecteurs", text: "L'activer dans Services connectés" }))),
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
      expert ? h("label", { class: "check" }, ua, h("span", { text: "Relevés automatiques : se présenter comme un navigateur, suivi de « MangaTrack ». Les relevés que vous lancez utilisent déjà votre navigateur." })) : null,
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
  const discord = card("Discord", "Rappels de sortie, nouveaux tomes et nouvelles éditions, occasions sous votre seuil et récapitulatif du budget, dans un salon Discord.",
    status.discord ? h("div", { class: "row" }, Tag("Discord relié", { tone: "read", icon: "check" }), h("a", { class: "small", href: "#/parametres/connecteurs", text: "Changer le webhook" }))
      : Notice({ text: "Aucun salon relié : les alertes ne partent pas." }, h("p", {}, h("a", { href: "#/parametres/connecteurs", text: "Coller l'adresse du webhook (Services connectés › Discord)" }))),
    h("hr"),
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
      Button({ label, icon: ico, size: "small", attrs: { disabled: !status.discord, title: status.discord ? null : "Configurez d'abord le webhook" },
        onClick: (e) => guard(e.currentTarget, async () => { const r = await send(`/api/notify/${action}`, "POST", {}); toast(`${plural(r.sent ?? 0, "message envoyé", "messages envoyés")}.`, { tone: "success" }); }) }))));

  const mail = card("E-mail", "Envoi du classeur de votre collection par e-mail.",
    status.mail
      ? h("div", { class: "stack-s" }, Tag("Serveur d'envoi configuré", { tone: "read", icon: "check" }),
        status.mail_default_to ? h("p", { class: "small" }, "Destinataire par défaut : ", h("strong", { text: status.mail_default_to })) : null,
        h("p", { class: "muted small" }, "Envoi du classeur : ", h("a", { href: href("/parametres", "donnees"), text: "Collection et données › Exporter" }), "."))
      : h("p", { class: "small" }, "Aucun serveur d'envoi. ", h("a", { href: "#/parametres/connecteurs", text: "Le régler dans Services connectés › E-mail" }), "."));
  return [discord, mail];
}

// ------------------------------------------------------------------ Services connectés
/* Une seule liste : chaque service porte son interrupteur, sa clé (ou son pseudo, son webhook) et ses
   détails. Aucune carte séparée pour les clés : on règle un service là où on l'active. */
const SERVICE_GROUPS = [
  { title: "Séries et informations", ids: ["mangacollec", "anilist", "mangaupdates", "wikipedia"] },
  { title: "Livres et prix", ids: ["bnf", "googlebooks", "openlibrary", "shops", "ebay"] },
  { title: "Alertes, envois et application", ids: ["discord", "smtp", "github"] },
];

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
    help: "Discord › Paramètres du salon › Intégrations › Webhooks. Les alertes à envoyer se choisissent dans Notifications." },
};

async function renderConnectors(redraw) {
  const [list, sources, smtp, status] = await Promise.all([get("/api/connectors"), get("/api/sources"), get("/api/account/smtp"), store.loadStatus({ force: true }).catch(() => ({}))]);
  const groups = SERVICE_GROUPS.map((g) => ({ title: g.title, items: list.filter((c) => g.ids.includes(c.id)) }));
  const known = new Set(SERVICE_GROUPS.flatMap((g) => g.ids));
  groups.at(-1).items.push(...list.filter((c) => !known.has(c.id)));
  return [
    Notice({ text: "Tout est facultatif : votre collection, vos achats et votre budget fonctionnent sans ces services. Un service inactif ne fait aucune requête. Les clés restent sur votre serveur et ne sont jamais réaffichées." }),
    h("section", { class: "card stack" }, groups.map((g) => h("div", { class: "stack-s" }, h("h3", { class: "h3", text: g.title }),
      h("ul", { class: "list" }, g.items.map((c) => serviceRow(c, { sources, smtp, status, redraw })))))),
    apiTokenCard(status, redraw)];
}

function serviceRow(c, { sources, smtp, status, redraw }) {
  const key = KEYS[c.id];
  const states = key ? (key.fields || [key]).map((f) => status.secrets?.[f.id] || {}) : [];
  const secret = key ? { set: states.every((x) => x.set), locked: states.some((x) => x.locked) } : null;
  const health = c.last_error && (!c.last_ok || c.last_error_at > c.last_ok)
    ? Tag("Erreur récente", { tone: "missing", icon: "alert", title: c.last_error })
    : c.last_ok ? Tag("Fonctionne", { tone: "read", icon: "check", title: `Dernier succès : ${dateTime(c.last_ok)}` }) : null;
  const own = c.id === "mangacollec" ? mangacollecPane(c, sources, status, redraw) : key ? secretPane(key, secret, redraw)
    : c.id === "shops" ? h("p", { class: "small" }, h("a", { href: "#/parametres/prix", text: "Choisir les boutiques (Prix et boutiques)" }))
      : c.id === "smtp" ? smtpPane(smtp, redraw) : null;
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
    c.always_on ? Tag("Source de base", { tone: "read", icon: "check", title: "Toujours active" })
      : Switch({ label: c.enabled ? "Actif" : "Inactif", checked: c.enabled, onChange: (checked, e) => toggleService(c, checked, e.target, sources, redraw) }));
}

async function toggleService(c, checked, box, sources, redraw) {
  const mc = c.id === "mangacollec";
  // Couper MangaCollec retire de la collection les tomes qui n'ont pas été adoptés : confirmation.
  if (mc && !checked && sources.counts?.mangacollec_possessions && !await confirmDialog({ title: "Désactiver MangaCollec ?",
    text: "Sans « Adopter en local » au préalable, ses tomes disparaissent de la collection (réversible en réactivant).", confirmLabel: "Désactiver", danger: true })) {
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

/** Profil MangaCollec : pseudo, synchronisation, adoption en local. */
function mangacollecPane(c, sources, status, redraw) {
  const mc = sources.mangacollec || {};
  const count = sources.counts?.mangacollec_possessions || 0;
  return h("div", { class: "stack-s" },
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
function apiTokenCard(status, redraw) {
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

// ------------------------------------------------------------------ Écarts entre sources
// GET /api/sources/diff, POST /api/sources/diff/decisions (app/sources_diff.py). Rien n'est écrit
// sur les sites : « Garder MangaTrack » met l'écart dans la liste à reporter, que la synchronisation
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
  if (r.not_pushable) notes.push(`${plural(r.not_pushable, "élément créé", "éléments créés")} dans MangaTrack, absent${r.not_pushable > 1 ? "s" : ""} de ${source.name}`);
  if (r.skipped) notes.push(`${plural(r.skipped, "écart déjà résolu", "écarts déjà résolus")}`);
  toast(`${plural(r.applied, "écart traité", "écarts traités")}${notes.length ? ` (${notes.join(", ")})` : ""}.`, { tone: "success" });
  if (choice === "source") await store.load({ force: true });
  window.dispatchEvent(new CustomEvent("mt4:diffs")); // pastille du menu latéral
  redraw();
}

/** Report guidé : une série à la fois (ouvrir la page du site, valider, suivante), puis synchronisation
    de vérification. Rien n'est écrit sur le site par MangaTrack : c'est vous, connecté, qui validez. */
function ReportGuide(source, verify, redraw) {
  const groups = source.outgoing;
  let i = 0;
  const box = h("div", { class: "stack-s" });
  const open = (group) => { if (group?.url) window.open(group.url, "_blank", "noopener,noreferrer"); };
  function draw() {
    if (i >= groups.length) {
      box.replaceChildren(
        h("p", { class: "small" }, h("strong", { text: "Tout est reporté. " }), `Lancez la vérification : MangaTrack relit ${source.name} et confirme chaque changement.`),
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
  const parts = [Notice({ text: "MangaTrack compare votre collection à la dernière lecture de chaque site synchronisé. Rien n'est écrit sur les sites : les changements à reporter sont listés avec un lien, puis la synchronisation suivante vérifie qu'ils sont faits." })];
  for (const source of data.sources) {
    if (!source.available) {
      parts.push(card(source.name, source.reason, h("div", {}, Button({ label: "Gérer les services", icon: "plug", href: "#/parametres/connecteurs" }))));
      continue;
    }
    const synced = source.last_sync ? `Dernière lecture ${dateTime(source.last_sync)}.` : "Jamais lu.";
    const verify = Button({ label: "Synchroniser pour vérifier", icon: "sync", onClick: (e) => guard(e.currentTarget, async () => {
      await send("/api/sync", "POST", { mode: "rapide" });
      window.dispatchEvent(new CustomEvent("mt4:sync"));
      toast("Synchronisation lancée : rouvrez cette page à la fin pour voir les reports vérifiés.");
    }) });

    if (!source.counts.total) {
      parts.push(card(source.name, synced, h("div", { class: "row" }, Tag("Identique à MangaTrack", { tone: "read", icon: "check" })), h("div", {}, verify)));
      continue;
    }

    // À reporter sur le site : une ligne par série, lien direct vers sa page.
    if (source.outgoing.length) {
      const pushed = source.items.filter((i) => i.decision === "push");
      const update = Button({ label: `Mettre à jour ${source.name}`, icon: "upload", variant: "primary", onClick: async () => {
        const n = source.outgoing.length;
        if (!await confirmDialog({ title: `Voulez-vous mettre à jour ${source.name} ?`,
          text: `${plural(n, "série à modifier", "séries à modifier")}. MangaTrack ouvre chaque page ${source.name} dans un nouvel onglet, connecté avec votre compte : vous validez le changement, puis « C'est fait, suivante ». À la fin, la synchronisation vérifie que tout est bien reporté.`,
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
          const lost = items.filter((i) => i.mangatrack && !i.source).length;
          if (lost && !await confirmDialog({ title: `Reprendre ${source.name} ?`, text: `${plural(lost, "élément sera retiré", "éléments seront retirés")} de MangaTrack pour correspondre à ${source.name}.`, confirmLabel: "Reprendre", danger: true })) return;
        }
        decideDiffs(e.currentTarget, source, choice, items, redraw);
      };
      const all = Check({ label: "Tout sélectionner", onChange: (checked) => { for (const c of checks) c.box.checked = checked; } });
      parts.push(card(`Écarts à arbitrer avec ${source.name} (${open.length})`, synced,
        h("div", { class: "btn-row" }, all),
        h("ul", { class: "list" }, checks.map(({ item, box }) => h("li", { class: "list-row" },
          h("label", { class: "check" }, box, h("span", { class: "list-row-main" },
            h("strong", { text: diffLabel(item) }),
            h("small", { text: `MangaTrack : ${item.mangatrack_label} · ${source.name} : ${item.source_label}` }))),
          item.series_removed ? Tag("Série retirée", { tone: "unreleased", title: "Série retirée de votre collection MangaTrack" }) : null,
          item.pushable ? null : Tag(`Absent de ${source.name}`, { tone: "missing", title: "Créé dans MangaTrack : ne peut pas être reporté" })))),
        h("div", { class: "btn-row" },
          Button({ label: "Garder MangaTrack", icon: "check", variant: "primary", title: `Ajoute à la liste « À reporter sur ${source.name} »`, onClick: act("push") }),
          Button({ label: `Reprendre ${source.name}`, icon: "download", title: `MangaTrack prend la valeur de ${source.name}`, onClick: act("source") }),
          Button({ label: "Ignorer", variant: "ghost", title: "Écart assumé : il n'est plus proposé", onClick: act("ignore") }))));
    }

    const ignored = source.items.filter((i) => i.decision === "ignore");
    if (ignored.length) {
      parts.push(card(`Écarts ignorés (${ignored.length})`, null,
        h("ul", { class: "list" }, ignored.map((item) => h("li", { class: "list-row" },
          h("span", { class: "list-row-main" }, h("span", { text: diffLabel(item) }),
            h("small", { text: `MangaTrack : ${item.mangatrack_label} · ${source.name} : ${item.source_label}` })),
          Button({ label: "Ne plus ignorer", variant: "ghost", size: "small", onClick: (e) => decideDiffs(e.currentTarget, source, "reset", [item], redraw) }))))));
    }
  }
  return parts;
}

/** Choix du mode de synchronisation ; la fin est signalée par main.js (événement mt4:sync). */
export function syncMenu(anchor) {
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

// ------------------------------------------------------------------ Apparence
async function renderAppearance() {
  const current = window.Theme?.get?.() || "auto";
  const language = store.settings().content_language || "fr";
  const languageCard = card("Langue des résumés", "Résumés des séries et des œuvres découvertes. Seule la langue choisie est affichée : sans résumé dans cette langue, la fiche l'indique.",
    Segmented({ label: "Langue des résumés", value: language, options: [
      { value: "fr", label: "Français" }, { value: "en", label: "Anglais" },
    ], onChange: (lang) => saveSettings({ content_language: lang }, null, `Résumés en ${lang === "fr" ? "français" : "anglais"}.`) }),
    h("p", { class: "muted small", text: "Français : Wikipédia FR (connecteur Wikipédia). Anglais : AniList (connecteur AniList)." }));
  return [languageCard, card("Thème", "Mémorisé sur cet appareil.",
    Segmented({ label: "Thème", value: current, options: [
      { value: "auto", label: "Automatique", icon: "refresh" }, { value: "light", label: "Clair", icon: "palette" }, { value: "dark", label: "Sombre", icon: "palette" },
    ], onChange: (mode) => { window.Theme?.set?.(mode); toast(`Thème : ${{ auto: "automatique (système)", light: "clair", dark: "sombre" }[mode]}.`); } }),
    h("p", { class: "muted small", text: "« Automatique » suit le réglage clair/sombre de votre téléphone ou ordinateur." }))];
}

// ------------------------------------------------------------------ Compte
async function renderAccount() {
  const status = await store.loadStatus().catch(() => ({}));
  const acc = status.account || {};
  const account = card("Mon compte", null,
    h("dl", { class: "kv" }, h("dt", { text: "Connecté en tant que" }), h("dd", {}, h("strong", { text: acc.username || "—" }))),
    acc.source === "assistant"
      ? form(async (data, button, el) => {
        const ok = await guard(button, () => send("/api/account/password", "POST", { current: data.get("current"), new: data.get("new") }), { success: "Mot de passe changé." });
        if (ok) el.reset();
      }, h("h4", { text: "Changer le mot de passe" }),
      h("div", { class: "form-grid" },
        Field({ label: "Mot de passe actuel", control: input({ name: "current", type: "password", autocomplete: "current-password", required: true }) }),
        Field({ label: "Nouveau mot de passe", control: input({ name: "new", type: "password", autocomplete: "new-password", minlength: "10", required: true }), help: "10 caractères minimum." })),
      h("div", { class: "form-actions" }, submit("Changer le mot de passe")))
      : Notice({ text: "Le mot de passe est défini par le déploiement (variable d'environnement) : il se change côté serveur." }));

  const logout = card("Session", "La déconnexion efface aussi la copie hors ligne enregistrée sur cet appareil.",
    h("div", {}, Button({ label: "Se déconnecter", icon: "logout", variant: "danger", onClick: (e) => guard(e.currentTarget, () => offline.logout()) })));
  return [account, logout];
}

// ------------------------------------------------------------------ Avancé
async function renderAdvanced(redraw) {
  const expert = isExpert();
  const toggle = card("Options avancées", "Pour l'auto-hébergement et les intégrations. Rien de tout cela n'est nécessaire au quotidien.",
    Switch({ label: "Afficher les options avancées", checked: expert, onChange: (on) => { setExpert(on); redraw(); } }));
  if (!expert) return [toggle];

  // Système, journal (→ Aide et diagnostic) et détail des connecteurs (→ Services connectés) ont déménagé.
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
  const report = card("Report vers d'autres outils (⇄)", "Après une modification, MangaTrack propose de la reporter dans ces outils. {query} = titre de la série, {mangacollec} = page MangaCollec.",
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

  return [toggle, pending, report, maintenance];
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

