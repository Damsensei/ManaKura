/* ManaKura 4.0 — démarrage : hors ligne, coquille (navigation, recherche globale, menu ＋),
   chargement des données puis routeur. Les pages vivent dans ./pages/<nom>.js. */

import { followTheme, isApp } from "./core/android.js";
import { get, onScope } from "./core/api.js";
import * as offline from "./core/offline.js";
import { watchErrors } from "./core/diagnostics.js";
import * as store from "./core/store.js";
import { href, navigate, onRoute, start } from "./core/router.js";
import { buildSidebar } from "./core/nav.js";
import { currentClass, onClass } from "./core/class-tag.js";
import { currentCollection, hasSeveral, isArchive, isReadOnly, isTogether, loadCollections, onCollections, wantsTogether } from "./core/collections.js";
import { globalSearch, parse, unknownFieldsMessage } from "./core/search.js";
import { pageScope, setSuggesting } from "./core/page-search.js";
import { logOut } from "./core/session.js";
import { CollectionRow, CollectionSwitch, Cover, ErrorState, Menu, Skeleton, closeMenu, h, icon, toast } from "./core/ui.js";
import { num, date } from "./core/format.js";
import { activeConnectors, mangacollecSearchUrl } from "./pages/serie-actions.js";
import { serverNotices } from "./pages/maj.js";

watchErrors(); // erreurs JS récentes, jointes aux rapports de bug si l'utilisateur le souhaite
offline.init({ notify: (message) => toast(message) });
followTheme();

// ------------------------------------------------------------------ navigation : élément actif
const navItems = [...document.querySelectorAll("[data-nav]")];
onRoute((route) => {
  const section = route.route?.nav;
  for (const el of navItems) {
    if (el.tagName === "A") {
      if (el.dataset.nav === section) el.setAttribute("aria-current", "page");
      else el.removeAttribute("aria-current");
    }
  }
  const settings = document.getElementById("settings-link");
  if (section === "parametres") settings.setAttribute("aria-current", "page"); else settings.removeAttribute("aria-current");
  closeResults();
  closeMenu(); // menu ＋ (ou ⋯) resté ouvert après un Retour navigateur ou un changement de fragment
});

// ------------------------------------------------------------------ collection affichée
// Sous l'en-tête, à toutes les tailles : le nom affiché et les autres à un geste.
const collectionRow = CollectionRow();
document.getElementById("view").before(collectionRow);
window.addEventListener("mt4:acces-perdu", (e) => toast(`Vous n'avez plus accès à « ${e.detail.name} ». Voici « ${e.detail.next} ».`, { duration: 9000 }));
// Un seul des deux est visible : barre latérale sur grand écran, en-tête sinon (css/base.css).
document.querySelector(".app-header .header-actions")?.prepend(CollectionSwitch());
document.querySelector(".nav-add-wrap")?.before(CollectionSwitch());

// Profil : qui je suis, thème et sortie, à portée de main. Même menu à toutes les tailles et dans l'application Android.
const THEMES = [["auto", "Automatique"], ["light", "Clair"], ["dark", "Sombre"]];
const themeMenu = () => Menu(profileButton, THEMES.map(([mode, label]) => {
  const current = window.Theme?.get?.() === mode;
  return { label, hint: mode === "auto" ? "Suit le réglage de l'appareil" : null, icon: current ? "check" : "palette", current, onClick: () => window.Theme?.set?.(mode) };
}));
const profileButton = h("button", { class: "btn btn--ghost btn--icon", id: "profile-btn", type: "button", "aria-haspopup": "menu", "aria-expanded": "false", title: isApp ? "Profils" : "Mon profil",
  on: { click: () => {
    if (profileButton.getAttribute("aria-expanded") === "true") return;
    Menu(profileButton, [
      { label: isApp ? "Profils" : "Mon profil", hint: [store.status()?.me?.username, currentClass()].filter(Boolean).join(" · "), icon: "user", href: "#/parametres/profil" },
      { label: "Gérer les collections", hint: isTogether() ? "Toutes les collections" : currentCollection()?.name, icon: "books", href: "#/parametres/collections" },
      { label: "Thème", hint: THEMES.find(([mode]) => mode === window.Theme?.get?.())?.[1], icon: "palette", onClick: themeMenu },
      ...(isApp ? [] : ["sep", { label: "Se déconnecter", icon: "logout", onClick: () => logOut() }]),
    ]);
  } } }, icon("user"), h("span", { class: "sr-only", text: isApp ? "Profils" : "Mon profil" }));
document.getElementById("settings-link").before(profileButton);
// Une seule collection : pas de rangée pour porter la classe. Sur petit écran, elle se lit dans le menu du profil.
const classBadge = h("a", { class: "chip class-badge", href: "#/parametres/profil", title: "Classe de votre collection", hidden: true });
profileButton.before(classBadge);
const drawBadge = () => { classBadge.hidden = !currentClass() || hasSeveral(); classBadge.textContent = currentClass() || ""; };
onClass(drawBadge);
onCollections(drawBadge);

// Lecture seule : les actions d'écriture disparaissent partout (css/base.css) et un bandeau dit pourquoi, une seule fois.
const readonlyBanner = h("p", { class: "readonly-banner", role: "status", hidden: true });
document.getElementById("view").before(readonlyBanner);
onCollections(() => {
  const all = isTogether();
  const here = all ? null : currentCollection();
  const archived = Boolean(here?.archived_at);
  const root = document.documentElement.classList;
  root.toggle("is-readonly", isReadOnly(here));
  root.toggle("is-archived", isArchive(here));
  root.toggle("is-together", all);
  readonlyBanner.hidden = !isReadOnly(here);
  if (readonlyBanner.hidden) return;
  const text = archived ? "Collection archivée : lecture seule. Restaurez-la pour la modifier." : "Lecture seule : collection partagée avec vous.";
  if (readonlyBanner.dataset.text === text) return; // rien à relire à un lecteur d'écran
  readonlyBanner.dataset.text = text;
  readonlyBanner.replaceChildren(icon("info"), h("span", { text }));
});

// ------------------------------------------------------------------ menu ＋
const addBtn = document.getElementById("add-btn");
addBtn.addEventListener("click", () => {
  if (addBtn.getAttribute("aria-expanded") === "true") return;
  Menu(addBtn, [
    { label: "Ajouter une série", hint: "Chercher un titre ou créer la vôtre", icon: "plus", href: "#/ajout" },
    { label: "Scanner un code-barres", hint: "Ajouter un tome par son ISBN", icon: "scan", href: href("/magasin", { scan: 1 }) },
    { label: "Mode magasin", hint: "« Je l'ai déjà ? » et budget en librairie", icon: "store", href: "#/magasin" },
    "sep",
    { write: true, label: "Importer un fichier", hint: "CSV, Excel ou liste d'ISBN", icon: "upload", href: "#/parametres/transfert" },
  ]);
});

// ------------------------------------------------------------------ recherche globale
const input = document.getElementById("global-search");
const panel = document.getElementById("search-results");
let searchTimer = null;
let activeIndex = -1;
let catalogRequest = null;
let shownQuery = "";
let everywhere = false; // sur une page qui filtre sa liste : suggestions générales demandées

const suggesting = () => everywhere || !pageScope();
function closeResults() {
  clearTimeout(searchTimer);
  catalogRequest?.abort();
  shownQuery = "";
  panel.hidden = true;
  everywhere = false;
  setSuggesting(!pageScope());
  if (!pageScope()) input.setAttribute("aria-expanded", "false");
  input.removeAttribute("aria-activedescendant");
  activeIndex = -1;
}
function options() { return [...panel.querySelectorAll("[role=option]")]; }
function setActive(i) {
  const list = options();
  if (!list.length) return;
  activeIndex = (i + list.length) % list.length;
  list.forEach((el, n) => el.setAttribute("aria-selected", String(n === activeIndex)));
  input.setAttribute("aria-activedescendant", list[activeIndex].id);
  list[activeIndex].scrollIntoView({ block: "nearest" });
}

let optionSeq = 0;
function option(target, { cover, title, sub, isbnIcon, external = false }) {
  return h("a", { class: "search-item", href: target, role: "option", id: `sr-${++optionSeq}`, "aria-selected": "false",
    ...(external ? { target: "_blank", rel: "noopener noreferrer", dataset: { external: "" } } : {}),
    on: { click: () => { input.value = ""; closeResults(); } } },
    isbnIcon ? h("span", { class: "btn btn--icon", "aria-hidden": "true" }, icon(isbnIcon)) : Cover({ src: cover, title, loading: "eager" }),
    h("span", { class: "search-item-text" }, h("span", { class: "truncate", text: title }), sub ? h("small", { text: sub }) : null));
}

/** Groupe de résultats : titre + options ; masqué tant qu'il est vide. */
function group(title, kind) {
  const el = h("div", { class: "search-group", dataset: { group: kind }, hidden: true }, h("div", { class: "search-group-title", text: title }));
  return {
    el,
    add(...nodes) { el.append(...nodes.filter(Boolean)); el.hidden = false; },
    note(text, ...links) {
      el.querySelector(".search-note")?.remove();
      el.append(h("div", { class: "search-note muted" }, h("p", { text }), ...links));
      el.hidden = false;
    },
    clearNote() { el.querySelector(".search-note")?.remove(); el.hidden = !el.querySelector("[role=option]"); },
  };
}

const stillShown = (query, controller) => !controller.signal.aborted && input.value.trim().slice(0, 200) === query;
const knownSub = (s) => [s.following ? "Suivie · aucun tome possédé" : s.removed ? "Retirée · non possédée" : "Connue · non suivie", s.publisher].filter(Boolean).join(" · ");

function renderResults() {
  catalogRequest?.abort();
  const query = input.value.trim().slice(0, 200);
  shownQuery = query;
  if (!query || !store.data() || isTogether()) { /* vue d'ensemble : Entrée cherche dans toutes les collections */ closeResults(); return; }
  const controller = new AbortController();
  catalogRequest = controller;
  const res = globalSearch(query, { limit: 7 });
  // « Boruto tome 4 » : numéro de tome décodé ; seules les recherches locales l'utilisent,
  // les recherches en ligne et la création reçoivent le titre seul.
  const decoded = res.parsed.volume != null;
  const title = res.parsed.free;
  // Collection = possession : une série suivie sans tome possédé n'est pas « dans ma collection ».
  const mine = group("Dans ma collection", "collection");
  const known = group("Suivies ou connues, non possédées", "connues");
  const online = group("Trouvées en ligne", "en-ligne");
  const people = group("Créateurs", "createurs");
  const unowned = group("Pas dans votre collection", "isbn");
  const footer = h("a", { class: "search-footer", href: href("/ajout", { q: title }), on: { click: closeResults } }, "Voir tous les résultats et créer une série");
  const empty = h("p", { class: "search-footer muted search-empty", text: "Aucun résultat dans votre collection." });
  const unknownMsg = unknownFieldsMessage(res.parsed);
  const decodedMsg = decoded ? `Tome ${res.parsed.volume} de « ${title} »` : null;
  panel.replaceChildren(unknownMsg ? h("p", { class: "search-note", role: "note", text: unknownMsg }) : "",
    decodedMsg ? h("p", { class: "search-note", role: "note", text: decodedMsg }) : "", mine.el, known.el, people.el, online.el, unowned.el, empty, footer);
  if (!title) footer.remove(); // des filtres seuls : rien à chercher ailleurs ni à créer
  const refreshEmpty = () => { empty.hidden = !mine.el.hidden || !known.el.hidden || !people.el.hidden || !online.el.hidden || !unowned.el.hidden; };

  if (res.isbn) {
    footer.remove();
    if (res.volume) {
      const s = store.seriesOfVolume(res.volume);
      const st = store.volumeState(res.volume);
      (st.owned ? mine : known).add(option(href("/serie", s?.id || "", "tome", res.volume.id), { cover: res.volume.image, title: `${res.volume.series} — tome ${res.volume.number}`, sub: `ISBN · ${store.STATE_LABELS[st.state]} · ${res.volume.edition}` }));
    } else {
      unowned.add(option(href("/magasin", { isbn: res.isbn }), { isbnIcon: "store", title: `Chercher ${res.isbn}`, sub: "Mode magasin" }));
      searchIsbn(res.isbn, query, controller, { known, online, refreshEmpty });
    }
    refreshEmpty();
    showPanel();
    return;
  }

  for (const s of res.series) {
    const sub = s.owned > 0 ? `${num(s.owned)}/${num(s.total)} possédés · ${s.publishers.join(", ")}` : `Suivie · aucun tome possédé · ${s.publishers.join(", ")}`;
    (s.owned > 0 ? mine : known).add(option(href("/serie", s.id), { cover: s.cover, title: s.title, sub }));
  }
  for (const v of res.volumes) {
    const s = store.seriesOfVolume(v);
    (store.volumeState(v).owned ? mine : known).add(option(href("/serie", s?.id || "", "tome", v.id), { cover: v.image, title: `${v.series} — tome ${v.number}`, sub: `${store.STATE_LABELS[store.volumeState(v).state]}${v.release_date ? ` · ${date(v.release_date)}` : ""}` }));
  }
  refreshEmpty();
  showPanel();
  if (title.length < 2) return;

  const shown = new Set(res.series.map((s) => s.id));
  get(`/api/catalog/search?q=${encodeURIComponent(title)}`, { signal: controller.signal, noQueue: true }).then(({ local }) => {
    if (!stillShown(query, controller)) return;
    const other = (local || []).filter((s) => !shown.has(s.series_id) && !(s.owned > 0)).slice(0, 7);
    if (!other.length) return;
    known.add(...other.map((s) => option(href("/serie", s.series_id), { title: s.title, sub: knownSub(s) })));
    refreshEmpty();
  }).catch(() => {});

  if (title.length < 3) return;
  get(`/api/createurs/recherche?q=${encodeURIComponent(title)}`, { signal: controller.signal, noQueue: true }).then((found) => {
    if (!stillShown(query, controller) || !found.length) return;
    people.add(...found.slice(0, 5).map((p) => option(href("/createur", p.key), { isbnIcon: "user", title: p.name, sub: [p.followed ? "Suivi" : "Créateur", p.source].join(" · ") })));
    refreshEmpty();
  }).catch(() => {});
  activeConnectors().then((c) => {
    if (!stillShown(query, controller)) return;
    if (!c.online) {
      online.note("Recherche en ligne désactivée : aucun connecteur actif (AniList, MangaCollec).",
        option(href("/parametres", "connecteurs"), { isbnIcon: "plug", title: "Activer un connecteur", sub: "Paramètres › Services connectés" }),
        option(href("/ajout", { q: title, creer: 1 }), { isbnIcon: "plus", title: `Créer « ${title} » à la main`, sub: "La série sera suivie, sans entrer dans la collection" }));
      refreshEmpty();
      return;
    }
    if (c.mangacollec) {
      online.add(option(mangacollecSearchUrl(title), { isbnIcon: "external", title: `Chercher « ${title} » sur MangaCollec`, sub: "Puis coller le lien dans Ajouter › lien MangaCollec", external: true }));
    }
    if (c.anilist) {
      online.note("Recherche sur AniList…");
      setTimeout(() => {
        if (!stillShown(query, controller)) return;
        get(`/api/catalog/anilist?q=${encodeURIComponent(title)}`, { signal: controller.signal, noQueue: true }).then(({ result }) => {
          if (!stillShown(query, controller)) return;
          online.clearNote();
          if (!result) { online.note("Aucun résultat sur AniList."); refreshEmpty(); return; }
          const title = result.title_en || result.title;
          online.add(option(href("/decouverte", result.anilist_id, { q: title }), {
            cover: result.cover, title,
            sub: ["AniList", result.volumes ? `${result.volumes} tomes (JP)` : null, result.match < 0.75 ? "correspondance à vérifier" : null, "non possédée"].filter(Boolean).join(" · "),
          }));
          refreshEmpty();
        }).catch((error) => {
          if (stillShown(query, controller)) { online.clearNote(); online.note(`AniList indisponible : ${error.message}`); refreshEmpty(); }
        });
      }, 350);
    }
    refreshEmpty();
  });
}

/** ISBN absent de la collection : tome connu du catalogue, sinon identification en ligne. */
function searchIsbn(isbn, query, controller, { known, online, refreshEmpty }) {
  get(`/api/isbn/${encodeURIComponent(isbn)}`, { signal: controller.signal, noQueue: true }).then(async (found) => {
    if (!stillShown(query, controller)) return;
    if (found.found) {
      const v = found.volume;
      known.add(option(href("/serie", found.series_id, "tome", v.id), { cover: v.image, title: `${v.series} — tome ${v.number}`, sub: "Connu du catalogue · non possédé" }));
      refreshEmpty();
      return;
    }
    const c = await activeConnectors();
    if (!stillShown(query, controller)) return;
    if (!c.isbn) {
      online.note("Identification en ligne désactivée (Open Library, Google Books).",
        option(href("/parametres", "connecteurs"), { isbnIcon: "plug", title: "Activer un connecteur", sub: "Paramètres › Services connectés" }),
        option(href("/ajout", { creer: 1 }), { isbnIcon: "plus", title: "Créer la série à la main", sub: "Suivie, sans entrer dans la collection" }));
      refreshEmpty();
      return;
    }
    online.note("Identification en ligne…");
    const { result } = await get(`/api/isbn/${encodeURIComponent(isbn)}/identify`, { signal: controller.signal, noQueue: true });
    if (!stillShown(query, controller)) return;
    online.clearNote();
    if (!result) { online.note("ISBN introuvable en ligne."); refreshEmpty(); return; }
    online.add(option(href("/ajout", { q: result.series_guess || result.title }), {
      cover: result.cover, title: result.title || isbn,
      sub: [result.source, result.publisher, result.number ? `tome ${result.number}` : null, "suivre ou acheter"].filter(Boolean).join(" · "),
    }));
    refreshEmpty();
  }).catch(() => {});
}

function showPanel() {
  panel.hidden = false;
  input.setAttribute("aria-expanded", "true");
  activeIndex = -1;
}

input.addEventListener("input", () => {
  pageScope()?.onInput(input.value);
  if (!suggesting()) return;
  clearTimeout(searchTimer);
  searchTimer = setTimeout(renderResults, 80);
});
input.addEventListener("focus", () => { if (suggesting() && input.value.trim()) renderResults(); });
window.addEventListener("mt4:search-everywhere", () => {
  everywhere = true;
  setSuggesting(true);
  input.focus({ preventScroll: true });
  renderResults();
});
input.addEventListener("keydown", (e) => {
  if (!suggesting()) {
    const scope = pageScope();
    if (e.key === "Escape" && input.value) { e.preventDefault(); input.value = ""; scope.onInput(""); }
    else if (e.key === "Enter") { e.preventDefault(); if (scope.onSubmit) scope.onSubmit(input.value); else input.blur(); }
    return;
  }
  if (e.key === "ArrowDown") { e.preventDefault(); if (panel.hidden) renderResults(); setActive(activeIndex + 1); }
  else if (e.key === "ArrowUp") { e.preventDefault(); setActive(activeIndex - 1); }
  else if (e.key === "Escape") { if (pageScope()) e.preventDefault(); closeResults(); }
  else if (e.key === "Enter") {
    e.preventDefault();
    clearTimeout(searchTimer);
    if (isTogether()) { navigate(href("/collection", { q: input.value.trim().slice(0, 200) })); return; }
    if (shownQuery !== input.value.trim().slice(0, 200)) renderResults();
    const list = options();
    const target = list[activeIndex] || list[0];
    if (target && target.dataset.external !== undefined) target.click();
    else if (target) { navigate(target.getAttribute("href")); input.value = ""; closeResults(); input.blur(); }
    else {
      const title = parse(input.value.trim().slice(0, 200)).free;
      if (title) { navigate(href("/ajout", { q: title })); closeResults(); }
    }
  }
});
document.addEventListener("pointerdown", (e) => { if (!e.target.closest(".global-search")) closeResults(); });
document.addEventListener("keydown", (e) => {
  if (e.key === "/" && !e.target.closest("input, textarea, select, [contenteditable]")) { e.preventDefault(); input.focus(); }
});

// ------------------------------------------------------------------ report ⇄ (options avancées seulement)
// Compteur discret en en-tête des changements à reporter vers d'autres outils (GET /api/outbox) ;
// la liste et « Fait » vivent dans Paramètres › Avancé. Masqué hors mode avancé.
const expertMode = () => { try { return localStorage.getItem("mt4:expert") === "1"; } catch { return false; } };
const outboxLink = h("a", { class: "btn btn--ghost btn--small", id: "outbox-link", href: "#/parametres/avance", hidden: true });
document.querySelector(".header-actions")?.prepend(outboxLink);
let outboxTimer = null;
async function refreshOutbox() {
  if (!expertMode() || store.isOffline() || isTogether()) { outboxLink.hidden = true; return; }
  const items = await get("/api/outbox", { noQueue: true }).catch(() => null);
  if (!items) return;
  const n = items.length;
  outboxLink.hidden = n === 0;
  outboxLink.replaceChildren(h("span", { "aria-hidden": "true", text: `⇄ ${num(n)}` }), h("span", { class: "sr-only", text: `${n} changement${n > 1 ? "s" : ""} à reporter` }));
  outboxLink.title = `${n} changement${n > 1 ? "s" : ""} à reporter dans vos autres outils`;
}
const scheduleOutbox = (delay = 1500) => { clearTimeout(outboxTimer); outboxTimer = setTimeout(refreshOutbox, delay); };
window.addEventListener("mt4:outbox", () => scheduleOutbox(0));
onScope(() => { outboxLink.hidden = true; scheduleOutbox(300); });
onRoute(() => scheduleOutbox(300)); // l'interrupteur « Avancé » change d'une page à l'autre

// ------------------------------------------------------------------ synchronisation en direct
// Lancée depuis Paramètres (événement mt4:sync) : suivi de /api/status jusqu'à la fin, puis toast et rechargement.
let syncWatch = null;
async function watchSync() {
  if (syncWatch) return;
  syncWatch = setInterval(async () => {
    const status = await store.loadStatus({ force: true }).catch(() => null);
    const sync = status?.sync;
    if (!sync || sync.running) return;
    clearInterval(syncWatch);
    syncWatch = null;
    if (sync.error) toast(status.source_changed ? sync.error : `Synchronisation interrompue : ${sync.error}`, { tone: "error" });
    else {
      toast("Synchronisation terminée.", { tone: "success" });
      store.load({ force: true }).catch(() => {});
    }
  }, 3000);
}
window.addEventListener("mt4:sync", watchSync);
// La synchronisation de l'ancienne collection continue sur le serveur ; on ne suit que celle de la collection affichée.
onScope(() => {
  clearInterval(syncWatch);
  syncWatch = null;
  setTimeout(() => { if (store.status()?.sync?.running) watchSync(); }, 0);
});

// ------------------------------------------------------------------ application Android : échange avec le serveur
// Le moteur échange seul ; ici, on affiche ce qui est arrivé et on signale les écarts à trancher.
if (isApp) {
  window.addEventListener("mt4:lien", (e) => { e.preventDefault(); navigate("/parametres/synchro"); });
  window.addEventListener("mt4:maj", (e) => { e.preventDefault(); navigate("/parametres/mises-a-jour"); });
  let revision = null;
  let told = 0;
  onScope(() => { revision = null; });
  const follow = async () => {
    const link = document.visibilityState === "visible" ? await get("/api/liaison").catch(() => null) : null;
    if (!link?.linked) return;
    if (revision !== null && link.revision !== revision) store.revalidate({ delay: 0 });
    revision = link.revision;
    const late = link.outdated === "application";
    const waiting = late ? -2 : link.blocked ? -1 : link.conflicts;
    if (waiting && waiting !== told && !location.hash.startsWith("#/parametres/synchro")) {
      toast(late ? "Synchronisation en attente : mettez l'application à jour. Vos modifications restent sur ce téléphone." : link.blocked ? "Synchronisation en pause : une confirmation est nécessaire." : `Synchronisation : ${link.conflicts} écart(s) à trancher.`,
        { action: { label: "Voir", onClick: () => navigate(late ? "/parametres/mises-a-jour" : "/parametres/synchro") } });
    }
    told = waiting;
  };
  follow();
  setInterval(follow, 15000);
}

// ------------------------------------------------------------------ mode ordinateur : barre latérale complète
// Rubriques et sous-écrans (core/nav.js), visible seulement en mode ordinateur (CSS). Les fiches
// (série, tome) s'ouvrent en pleine page : pas de panneau latéral (retour utilisateur du 26/12).
const updateSidebar = buildSidebar(document.querySelector(".app-nav"));
onRoute((route) => updateSidebar(route));

// ------------------------------------------------------------------ démarrage
const view = document.getElementById("view");

let rescue = null; // démarrage en échec : ce qui le relance
async function boot() {
  rescue?.();
  rescue = null;
  view.replaceChildren(Skeleton({ kind: "cards", count: 12 }));
  const listed = loadCollections(); // avec les données : les droits sont connus dès le premier écran
  try {
    await store.load();
    if (wantsTogether()) await listed;
  } catch (error) {
    view.replaceChildren(ErrorState({ title: "Impossible de charger votre collection", message: error.message, onRetry: boot }));
    rescue = store.subscribe(() => boot(), "data"); // une autre collection choisie dans la rangée : démarrer avec elle
    return;
  }
  store.loadStatus().then((s) => { if (s?.sync?.running) watchSync(); }).catch(() => {});
  start(view);
  store.subscribe(() => scheduleOutbox(), "data");
  announceUpdate();
}

/** Nouvelle version publiée sur GitHub (connecteur « github » actif) : un seul message par version. L'application, elle, l'annonce sur l'accueil (pages/maj.js). */
async function announceUpdate() {
  const SEEN = "mt4:maj-annoncee";
  try {
    if (isApp || !serverNotices.on()) return;
    const state = await get("/api/system/update", { noQueue: true });
    const version = state?.latest?.version;
    if (!state?.update_available || !version || localStorage.getItem(SEEN) === version) return;
    localStorage.setItem(SEEN, version);
    toast(`Nouvelle version de ManaKura disponible : ${version}.`, { tone: "info", duration: 10000,
      action: { label: "Voir", onClick: () => navigate("/parametres/mises-a-jour"), anywhere: true } });
  } catch { /* hors ligne, serveur ancien : rien à annoncer */ }
}
boot();
