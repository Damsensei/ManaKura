/* Accueil simple par défaut : le personnage de la collection affichée, derniers ajouts, dernières lectures, dernières sorties, et rien d'autre (retour utilisateur
   du 29/12). Le bouton « Ajouter un widget » ouvre le catalogue (pages/accueil-widgets.js) : ajouter, retirer, ordonner.
   Choix gardé dans /api/preferences sous `home.shown` = [ids affichés, dans l'ordre] (repli localStorage,
   pages/accueil-prefs.js). L'ancienne disposition `home.widgets`, où tout était affiché, n'est plus lue.
   Collection vide : écran de premier lancement guidé. */

import * as store from "../core/store.js";
import { get, hold, send } from "../core/api.js";
import { Button, EmptyState, ErrorState, Modal, Notice, PageHead, Skeleton, h, icon, toast } from "../core/ui.js";
import { GROUPS, WIDGETS, today } from "./accueil-widgets.js";
import { addDays, relative } from "../core/format.js";
import { isApp } from "../core/android.js";
import { isReadOnly } from "../core/collections.js";
import { getPref, setPref } from "./accueil-prefs.js";
import { updateNotice } from "./maj.js";

const PREF = "home.shown";
const DEFAULT = WIDGETS.filter((w) => w.byDefault).map((w) => w.id);
const widgetOf = (id) => WIDGETS.find((w) => w.id === id);
const STYLES = ["/assets/v4/css/pages/stats.css", "/assets/v4/css/pages/accueil.css", "/assets/v4/css/pages/lecture.css"]; // stats.css : styles de charts.js

/** Feuille de la page, ajoutée une seule fois (CSP : <link> vers 'self', jamais de style inline). */
function loadStyle(url) {
  if (document.querySelector(`link[data-page-style="${url}"]`)) return Promise.resolve();
  return new Promise((resolve) => {
    const link = h("link", { rel: "stylesheet", href: url, dataset: { pageStyle: url } });
    link.addEventListener("load", resolve, { once: true });
    link.addEventListener("error", resolve, { once: true });
    setTimeout(resolve, 1500);
    document.head.append(link);
  });
}

/** Widgets affichés, dans l'ordre : ids inconnus et doublons retirés ; rien d'enregistré = accueil simple. */
export function normalizeShown(raw) {
  return Array.isArray(raw) ? [...new Set(raw.filter(widgetOf))] : [...DEFAULT];
}

/** « Bonjour » + dernière synchronisation de la source, s'il y en a une. */
function greeting() {
  const hour = new Date().getHours();
  const status = store.status();
  const sync = (isApp || status?.user) && !status?.sync?.error && status?.sync?.finished_at;  // sans source connectée, rien n'a été synchronisé
  return [`${hour >= 18 || hour < 5 ? "Bonsoir" : "Bonjour"} ! Voici votre bibliothèque manga.`, status?.source_changed ? "Votre source connectée n'est plus lisible pour l'instant : votre collection reste intacte (Paramètres › Services connectés)."
    : sync ? `Collection synchronisée ${relative(sync)}.` : null].filter(Boolean).join(" ");
}

function isEmptyCollection() {
  return !store.editions().some((e) => (e.owned || 0) > 0 || e.following === "suivie");
}

// ------------------------------------------------------------------ premier lancement
function FirstRun() {
  if (isReadOnly()) return EmptyState({ title: "Collection vide", text: "Il n'y a encore aucune série à consulter ici." });
  const steps = [
    { n: 1, title: "Ajoutez votre première série", text: "Cherchez un titre, ou créez-le vous-même : seuls le titre et les tomes possédés (ex. 1-5) sont nécessaires.", action: Button({ label: "Ajouter une série", icon: "plus", variant: "primary", href: "#/ajout" }) },
    { n: 2, title: "Ou scannez vos tomes", text: "Le code-barres au dos d'un tome suffit ; en librairie, le mode magasin vous dit si vous l'avez déjà.", action: Button({ label: "Scanner un code-barres", icon: "scan", href: "#/magasin?scan=1" }) },
    { n: 3, title: "Vous avez déjà une liste ?", text: "Importez un fichier CSV, Excel ou une liste d'ISBN.", action: Button({ label: "Importer un fichier", icon: "upload", href: "#/parametres/transfert" }) },
    { n: 4, title: "Facultatif : votre budget du mois", text: "ManaKura vous dira ce qu'il vous reste à dépenser et quoi acheter en priorité.", action: Button({ label: "Définir mon budget", icon: "euro", href: "#/achats/budget" }) },
    ...(!isApp && !store.status()?.user ? [{ n: 5, title: "Facultatif : connecter un service", text: "Résumés, prix, alertes : chaque service s'active un par un. Votre collection fonctionne sans aucun d'eux.", action: Button({ label: "Services connectés", icon: "plug", href: "#/parametres/connecteurs" }) }] : []),
    ...(isApp ? [{ n: 5, title: "Vous avez un serveur ManaKura ?", text: "Associez ce téléphone pour retrouver votre collection et garder les deux à jour. Sinon, tout fonctionne ici.", action: Button({ label: "Synchroniser", icon: "sync", href: "#/parametres/synchro" }) }] : []),
  ];
  return h("section", { class: "first-run", "aria-labelledby": "first-run-title" },
    h("div", { class: "first-run-intro" }, h("span", { class: "brand-logo first-run-logo" }),
      h("h2", { id: "first-run-title", text: "Bienvenue ! Commençons votre collection" }),
      h("p", { class: "muted", text: "Votre accueil se remplira ensuite tout seul : votre personnage, vos derniers ajouts, vos lectures et les dernières sorties." })),
    h("ol", { class: "first-run-steps" }, steps.map((s) => h("li", { class: "card first-run-step" },
      h("span", { class: "first-run-num", "aria-hidden": "true", text: String(s.n) }),
      h("div", { class: "stack-s" }, h("h3", { text: s.title }), h("p", { class: "small muted", text: s.text }), h("div", {}, s.action))))));
}

// ------------------------------------------------------------------ page
export async function render(root, params, ctx) {
  await Promise.all(STYLES.map(loadStyle));
  ctx.setTitle("Accueil");
  const page = h("div", { class: "page home" });
  root.append(page);

  if (isEmptyCollection()) {
    page.append(PageHead({ title: "Accueil", subtitle: "Votre assistant de collection." }), FirstRun());
    const off = store.subscribe(() => { if (!isEmptyCollection()) ctx.navigate("/", { replace: true }); });
    return off;
  }

  // Sources partagées (une requête chacune, réutilisée par tous les widgets).
  const cache = new Map();
  const loaders = {
    budget: () => get("/api/budget/overview"),
    plan: () => send("/api/plan", "POST", { strategy: "equilibre", include_shipping: false, cart: [] }, { noQueue: true, reads: true }),
    reading: () => get("/api/reading"),
    characters: async () => (await import("../core/characters.js")).loadCharacters(),
    ledger: () => get(`/api/ledger?from=${addDays(today(), -30)}`),
    favorites: async () => {
      const lists = await get("/api/lists?kind=favoris");
      return Promise.all((lists || []).filter((l) => l.count > 0).slice(0, 5).map((l) => get(`/api/lists/${l.id}`)));
    },
  };
  const src = Object.fromEntries(Object.keys(loaders).map((k) => [k, () => {
    if (!cache.has(k)) cache.set(k, loaders[k]().catch((e) => { cache.delete(k); throw e; }));
    return cache.get(k);
  }]));

  // La disposition vient du serveur : sans ce squelette, l'écran resterait vide tant qu'il ne répond pas.
  const waiting = Skeleton({ kind: "lines", count: 6 });
  page.append(waiting);
  let shown = normalizeShown(await getPref(PREF, null));
  waiting.remove();
  let alive = true;
  const grid = h("div", { class: "home-grid" });
  const add = Button({ write: "prefs", label: "Ajouter un widget", icon: "plus", attrs: { "aria-haspopup": "dialog" }, onClick: () => openCatalogue() });
  page.append(PageHead({ title: "Accueil", subtitle: greeting(), actions: [add] }), grid);

  const cards = new Map(); // id → { el, body, foot, count }

  async function fill(widget, { quiet = false } = {}) {
    const card = cards.get(widget.id);
    if (!card) return;
    if (!quiet) card.body.replaceChildren(Skeleton({ kind: "lines", count: 3 }));
    try {
      const out = await widget.render(src, { refresh });
      if (!alive) return;
      card.body.replaceChildren(...out.body);
      card.foot.replaceChildren(...(out.actions || []));
      card.count.textContent = out.count ? String(out.count) : "";
      card.count.hidden = !out.count;
    } catch (error) {
      if (!alive) return;
      card.body.replaceChildren(ErrorState({ title: "Widget indisponible", message: error.message, onRetry: () => fill(widget) }));
      card.foot.replaceChildren();
    }
  }

  function Card(widget) {
    const body = h("div", { class: "widget-body" });
    const foot = h("div", { class: "widget-actions" });
    const count = h("span", { class: "widget-count num", hidden: true });
    const titleId = `w-${widget.id}`;
    const el = h("section", { class: `card widget${widget.wide ? " widget--wide" : ""}`, dataset: { widget: widget.id }, "aria-labelledby": titleId },
      h("header", { class: "widget-head" }, h("h2", { id: titleId }, widget.title, count), foot), body);
    const card = { el, body, foot, count };
    cards.set(widget.id, card);
    fill(widget);
    return card;
  }

  function drawGrid() {
    for (const id of [...cards.keys()]) if (!shown.includes(id)) cards.delete(id); // réaffiché plus tard : données relues
    grid.replaceChildren(...shown.map((id) => (cards.get(id) || Card(widgetOf(id))).el));
    if (!shown.length) grid.append(h("p", { class: "muted", text: "Votre accueil est vide. « Ajouter un widget » le remplit." }));
  }

  let saveTimer = null;
  let saved = null; // attendu par un changement de collection
  function change(next) {
    shown = next;
    drawGrid();
    clearTimeout(saveTimer);
    if (!saved) hold(new Promise((resolve) => { saved = resolve; }));
    saveTimer = setTimeout(async () => {
      const done = saved;
      saved = null;
      try {
        if (await setPref(PREF, shown) !== "serveur") toast("Accueil enregistré sur cet appareil seulement (serveur injoignable).", { tone: "info" });
      } finally { done(); }
    }, 300);
  }

  /** Une seule fenêtre : ce qui est affiché (ordre, retrait), puis ce qui peut s'ajouter. Chaque geste s'applique aussitôt. */
  function openCatalogue() {
    const said = h("p", { class: "sr-only", role: "status" });
    const box = h("div", { class: "stack" });
    const row = (w, tools) => h("li", { class: "list-row", dataset: { choice: w.id } }, h("span", { class: "widget-ico", "aria-hidden": "true" }, icon(w.icon)),
      h("span", { class: "list-row-main" }, h("span", { text: w.title }), h("small", { text: w.question })), h("span", { class: "widget-tools" }, tools));
    const tool = (w, name, label, options, next, message) => Button({ label: `${label} « ${w.title} »`, iconOnly: true, variant: "ghost", ...options,
      attrs: { ...options.attrs, dataset: { tool: name } }, onClick: () => {
        change(next());
        draw();
        said.textContent = `${w.title} ${message}`;
        const same = box.querySelector(`[data-choice="${w.id}"]`); // le clavier reste sur la même ligne
        (same?.querySelector(`[data-tool="${name}"]:not(:disabled)`) || same?.querySelector("button:not(:disabled)"))?.focus();
      } });
    const moved = (i, delta) => () => { const next = [...shown]; next.splice(i + delta, 0, ...next.splice(i, 1)); return next; };
    function draw() {
      const others = GROUPS.map((g) => ({ ...g, items: WIDGETS.filter((w) => w.group === g.id && !shown.includes(w.id)) })).filter((g) => g.items.length);
      const list = (rows) => h("ul", { class: "list" }, rows);
      box.replaceChildren(...[
        shown.length ? h("section", { class: "stack-s" }, h("h3", { text: "Sur mon accueil" }), list(shown.map((id, i) => {
          const w = widgetOf(id);
          return row(w, [
            tool(w, "up", "Monter", { icon: "chevron-down", attrs: { class: "btn btn--ghost btn--icon widget-up", disabled: i === 0 } }, moved(i, -1), "monté."),
            tool(w, "down", "Descendre", { icon: "chevron-down", attrs: { disabled: i === shown.length - 1 } }, moved(i, 1), "descendu."),
            tool(w, "toggle", "Retirer", { icon: "x" }, () => shown.filter((x) => x !== id), "retiré de l'accueil."),
          ]);
        }))) : null,
        ...others.map((g) => h("section", { class: "stack-s" }, h("h3", { text: g.title }), list(g.items.map((w) =>
          row(w, tool(w, "toggle", "Ajouter", { icon: "plus", variant: "secondary" }, () => [...shown, w.id], "ajouté à l'accueil.")))))),
        shown.join() === DEFAULT.join() ? null : h("div", {}, Button({ label: "Revenir à l'accueil simple", icon: "refresh", variant: "ghost", onClick: () => { change([...DEFAULT]); draw(); said.textContent = "Accueil simple rétabli."; } })),
      ].filter(Boolean));
    }
    draw();
    Modal({ title: "Widgets de l'accueil", content: [said, box], actions: [{ label: "Terminé", variant: "primary", value: true }] });
  }

  /** Recharge une source puis les widgets qui en dépendent (sans squelette : pas de clignotement). */
  function refresh(source) {
    if (source) cache.delete(source);
    for (const w of WIDGETS) if (cards.has(w.id)) fill(w, { quiet: true });
  }

  drawGrid();
  if (store.isOffline()) page.insertBefore(Notice({ tone: "warn", text: "Hors ligne : certains widgets (budget, plan, lecture) ont besoin du serveur." }), grid);

  updateNotice().then((notice) => { if (alive && notice) page.insertBefore(notice, grid); }).catch(() => { /* rien à annoncer */ });

  // Données modifiées ailleurs (achat, lecture, synchronisation) : budget, plan et lecture rechargés.
  let timer = null;
  const off = store.subscribe(() => {
    clearTimeout(timer);
    timer = setTimeout(() => { ["budget", "plan", "reading", "ledger", "characters"].forEach((k) => cache.delete(k)); refresh(); }, 400);
  });
  return () => { alive = false; off(); clearTimeout(timer); };
}
