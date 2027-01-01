/* Routeur par fragment (#/…). Chaque page est un module app/static/v4/pages/<nom>.js qui exporte
   render(root, params, ctx) — et facultativement update(params, ctx) pour un changement de
   paramètres sans réaffichage complet (ex. ouvrir le panneau d'un tome dans la page série).
   render peut renvoyer une fonction de nettoyage, appelée en quittant la page.

   Défilement : Retour/Suivant du navigateur → position restaurée ; clic sur un lien → haut de page. */

import { cancelRestore, restoreScroll, saveScroll } from "./state.js";

/** Table des routes : motif → page + section de navigation (barre/rail) + titre par défaut. */
export const ROUTES = [
  { pattern: /^\/$/, page: "accueil", nav: "accueil", title: "Accueil" },
  { pattern: /^\/personnage(?:\/([\w-]+))?$/, page: "personnage", nav: "personnage", title: "Personnage", keys: ["tab"] },
  { pattern: /^\/collection(?:\/([\w-]+))?$/, page: "collection", nav: "collection", title: "Collection", keys: ["tab"] },
  { pattern: /^\/lecture(?:\/([\w-]+))?$/, page: "lecture", nav: "lecture", title: "Lecture", keys: ["tab"] },
  { pattern: /^\/serie\/([^/]+)\/tome\/([^/]+)$/, page: "serie", nav: "collection", title: "Série", keys: ["id", "volumeId"] },
  { pattern: /^\/serie\/([^/]+)(?:\/([\w-]+))?$/, page: "serie", nav: "collection", title: "Série", keys: ["id", "tab"] },
  { pattern: /^\/createur\/([^/]+)$/, page: "createur", nav: "collection", title: "Créateur", keys: ["key"] },
  { pattern: /^\/histoire$/, page: "histoire", nav: "parametres", title: "L'histoire" }, // page cachée (pages/histoire.js)
  { pattern: /^\/decouverte\/(\d+)$/, page: "decouverte", nav: "collection", title: "Découverte", keys: ["id"] },
  { pattern: /^\/achats(?:\/([\w-]+))?$/, page: "achats", nav: "achats", title: "Achats", keys: ["tab"] },
  { pattern: /^\/stats(?:\/([\w-]+))?$/, page: "stats", nav: "stats", title: "Statistiques", keys: ["section"] },
  { pattern: /^\/parametres(?:\/([\w-]+))?$/, page: "parametres", nav: "parametres", title: "Paramètres", keys: ["section"] },
  { pattern: /^\/profil$/, page: "profil", nav: "profil", title: "Profil" },
  { pattern: /^\/magasin$/, page: "magasin", nav: "ajout", title: "Mode magasin" },
  { pattern: /^\/ajout$/, page: "ajout", nav: "ajout", title: "Ajouter" },
];

/** Adresses déplacées : les anciens liens et favoris mènent au nouvel écran, sans entrée d'historique en plus. */
const MOVED = new Map([["/lecture/parcours", "/personnage/parcours"]]);

const routerState = { current: null, cleanup: null, module: null, fresh: false, token: 0, root: null, listeners: new Set() };

/** Analyse un fragment (« #/serie/12?ed=3 ») → { path, query, route, params } ou null. */
export function resolve(hash = location.hash) {
  const raw = hash.replace(/^#/, "") || "/";
  const separator = raw.indexOf("?");
  const path = separator < 0 ? raw : raw.slice(0, separator);
  const search = separator < 0 ? "" : raw.slice(separator + 1);
  const query = Object.fromEntries(new URLSearchParams(search));
  for (const route of ROUTES) {
    const m = path.match(route.pattern);
    if (!m) continue;
    const params = { query };
    try {
      (route.keys || []).forEach((k, i) => { if (m[i + 1] !== undefined) params[k] = decodeURIComponent(m[i + 1]); });
    } catch { continue; }
    return { path, search, query, route, params, key: raw };
  }
  return { path, search, query, route: null, params: { query }, key: raw };
}

/** Construit un fragment : href("/serie", id, "tome", vid) → « #/serie/<id>/tome/<vid> ». */
export function href(...parts) {
  let query = null;
  if (parts.length && typeof parts[parts.length - 1] === "object") query = parts.pop();
  const path = parts.map((p, i) => (i === 0 ? String(p) : encodeURIComponent(p))).join("/").replace(/\/{2,}/g, "/");
  const qs = query ? new URLSearchParams(Object.entries(query).filter(([, v]) => v !== undefined && v !== null && v !== "")).toString() : "";
  return `#${path.startsWith("/") ? path : `/${path}`}${qs ? `?${qs}` : ""}`;
}

// ------------------------------------------------------------------ fenêtres et bouton Retour
/* Une fenêtre ouverte (ui.js) pose une entrée d'historique à la même adresse : Retour tombe dessus et ferme la fenêtre
   au lieu de changer de page, y compris dans l'application Android (web.goBack()). `align` accorde l'historique avec les
   fenêtres ouvertes : l'entrée est retirée après une fermeture normale. history.state = { window: rang, page: repère } ;
   le repère, commun à la page et à ses fenêtres, distingue Retour d'un vrai changement de page. */
const windows = []; // { ask() → fermée ?, close() }, la dernière est au-dessus
const trail = { depth: 0, page: null, moving: null, leaving: false, after: null };

/** Fermeture en vue d'un changement de page : la fenêtre n'a pas à naviguer elle-même. */
export const isLeaving = () => trail.leaving;

/** Déclare une fenêtre ouverte. Renvoie la fonction à appeler dès sa fermeture. */
export function trackWindow(entry) {
  windows.push(entry);
  align();
  return () => {
    windows.splice(windows.indexOf(entry), 1);
    setTimeout(align, 0); // une fenêtre peut en ouvrir une autre en se fermant : même entrée réutilisée
  };
}

function align() {
  if (trail.moving) return;
  if (trail.depth > windows.length) {
    // Un déplacement peut être annulé par le navigateur (page en cours de chargement) : ne pas l'attendre sans fin.
    trail.moving = setTimeout(landed, 1000);
    history.go(windows.length - trail.depth);
    return;
  }
  if (!trail.depth && windows.length) {
    trail.page = `${Date.now()}-${Math.random()}`;
    history.replaceState({ ...history.state, window: 0, page: trail.page }, "");
  }
  while (trail.depth < windows.length) history.pushState({ window: ++trail.depth, page: trail.page }, "");
  if (!windows.length && trail.after) {
    const go = trail.after;
    trail.after = null;
    go();
  }
}

function landed() {
  clearTimeout(trail.moving);
  trail.moving = null;
  trail.depth = history.state?.window || 0;
  align();
}

function onPop() {
  const { window: level = 0, page = null } = history.state || {};
  if (!trail.page || page !== trail.page) { // autre page : ses fenêtres ne survivent pas (adresse saisie, saut dans l'historique)
    trail.page = page;
    trail.leaving = true;
    [...windows].reverse().forEach((w) => w.close());
    trail.leaving = false;
    clearTimeout(trail.moving);
    trail.moving = null;
    trail.depth = level;
    setTimeout(align, 0);
    return;
  }
  // Filtres changés fenêtre ouverte (setQuery) : l'adresse de la page suit.
  const key = `#${routerState.current?.key || "/"}`;
  if (location.hash !== key) history.replaceState(history.state, "", key);
  if (trail.moving) { landed(); return; }
  const back = level < trail.depth;
  trail.depth = level;
  if (back && windows.length > level) windows[windows.length - 1].ask().then(align);
  else align();
}

/** Ferme les fenêtres (en demandant pour une saisie en cours), libère l'historique, puis exécute `go`. Faux si l'une d'elles reste ouverte. */
async function leave(go) {
  trail.leaving = true;
  try {
    while (windows.length) if (!await windows[windows.length - 1].ask()) return false;
  } finally { trail.leaving = false; }
  trail.after?.dropped?.(); // remplacée par une demande plus récente
  trail.after = go;
  align();
  return true;
}
/** Ferme les fenêtres avant un changement de collection. Faux si une saisie en cours est gardée ; `force` : sans demander. */
export function closeWindows({ force = false } = {}) {
  if (force) {
    trail.leaving = true;
    [...windows].reverse().forEach((w) => w.close());
    trail.leaving = false;
  }
  return new Promise((resolve) => {
    const go = Object.assign(() => resolve(true), { dropped: () => resolve(false) });
    leave(go).then((left) => { if (!left) resolve(false); });
  });
}
const covered = () => windows.length > 0 || trail.depth > 0 || Boolean(trail.moving);

/** Page précédente, depuis une fenêtre qui se ferme. */
export const goBack = () => { leave(() => history.back()); };

/** Navigue. `replace` = sans nouvelle entrée d'historique ; `fresh:false` = restaurer le défilement. */
export function navigate(target, { replace = false, fresh = true } = {}) {
  if (covered()) { leave(() => navigate(target, { replace, fresh })); return; }
  const hashValue = target.startsWith("#") ? target : `#${target}`;
  routerState.fresh = fresh;
  if (replace) {
    history.replaceState(history.state, "", hashValue);
    onChange();
  } else if (location.hash === hashValue) {
    onChange();
  } else {
    location.hash = hashValue;
  }
}

/** Met à jour la requête de la route courante sans recharger la page ni empiler l'historique. */
export function setQuery(patch) {
  const current = resolve();
  const query = { ...current.query, ...patch };
  const qs = new URLSearchParams(Object.entries(query).filter(([, v]) => v !== undefined && v !== null && v !== "")).toString();
  history.replaceState(history.state, "", `#${current.path}${qs ? `?${qs}` : ""}`);
  if (routerState.current) routerState.current = { ...resolve(), page: routerState.current.page };
}

/** Route courante. */
export const current = () => routerState.current;

/** Être prévenu de chaque changement de route (navigation, titre de l'onglet…). */
export function onRoute(fn) { routerState.listeners.add(fn); return () => routerState.listeners.delete(fn); }

function setTitle(title) { document.title = title ? `${title} · ManaKura` : "ManaKura"; }

async function renderNotFound(root) {
  const { EmptyState, PageHead } = await import("./ui.js");
  root.replaceChildren(PageHead({ title: "Page introuvable" }), EmptyState({ icon: "search", text: "Cette adresse ne correspond à aucune page de ManaKura.", action: { label: "Retour à l'accueil", href: "#/" } }));
}

/** Ancre interne (« Aller au contenu » → #view) : focus sur l'élément, sans changer de page. */
function followAnchor() {
  const id = location.hash.slice(1);
  if (!id || id.startsWith("/")) return false;
  history.replaceState(history.state, "", `#${routerState.current?.key || "/"}`);
  document.getElementById(id)?.focus();
  return Boolean(routerState.current);
}

/** Page affichée à la place de celle de l'adresse (vue d'ensemble) : `fn(route)` renvoie un nom de module, ou null. */
export function setGate(fn) { routerState.gate = fn; }
const pageOf = (next) => routerState.gate?.(next) || next.route?.page;

function dropPage() {
  if (typeof routerState.cleanup === "function") { try { routerState.cleanup(); } catch (error) { console.error(error); } }
  routerState.cleanup = null;
  routerState.module = null;
}

/** Redessine la page courante après `change()` (autre collection). La page est vidée avant : rien d'ancien ne reste à l'écran.
    `change` peut renvoyer une autre adresse : { target, push }. Le focus reste où il est. */
export async function redraw(change) {
  if (!routerState.root || !routerState.current) { change(); return; }
  dropPage();
  routerState.token += 1;
  routerState.root.replaceChildren();
  const { target, push } = change() || {};
  if (target && push) history.pushState(null, "", `#${target}`);
  else if (target) history.replaceState(history.state, "", `#${target}`);
  window.scrollTo(0, 0);
  await onChange({ again: true });
}

async function onChange({ again = false } = {}) {
  if (followAnchor()) return;
  const moved = MOVED.get(resolve().path);
  if (moved) history.replaceState(history.state, "", `#${moved}`);
  const next = resolve();
  next.page = pageOf(next);
  const previous = routerState.current;
  const fresh = routerState.fresh;
  routerState.fresh = false;
  if (previous && previous.key === next.key && !fresh && !again) return;
  if (previous && !again) saveScroll(previous.key);
  cancelRestore();
  routerState.current = next;
  const token = ++routerState.token;
  const root = routerState.root;
  routerState.listeners.forEach((fn) => fn(next, previous));

  // Même page, paramètres différents : la page peut se mettre à jour sans tout redessiner.
  if (previous && next.route && previous.page === next.page && routerState.module?.update) {
    const handled = await routerState.module.update(next.params, context(next));
    if (handled !== false) return;
  }

  dropPage();
  root.setAttribute("aria-busy", "true");
  setTitle(next.route?.title);
  try {
    if (!next.route) { await renderNotFound(root); return; }
    const module = await import(`../pages/${next.page}.js`);
    if (token !== routerState.token) return; // navigation plus récente entre-temps
    routerState.module = module;
    root.replaceChildren();
    root.dataset.page = next.page;
    const cleanup = await module.render(root, next.params, context(next));
    if (token !== routerState.token) { if (typeof cleanup === "function") cleanup(); return; }
    routerState.cleanup = cleanup;
  } catch (error) {
    console.error(error);
    if (token !== routerState.token) return;
    const { ErrorState } = await import("./ui.js");
    root.replaceChildren(ErrorState({ message: `Impossible d'afficher cette page : ${error.message}`, onRetry: () => navigate(next.key, { replace: true }) }));
  } finally {
    if (token === routerState.token) {
      root.removeAttribute("aria-busy");
      if (again) {
        // autre collection, même page : le focus reste sur le sélecteur
      } else if (fresh || !previous) {
        window.scrollTo(0, 0);
        if (previous) root.focus({ preventScroll: true });
      } else {
        restoreScroll(next.key);
      }
    }
  }
}

function context(route) {
  return { route, setTitle, navigate, href, setQuery };
}

/** Démarre le routeur dans l'élément `root` (le <main>). */
export function start(root) {
  routerState.root = root;
  if ("scrollRestoration" in history) history.scrollRestoration = "manual";
  // Un clic sur un lien interne = nouvelle destination (haut de page) ; Retour = restauration.
  document.addEventListener("click", (event) => {
    const a = event.target.closest?.("a[href^='#/']");
    if (!a || event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    if (covered()) {
      event.preventDefault();
      if (a.hash === location.hash) leave(null); else navigate(a.hash);
    } else if (a.hash !== location.hash) routerState.fresh = true;
  });
  window.addEventListener("popstate", onPop); // avant hashchange
  window.addEventListener("hashchange", () => onChange());
  window.addEventListener("pagehide", () => routerState.current && saveScroll(routerState.current.key));
  // Page rechargée fenêtre ouverte : son entrée reste dans l'historique, sans la fenêtre.
  trail.page = history.state?.page || null;
  trail.depth = history.state?.window || 0;
  onChange();
  align();
}
