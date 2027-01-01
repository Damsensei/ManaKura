/* Store : données de la collection en mémoire, indexées, partagées par toutes les pages.
   - charge /api/data (+ /api/todos) une fois, puis revalide en arrière-plan (ETag si le serveur
     le fournit, au retour sur l'onglet, après chaque écriture) ;
   - mise à jour locale immédiate (mutate) puis confirmation serveur, retour arrière si refus ;
   - abonnements par sujet : "data", "todos", "status".
   Les champs à venir du backend (order_status, ledger, lists, preferences) sont lus s'ils existent,
   jamais exigés. */

import { collectionId, enterScope, get, hold, request, scopeId, setCollection } from "./api.js";
import * as offline from "./offline.js";
import { applyWrite } from "./local-writes.js";

const listeners = new Map(); // sujet → Set(fn)
const state = {
  data: null, todos: [], status: null, etag: null,
  loading: null, loadedAt: 0, error: null, offline: false, snapshotAt: null,
  idx: emptyIndex(),
};

function emptyIndex() {
  return { editions: new Map(), volumes: new Map(), byEdition: new Map(), series: new Map(), isbn: new Map(), todosByRef: new Map() };
}

// ------------------------------------------------------------------ abonnements
/** S'abonner à un sujet ("data" par défaut). Renvoie la fonction de désabonnement. */
export function subscribe(fn, topic = "data") {
  if (!listeners.has(topic)) listeners.set(topic, new Set());
  listeners.get(topic).add(fn);
  return () => listeners.get(topic)?.delete(fn);
}
function emit(topic) {
  for (const fn of listeners.get(topic) || []) {
    try { fn(state); } catch (error) { console.error(error); } // un abonné défaillant ne bloque pas les autres
  }
}

// ------------------------------------------------------------------ états de tome (convention unique)
/**
 * État d'affichage d'un tome : "lu" | "possede" | "manquant" | "commande" | "precommande" | "non-paru"
 * | "autre-edition" (déjà possédé dans une autre édition de même découpage : jamais proposé à l'achat),
 * + loaned (prêté, cumulable), read (lu), owned. `order_status` vient du backend s'il existe,
 * sinon d'une ligne de liste d'achats « commandé » qui vise ce tome.
 */
export function volumeState(v) {
  if (!v) return { state: "non-paru", owned: false, read: false, loaned: false };
  const owned = v.state === "possede";
  const read = Boolean(v.read);
  const loaned = Boolean(v.loaned_to);
  if (owned) return { state: read ? "lu" : "possede", owned, read, loaned };
  let order = v.order_status || null;
  if (!order) {
    const todo = state.idx.todosByRef.get(v.id);
    if (todo?.status === "commande") order = v.state === "manquant" || v.release_known === false || (v.release_date && v.release_date <= state.data?.today) ? "commande" : "precommande";
  }
  if (order === "precommande") return { state: "precommande", owned, read, loaned };
  if (order === "commande") return { state: "commande", owned, read, loaned };
  if (v.state === "manquant") return { state: "manquant", owned, read, loaned };
  if (v.state === "autre_edition") return { state: "autre-edition", owned, read, loaned };
  return { state: "non-paru", owned, read, loaned }; // a_paraitre, date_inconnue, non_suivi
}

export const STATE_LABELS = {
  lu: "Lu", possede: "Possédé · à lire", manquant: "Manquant", commande: "Commandé",
  precommande: "Précommandé", "non-paru": "Non paru", "autre-edition": "Possédé en autre édition", pret: "Prêté",
};

// ------------------------------------------------------------------ index
function buildIndex() {
  const idx = emptyIndex();
  const data = state.data;
  if (!data) { state.idx = idx; return; }
  for (const t of state.todos) {
    if (t.ref_id && (t.status === "a_acheter" || t.status === "commande")) idx.todosByRef.set(t.ref_id, t);
  }
  for (const e of data.editions || []) idx.editions.set(e.id, e);
  for (const v of data.volumes || []) {
    idx.volumes.set(v.id, v);
    if (!idx.byEdition.has(v.edition_id)) idx.byEdition.set(v.edition_id, []);
    idx.byEdition.get(v.edition_id).push(v);
    if (v.isbn) idx.isbn.set(String(v.isbn).replace(/[^0-9Xx]/g, "").toUpperCase(), v);
  }
  for (const list of idx.byEdition.values()) list.sort((a, b) => (a.number ?? 0) - (b.number ?? 0));
  for (const e of data.editions || []) {
    let s = idx.series.get(e.series_id);
    if (!s) {
      s = { id: e.series_id, title: e.series, editions: [], authors: new Set(), kinds: new Set(), publishers: new Set() };
      idx.series.set(e.series_id, s);
    }
    s.editions.push(e);
    (e.authors || []).forEach((a) => s.authors.add(a));
    (e.kinds || []).forEach((k) => s.kinds.add(k));
    if (e.publisher) s.publishers.add(e.publisher);
  }
  for (const s of idx.series.values()) Object.assign(s, summarizeSeries(s));
  state.idx = idx;
}

function summarizeSeries(s) {
  const eds = s.editions.sort((a, b) => (b.following === "suivie") - (a.following === "suivie") || (b.owned || 0) - (a.owned || 0));
  const sum = (k) => eds.reduce((t, e) => t + (Number(e[k]) || 0), 0);
  const next = eds.map((e) => e.next_release).filter(Boolean).sort((a, b) => String(a.release_date || a).localeCompare(String(b.release_date || b)))[0] || null;
  const main = eds[0];
  return {
    authors: [...s.authors], kinds: [...s.kinds], publishers: [...s.publishers],
    main, cover: eds.find((e) => e.cover)?.cover || null,
    owned: sum("owned"), released: sum("released"), total: sum("total"), missing: sum("missing"),
    upcoming: sum("upcoming"), read: sum("read_count"), toRead: sum("to_read"),
    following: eds.some((e) => e.following === "suivie"),
    complete: eds.filter((e) => e.following === "suivie").every((e) => e.complete) && eds.some((e) => e.following === "suivie"),
    missingCost: sum("missing_cost"), valueNew: sum("value_new"), rating: main?.rating ?? null,
    status: main?.status, statusLabel: main?.status_label, type: main?.type, adult: eds.every((e) => e.adult),
    nextRelease: next, lastAcquired: eds.map((e) => e.last_acquired).filter(Boolean).sort().pop() || null,
  };
}

// ------------------------------------------------------------------ lecture
export const data = () => state.data;
export const todos = () => state.todos;
export const status = () => state.status;
export const isOffline = () => state.offline;
export const snapshotAt = () => (state.offline ? state.snapshotAt : null);
export const loadedAt = () => state.loadedAt;
/** Pile à lire connue du serveur : gardée avec la copie hors ligne. */
export function keepReadingQueue(ids) {
  if (!state.data || String(state.data.reading_queue || []) === String(ids)) return;
  state.data.reading_queue = ids;
  offline.saveSnapshot({ data: state.data, todos: state.todos });
}
export const edition = (id) => state.idx.editions.get(id) || null;
export const volume = (id) => state.idx.volumes.get(id) || null;
export const volumesOf = (editionId) => state.idx.byEdition.get(editionId) || [];
export const series = (id) => state.idx.series.get(id) || null;
export const seriesList = () => [...state.idx.series.values()];
export const editions = () => state.data?.editions || [];
export const volumes = () => state.data?.volumes || [];
export const settings = () => state.data?.settings || {};
export const todoFor = (volumeId) => state.idx.todosByRef.get(volumeId) || null;
/** Tome par ISBN (10 ou 13 chiffres, tirets ignorés). */
export function byIsbn(isbn) {
  return state.idx.isbn.get(String(isbn || "").replace(/[^0-9Xx]/g, "").toUpperCase()) || null;
}
/** Série d'un tome. */
export const seriesOfVolume = (v) => (v ? series(edition(v.edition_id)?.series_id) : null);

// ------------------------------------------------------------------ chargement
/* Viewer : le serveur ne lui donne que la vitrine (GET /api/vitrine). Elle prend la place des données de la collection, listes
   vides comprises : un écran qui attend des tomes n'en trouve pas, au lieu d'échouer. */
const viewing = (status) => status?.collection?.role === "lecteur";
/** Viewer ? Attend de savoir quelle collection est ouverte : pour ce qui part dès le démarrage. */
export const isViewing = async () => viewing(await loadStatus().catch(() => null));
const DATA = "/api/data";
const SHOWCASE = "/api/vitrine";
const asShowcase = (body) => ({ ...body, showcase: true, editions: [], volumes: [], settings: {} });

async function fetchData() {
  const showcase = viewing(state.status);
  const headers = state.etag && Boolean(state.data?.showcase) === showcase ? { "If-None-Match": state.etag } : {};
  const from = scopeId();
  const response = await request(showcase ? SHOWCASE : DATA, { headers });
  if (response.status === 304) return null;
  const body = showcase ? asShowcase(await response.json()) : await response.json();
  if (from === scopeId()) state.etag = response.headers.get("ETag");
  return body;
}

/** Charge (une fois) les données ; `force` relance le chargement. */
export function load({ force = false } = {}) {
  if (state.loading) return state.loading;
  if (state.data && !force) return Promise.resolve(state);
  const from = scopeId();
  const current = () => from === scopeId(); // sinon : autre collection ouverte entre-temps, tout ce qui suit est périmé
  const loading = (async () => {
    try {
      // La collection d'abord : tout ce qui suit, et toute écriture de cette page, la nomme.
      if (!state.status) await loadStatus().catch((error) => { if (error.network) throw error; });
      const asked = performance.now();
      const both = () => Promise.all([fetchData(), viewing(state.status) ? [] : get("/api/todos").catch(() => state.todos)]);
      const [fresh, todoList] = await both().catch(async (error) => { // droit changé depuis l'ouverture de la page
        if (error.status !== 403 || !current()) throw error;
        await loadStatus({ force: true });
        return both();
      });
      if (!current()) return state;
      const writes = await offline.localWrites(collectionId(), asked);
      if (!current()) return state;
      if (fresh) state.data = fresh;
      state.todos = Array.isArray(todoList) ? todoList : [];
      writes.forEach((item) => applyWrite(state, item)); // le serveur a pu répondre avant de les recevoir
      state.offline = false;
      state.error = null;
      state.loadedAt = Date.now();
      buildIndex();
      offline.saveSnapshot({ data: state.data, todos: state.todos });
      emit("data"); emit("todos");
    } catch (error) {
      if (!current()) return state;
      const snap = state.data || error.status === 404 ? null : await offline.loadSnapshot().catch(() => null);
      if (!current()) return state;
      if (!snap) { state.error = error; throw error; }
      const writes = await offline.localWrites(collectionId(), Infinity);
      if (!current()) return state;
      state.data = snap.data;
      state.todos = snap.todos || [];
      writes.forEach((item) => applyWrite(state, item));
      state.offline = true;
      state.snapshotAt = snap.at;
      buildIndex();
      emit("data"); emit("todos");
    } finally {
      if (current()) state.loading = null;
    }
    return state;
  })();
  state.loading = loading;
  return loading;
}

/** Lit une autre collection sans toucher à celle affichée ; à remettre à `adopt`. */
export async function fetchCollection(id, header) {
  const headers = { [header]: id };
  const asked = performance.now();
  const status = await get("/api/status", { headers, noQueue: true });
  const showcase = viewing(status);
  const [response, todoList] = await Promise.all([
    request(showcase ? SHOWCASE : DATA, { headers, noQueue: true }), showcase ? [] : get("/api/todos", { headers, noQueue: true })]);
  const body = await response.json();
  const found = { id, status, data: showcase ? asShowcase(body) : body, etag: response.headers.get("ETag"), todos: Array.isArray(todoList) ? todoList : [] };
  (await offline.localWrites(id, asked)).forEach((item) => applyWrite(found, item));
  return found;
}

/** Remplace d'un coup toute la collection en mémoire : jamais les chiffres de l'une sous le nom de l'autre. */
export function adopt({ id, status = null, data, todos = [], etag = null, snapshotAt = null }) {
  enterScope(id);
  Object.assign(state, { status, data, etag, todos: Array.isArray(todos) ? todos : [], loading: null, error: null,
    offline: Boolean(snapshotAt), snapshotAt, loadedAt: snapshotAt ? 0 : Date.now() });
  buildIndex();
  if (!snapshotAt) offline.saveSnapshot({ data: state.data, todos: state.todos });
  emit("status"); emit("data"); emit("todos");
}

/** Relit les données après une écriture. Sans réseau, garde celles à l'écran : l'écriture y est déjà. */
export const refresh = () => load({ force: true }).catch((error) => { if (!error.network || !state.data) throw error; });

let revalidateTimer = null;
/** Revalidation en arrière-plan (regroupée) : n'émet que si les données ont changé. */
export function revalidate({ delay = 250 } = {}) {
  clearTimeout(revalidateTimer);
  return new Promise((resolve) => {
    revalidateTimer = setTimeout(() => {
      load({ force: true }).then(resolve, () => resolve(state));
    }, delay);
  });
}

export async function loadStatus({ force = false } = {}) {
  if (state.status && !force) return state.status;
  const from = scopeId();
  const known = await get("/api/status").catch((error) => {
    if (error.status !== 404 || state.data) throw error; // déjà à l'écran : core/collections.js en ouvre une autre
    offline.forgetSnapshot(collectionId()).catch(() => {}); // accès retiré : sa copie ne doit pas rester lisible ici
    setCollection(null); // collection gardée hors ligne, qui n'est plus partagée : celle que le serveur propose
    return get("/api/status");
  });
  if (from !== scopeId()) return state.status;
  state.status = known;
  setCollection(state.status?.collection?.id);
  const username = state.status?.account?.username;
  // Attendu : la copie hors ligne et la file doivent s'ouvrir au nom de ce compte. Sans stockage, tant pis.
  if (username) await offline.setUser({ id: state.status.me?.id, username }, state.status.collection?.id).catch(() => {});
  emit("status");
  return state.status;
}

export async function reloadTodos() {
  state.todos = await get("/api/todos");
  buildIndex();
  offline.saveSnapshot({ data: state.data, todos: state.todos });
  emit("todos"); emit("data");
}

// ------------------------------------------------------------------ écriture
/** Modifie localement un tome (sans appel serveur) puis notifie. Renvoie la fonction d'annulation. */
export function patchVolume(id, patch) {
  const v = volume(id);
  if (!v) return () => {};
  if ("read" in patch) patch = { ...patch, read_on: patch.read ? v.read_on || state.data?.today || null : null }; // jour du geste (core/journey.js)
  const before = Object.fromEntries(Object.keys(patch).map((k) => [k, v[k]]));
  Object.assign(v, patch);
  emit("data");
  return () => { Object.assign(v, before); emit("data"); };
}
export function patchEdition(id, patch) {
  const e = edition(id);
  if (!e) return () => {};
  const before = Object.fromEntries(Object.keys(patch).map((k) => [k, e[k]]));
  Object.assign(e, patch);
  buildIndex();
  emit("data");
  return () => { Object.assign(e, before); buildIndex(); emit("data"); };
}
export function patchSettings(values) {
  if (state.data) state.data.settings = { ...state.data.settings, ...values };
  emit("data");
}

/**
 * Écriture optimiste : `apply()` modifie l'état local et renvoie une fonction d'annulation ;
 * `run()` fait l'appel serveur. Refus → annulation + erreur relancée. Succès → revalidation.
 *   await store.mutate({ apply: () => store.patchVolume(id, { state: "possede" }),
 *                        run: () => send(`/api/volumes/${id}/owned`, "PUT", { owned: true }) });
 */
export const mutate = (action) => hold(change(action));
async function change({ apply, run, revalidate: again = true }) {
  const undo = apply ? apply() : null;
  try {
    const result = await run();
    if (again && !result?.queued) revalidate();
    return result;
  } catch (error) {
    if (typeof undo === "function") undo();
    throw error;
  }
}

// Écriture enregistrée sur l'appareil : visible tout de suite, dans la collection qu'elle vise seulement.
offline.onWritten((item) => {
  if (item.collection !== collectionId() || !applyWrite(state, item)) return;
  buildIndex();
  emit("data");
  if (item.path.startsWith("/api/todos")) emit("todos");
});
// Refusée : seul le serveur sait ce qui reste vrai.
// Partie après coup : les compteurs calculés ici laissent la place à ceux du serveur.
offline.onSent((collections) => { if (collections.has(collectionId())) revalidate(); });
offline.setBefore(({ path, collection }) => {
  const v = collection === collectionId() && path.endsWith("/owned") ? volume(decodeURIComponent(path.split("/")[3])) : null;
  return v && { state: v.state, acquired_at: v.acquired_at || null };
});
offline.onRefused((item) => { if (item.collection === collectionId()) { state.etag = null; revalidate({ delay: 0 }); } });

// Revalidation au retour sur l'onglet (au plus une fois par minute).
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible" && state.data && Date.now() - state.loadedAt > 60000) revalidate({ delay: 0 });
});
offline.onReconnect(() => revalidate({ delay: 0 }));
