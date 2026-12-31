/* Hors ligne (PWA).
   - Service worker (/sw.js) : coquille applicative, jamais de réponse /api/* en cache.
   - Instantané de /api/data et /api/todos dans IndexedDB : une base par compte (son identifiant, qui
     survit à un changement de nom), un instantané par collection. Un autre compte qui se connecte sur le
     même navigateur efface ce que l'ancien avait lu, jamais ses écritures en attente : elles restent dans sa
     base, que lui seul rouvre, et repartent à son retour.
   - Écritures simples (core/local-writes.js) enregistrées d'abord ici, réseau ou pas, puis envoyées aussitôt : ni attente,
     ni perte si l'onglet se ferme ou si le réseau tombe. Elles gardent leur collection et sont envoyées dans l'ordre au retour
     (au retour du réseau s'il manque) vers cette même collection, même si une autre est ouverte entre-temps ; un refus du
     serveur devient un conflit visible, jamais une perte silencieuse.
   - Déconnexion : base, cache et service worker purgés ; écritures en attente gardées ou effacées, au choix. */

import { isApp } from "./android.js";
import { ApiError, COLLECTION_HEADER, collectionId, request, setAccount, setCollection, setLocalWriter, setNetworkHandler, setOnlineListener } from "./api.js";
import { isoDate } from "./format.js";
import { applyWrite, isLocalFirst } from "./local-writes.js";

const PREFIX = "manga-offline-";
const USER_KEY = "manga-offline-user";
const BEFORE_KEY = "manga-offline-before"; // compte d'avant la dernière connexion (login.js)
const CART = `${PREFIX}panier`; // pages/magasin.js
const COLLECTION_KEY = "manga-offline-collection"; // dernière ouverte : celle à montrer hors ligne
const FIRST = "principale"; // seule collection avant leur arrivée : instantanés et files sans nom de collection
const QUEUEABLE = [
  ["POST", /^\/api\/todos$/], // envoyée d'abord : rejouée, elle ajouterait l'article deux fois
];
const ctx = { db: null, user: null, known: false, offline: false, leaving: false, replaying: null, switching: Promise.resolve(), notify: () => {}, reconnect: new Set(),
  live: new Map(), done: [], before: () => null, later: null, written: new Set(), refused: new Set(), sent: new Set() };

function openDb(name) {
  return new Promise((resolve, reject) => {
    const open = indexedDB.open(name, 1);
    open.onupgradeneeded = () => {
      open.result.createObjectStore("kv");
      open.result.createObjectStore("queue", { keyPath: "id", autoIncrement: true });
      open.result.createObjectStore("conflicts", { keyPath: "id", autoIncrement: true });
    };
    open.onsuccess = () => {
      const db = open.result;
      // Un autre onglet supprime cette base : la garder ouverte le bloquerait, lui et la prochaine ouverture.
      db.onversionchange = () => { db.close(); if (ctx.db === db) ctx.db = null; };
      resolve(db);
    };
    open.onerror = () => reject(open.error);
  });
}
function tx(store, mode, fn) {
  return new Promise((resolve, reject) => {
    const t = ctx.db.transaction(store, mode);
    const result = fn(t.objectStore(store));
    t.oncomplete = () => resolve(result && "result" in result ? result.result : undefined);
    t.onerror = () => reject(t.error);
  });
}
const all = (store) => (ctx.db ? tx(store, "readonly", (s) => s.getAll()) : Promise.resolve([]));

/** Relit une écriture de la file et la change d'un seul tenant, même face à un autre onglet : `change` rend la nouvelle, null pour la
    retirer, rien pour la laisser. Renvoie ce qu'elle était, ou null si elle n'y est plus. */
const edit = (id, change) => new Promise((resolve, reject) => {
  const t = ctx.db.transaction("queue", "readwrite");
  const store = t.objectStore("queue");
  let was = null;
  store.get(id).onsuccess = (e) => {
    was = e.target.result || null;
    const next = was ? change(was) : undefined;
    if (next === null) store.delete(id); else if (next) store.put(next);
  };
  t.oncomplete = () => resolve(was);
  t.onerror = () => reject(t.error);
});

async function ensureDb() {
  if (ctx.db) return;
  let user = null;
  try { user = localStorage.getItem(USER_KEY); } catch { /* stockage indisponible */ }
  if (user && ctx.known && user !== ctx.user) return; // un autre compte s'est connecté dans un autre onglet : sa base n'est pas la nôtre
  if (user) await openUser(user);
}

async function openUser(user) {
  if (ctx.db && ctx.user === user) return;
  ctx.db?.close();
  ctx.user = user;
  ctx.db = await openDb(`${PREFIX}${user}`);
  try { localStorage.setItem(USER_KEY, user); } catch { /* indisponible */ }
}

const deleteDb = (name) => new Promise((resolve) => {
  const r = indexedDB.deleteDatabase(name); r.onsuccess = r.onerror = r.onblocked = () => resolve();
});
const localDbs = async () => (indexedDB.databases ? (await indexedDB.databases()).map((d) => d.name).filter((n) => n?.startsWith(PREFIX)) : []);

/** Base d'un autre compte : ce qu'il avait lu est effacé, ses écritures non envoyées et ses refus restent. */
async function forget(name) {
  const db = await openDb(name);
  const left = await new Promise((resolve) => {
    const t = db.transaction(["kv", "queue", "conflicts"], "readwrite");
    let count = 0;
    t.objectStore("kv").clear();
    for (const store of ["queue", "conflicts"]) t.objectStore(store).count().onsuccess = (e) => { count += e.target.result; };
    t.oncomplete = () => resolve(count);
    t.onerror = () => resolve(1); // dans le doute, on garde
  });
  db.close();
  if (!left) await deleteDb(name);
}

/** Base nommée d'après le nom du compte (versions précédentes) : ses écritures passent dans la nouvelle. */
async function adopt(name) {
  const old = await openDb(name);
  const read = (store) => new Promise((resolve, reject) => {
    const r = old.transaction(store).objectStore(store).getAll(); r.onsuccess = () => resolve(r.result); r.onerror = () => reject(r.error);
  });
  for (const store of ["queue", "conflicts"]) {
    const items = await read(store);
    if (items.length) await tx(store, "readwrite", (s) => { for (const { id, ...item } of items) s.add(item); }); // eslint-disable-line no-unused-vars
  }
  old.close();
  await deleteDb(name);
}

/** Compte et collection confirmés par le serveur (/api/status) : { id, username }. Un appel à la fois. */
export function setUser(account, collection = null) {
  // Lecture en cours à la déconnexion : sa réponse ne doit pas recréer la base qui vient d'être effacée.
  if (isApp || ctx.leaving || !("indexedDB" in window)) return Promise.resolve();
  const run = ctx.switching.then(() => switchUser(account, collection));
  ctx.switching = run.catch(() => {});
  return run;
}

async function switchUser({ id, username }, collection) {
  const user = id || username;
  if (!user) return;
  const first = !ctx.known || ctx.user !== user;
  let before = null;
  try {
    before = localStorage.getItem(BEFORE_KEY) || localStorage.getItem(USER_KEY);
    if (collection) localStorage.setItem(COLLECTION_KEY, collection);
  } catch { /* indisponible */ }
  await openUser(user);
  setAccount(id);
  if (first) {
    const others = new Set([...await localDbs(), ...(before ? [`${PREFIX}${before}`] : [])]);
    others.delete(`${PREFIX}${user}`);
    others.delete(CART);
    const former = `${PREFIX}${username}`;
    if (others.delete(former)) await adopt(former);
    await Promise.all([...others].map(forget));
    if (before && before !== user && before !== username) {
      await deleteDb(CART);
      try { sessionStorage.clear(); } catch { /* indisponible */ }
    }
    try { localStorage.removeItem(BEFORE_KEY); } catch { /* indisponible */ }
  }
  ctx.known = true;
  banner(); // la collection est connue : dire si des écritures en attente en visent une autre
  // Retour de l'auteur : ses écritures repartent. Sans attendre : l'envoi peut lui-même être en train d'appeler setUser.
  if (first && (await all("queue")).length) replay().then(() => ctx.reconnect.forEach((fn) => fn())).catch(() => {});
}

const snapshotKey = () => `snapshot:${collectionId() || FIRST}`;

export async function saveSnapshot({ data, todos }) {
  const key = snapshotKey(); // celle de ces données, même si une autre s'ouvre pendant l'écriture
  try {
    await ensureDb();
    if (!ctx.db || !data) return;
    await tx("kv", "readwrite", (s) => { s.put({ at: Date.now(), data, todos }, key); s.delete("snapshot"); });
  } catch { /* quota, navigation privée : l'instantané est un confort */ }
}

/** Copie d'une collection précise sur cet appareil : { at, data, todos }, ou null. */
export async function peekSnapshot(collection) {
  await ensureDb();
  const copy = (ctx.db ? await tx("kv", "readonly", (s) => s.get(`snapshot:${collection}`)) : null) || null;
  if (copy) for (const item of await localWrites(collection, Infinity)) applyWrite(copy, item);
  return copy;
}

/** Collection ouverte depuis sa copie, serveur injoignable. */
export function showOffline(collection) {
  ctx.offline = true;
  try { localStorage.setItem(COLLECTION_KEY, collection); } catch { /* indisponible */ }
  banner();
}

/** Petites réponses du compte à relire hors ligne (liste des collections, vue d'ensemble). */
export async function keep(name, value) {
  try {
    await ensureDb();
    if (ctx.db) await tx("kv", "readwrite", (s) => s.put({ at: Date.now(), value }, `compte:${name}`));
  } catch { /* quota, navigation privée */ }
}
export async function kept(name) {
  try {
    await ensureDb();
    return (ctx.db ? await tx("kv", "readonly", (s) => s.get(`compte:${name}`)) : null) || null;
  } catch { return null; }
}

/** Liste reçue du serveur : ce qui vient d'une collection qui n'y est plus quitte ce navigateur. */
export async function keepCollections(list) {
  try {
    await ensureDb();
    if (!ctx.db) return;
    const ids = new Set(list.map((c) => c.id));
    await tx("kv", "readwrite", (s) => {
      s.getAllKeys().onsuccess = (e) => { for (const key of e.target.result) if (String(key).startsWith("snapshot:") && !ids.has(key.slice(9))) s.delete(key); };
      s.get("compte:collections").onsuccess = (e) => {
        if (e.target.result?.value?.some((c) => !ids.has(c.id))) for (const name of ["ensemble", "personnages"]) s.delete(`compte:${name}`);
        s.put({ at: Date.now(), value: list }, "compte:collections");
      };
    });
  } catch { /* quota, navigation privée */ }
}

/** Collection supprimée : sa copie de lecture quitte ce navigateur. */
export async function forgetSnapshot(collection) {
  try {
    await ensureDb();
    if (ctx.db) await tx("kv", "readwrite", (s) => s.delete(`snapshot:${collection}`));
    if (localStorage.getItem(COLLECTION_KEY) === collection) localStorage.removeItem(COLLECTION_KEY);
  } catch { /* stockage indisponible : rien n'y est rangé */ }
}

export async function loadSnapshot() {
  await ensureDb();
  if (!ctx.db) return null;
  // Serveur injoignable dès l'ouverture : la dernière collection affichée ici.
  try { if (!collectionId()) setCollection(localStorage.getItem(COLLECTION_KEY)); } catch { /* indisponible */ }
  const snap = await tx("kv", "readonly", (s) => s.get(snapshotKey()))
    || ((collectionId() || FIRST) === FIRST ? await tx("kv", "readonly", (s) => s.get("snapshot")) : null);
  if (snap) { ctx.offline = true; banner(); }
  return snap || null;
}

export function onReconnect(fn) { ctx.reconnect.add(fn); return () => ctx.reconnect.delete(fn); }

// ------------------------------------------------------------------ file d'attente
async function handleNetworkError({ path, method, body, collection }) {
  ctx.offline = true;
  const queueable = QUEUEABLE.some(([m, re]) => m === method && re.test(path));
  if (method === "GET" || !queueable || !ctx.db || (body !== undefined && body !== null && typeof body !== "object")) {
    banner();
    throw new ApiError(method === "GET" ? "Serveur injoignable." : "Serveur injoignable : cette action nécessite le serveur.", { network: true });
  }
  await tx("queue", "readwrite", (s) => s.add({ path, method, body: body ?? null, collection: collection || FIRST, at: Date.now() }));
  banner();
  ctx.notify("Hors ligne : modification enregistrée, elle sera envoyée au retour du serveur.");
  return queuedAnswer();
}

/* Enregistrer d'abord ici. `live` : écritures dont la page attend encore la réponse (PATIENCE au plus) ; `done` : envoyées depuis peu, à remettre sur une réponse du serveur partie avant elles. */
const PATIENCE = 800;
const RETRY = 30_000;
/** Prévenu de chaque écriture dès qu'elle est enregistrée ici / refusée après coup par le serveur. */
export function onWritten(fn) { ctx.written.add(fn); return () => ctx.written.delete(fn); }
export function onRefused(fn) { ctx.refused.add(fn); return () => ctx.refused.delete(fn); }
/** Prévenu des collections dont des écritures viennent de partir sans que la page les attende encore. */
export function onSent(fn) { ctx.sent.add(fn); return () => ctx.sent.delete(fn); }
/** `fn(item)` : état du tome avant l'écriture ({ state, acquired_at }), pour pouvoir le rendre ; null si inconnu. */
export function setBefore(fn) { ctx.before = fn; }
const queuedAnswer = (local = null) => new Response(JSON.stringify({ status: "en_attente", queued: true, local }), { status: 202, headers: { "Content-Type": "application/json" } });

function writeLocally({ path, method, body, collection }) {
  if (!ctx.db || ctx.leaving || !collection || !isLocalFirst(method, path) || (body !== undefined && body !== null && typeof body !== "object")) return null;
  const dated = /\/(owned|read|read-until)$/.test(path) ? { ...body, day: isoDate(new Date()) } : body ?? null; // le jour du geste, pas celui de l'envoi
  const item = { path, method, body: dated, collection, at: Date.now() };
  return writeFirst({ ...item, before: ctx.before(item) });
}
async function writeFirst(item) {
  let id;
  try { id = await tx("queue", "readwrite", (s) => s.add(item)); } catch { return null; } // quota, navigation privée : envoi direct
  ctx.written.forEach((fn) => fn(item));
  const answer = new Promise((resolve) => { ctx.live.set(id, resolve); });
  const push = async () => { // un envoi déjà en cours a pu s'arrêter juste avant celle-ci
    for (let left = 3; left && ctx.live.has(id) && await replay().catch(() => false); left -= 1);
    ctx.live.get(id)?.(null);
  };
  push();
  const result = await Promise.race([answer, new Promise((resolve) => { setTimeout(resolve, PATIENCE, null); })]);
  ctx.live.delete(id);
  if (result?.error) throw result.error;
  if (result?.response) return result.response;
  if (ctx.offline) ctx.notify("Hors ligne : modification enregistrée, elle sera envoyée au retour du serveur.");
  banner();
  return queuedAnswer(id);
}

/** « Annuler » une possession enregistrée ici sans réponse du serveur. Pas encore partie : retirée de la file. Déjà traitée : renvoie ce
    qu'il faut rendre au serveur ({ undo }). Partie sans réponse connue : l'inverse prend sa place dans la file. */
export async function cancelWrite(id) {
  for (let round = 0; round < 2; round += 1) {
    const item = await edit(id, (q) => (q.sending ? undefined : q.tried ? { ...q, path: "/api/owned/undo", method: "POST", body: givenBack(q), before: null, tried: false } : null));
    if (!item) {
      const done = (await answers()).find((a) => a.id === id);
      if (!done) break;
      return done.undo ? { undo: done.undo } : {};
    }
    if (!item.sending) {
      ctx.written.forEach((fn) => fn({ ...item, body: { owned: !item.body?.owned, state: item.before?.state } })); // l'écran revient avec elle
      ctx.refused.forEach((fn) => fn(item));
      if (item.tried) replay().catch(() => {});
      banner();
      return {};
    }
    await replay().catch(() => {}); // en train de partir, d'ici ou d'un autre onglet : attendre ce qu'il en est
  }
  throw new ApiError("Annulation impossible pour l'instant : modifiez le tome depuis sa fiche.");
}
/** État d'avant d'une possession, dans la forme de POST /api/owned/undo. */
const givenBack = (item) => ({ items: [{ volume_id: decodeURIComponent(item.path.split("/")[3]), owned: !item.body.owned, at: item.before?.acquired_at || null }] });
/** Dernières possessions traitées par le serveur : { id, undo } (undo null : refusée). Sur l'appareil, pour tous les onglets. */
const answers = async () => (await tx("kv", "readonly", (s) => s.get("annuler"))) || [];
async function answered(item, response) {
  if (!item.path.endsWith("/owned")) return;
  let undo = response ? (await response.clone().json().catch(() => ({}))).undo || null : null;
  // Renvoyée après une réponse perdue : le serveur l'avait déjà faite, et décrit cet état-là comme celui d'avant.
  if (undo && (item.tried || item.sending) && undo.items?.[0]?.owned === item.body?.owned) undo = givenBack(item);
  const known = await answers();
  await tx("kv", "readwrite", (s) => s.put([...known.slice(-49), { id: item.id, undo }], "annuler"));
}

/** Écritures d'une collection que le serveur n'avait peut-être pas encore quand il a répondu : en attente, ou envoyées depuis `since`. */
export async function localWrites(collection, since) {
  const waiting = await all("queue").catch(() => []);
  return [...ctx.done.filter((d) => d.at >= since).map((d) => d.item), ...waiting].filter((i) => (i.collection || FIRST) === (collection || FIRST));
}

/** Écritures de ce compte pas encore envoyées, et refus pas encore lus. */
export const pending = async () => ({ waiting: (await all("queue")).length, refused: (await all("conflicts")).length });

/** Envoie la file ; vrai si elle est vide. Un seul envoi à la fois : un second appel attend la fin de celui en cours. Même règle entre
    onglets quand le navigateur le permet, sinon chacun enverrait la file. */
export function replay() {
  ctx.replaying ??= (navigator.locks ? navigator.locks.request("mt4:file-hors-ligne", sendQueue) : sendQueue()).finally(() => { ctx.replaying = null; });
  return ctx.replaying;
}

// Refus qui ne juge pas l'écriture (autre compte connecté, trop de demandes, serveur ou collection indisponible) : elle attend.
const LATER = new Set([412, 429, 502, 503, 504]);
/** Rend une écriture à la file. `tried` : le serveur l'a peut-être faite sans que la réponse arrive. */
const release = (id, tried) => edit(id, ({ sending, ...q }) => ({ ...q, tried: q.tried || tried })); // eslint-disable-line no-unused-vars

async function sendQueue() {
  if (!ctx.db) return false;
  const gone = new Set(); // collections servies sans que la page attende encore
  const asleep = new Set(); // collections indisponibles : les autres continuent
  let sent = 0;
  let emptied = false;
  try {
    if (!ctx.known && (await all("queue")).length) { // page ouverte hors ligne : la session est-elle toujours celle de ce compte ?
      const status = await request("/api/status", { noQueue: true, headers: { [COLLECTION_HEADER]: "" } }).then((r) => r.json());
      await setUser({ id: status.me?.id, username: status.account?.username });
    }
    for (;;) { // relue à chaque tour : une écriture annulée entre-temps ne part pas
      const next = (await all("queue")).find((q) => !asleep.has(q.collection || FIRST));
      if (!next) break;
      const item = await edit(next.id, (q) => ({ ...q, sending: true }));
      if (!item) continue;
      const live = ctx.live.get(item.id);
      try {
        const response = await request(item.path, { method: item.method, body: item.body ?? undefined, noQueue: true, background: true, headers: { [COLLECTION_HEADER]: item.collection || FIRST } });
        ctx.done = [...ctx.done.slice(-199), { item, at: performance.now() }];
        await answered(item, response).catch(() => {});
        if (live && ctx.live.has(item.id)) live({ response });
        else { sent += 1; gone.add(item.collection || FIRST); }
      } catch (error) {
        const later = LATER.has(error?.status);
        if (error?.status === 401 || error?.network || later) await release(item.id, (Boolean(error.network) && navigator.onLine !== false) || [502, 504].includes(error.status)); // sans réseau, rien n'est parti
        if (error?.status === 401) return false; // session expirée : la file attend la reconnexion
        if (error?.network) { ctx.offline = true; break; } // toujours hors ligne : on garde la file
        if (later) {
          ctx.notify(`${error.message} Vos modifications hors ligne restent en attente.`);
          if (error.status !== 503) break;
          asleep.add(item.collection || FIRST);
          continue;
        }
        const refused = error?.detail === "Collection introuvable." ? "vous n'avez plus accès à cette collection" : error.message;
        const { id, sending, tried, before, ...rest } = item; // eslint-disable-line no-unused-vars
        await answered(item, null).catch(() => {});
        if (live && ctx.live.has(id)) live({ error }); // la page est encore là pour le dire
        else await tx("conflicts", "readwrite", (s) => s.add({ ...rest, error: refused, at: Date.now() }));
        ctx.refused.forEach((fn) => fn(item));
      }
      await tx("queue", "readwrite", (s) => s.delete(item.id));
    }
    emptied = !(await all("queue")).length;
  } catch (error) {
    if (!error?.network) throw error;
    ctx.offline = true;
  }
  if (sent) ctx.notify(`${sent} modification(s) hors ligne envoyée(s).`);
  if (gone.size) ctx.sent.forEach((fn) => fn(gone));
  if (!emptied) { clearTimeout(ctx.later); ctx.later = setTimeout(() => replay().catch(() => {}), RETRY); } // le navigateur n'annonce pas toujours le retour du réseau
  banner();
  return emptied;
}

function backOnline() {
  if (!ctx.offline) return;
  ctx.offline = false;
  replay().finally(() => { ctx.reconnect.forEach((fn) => fn()); retryFailedView(); });
}

/** Retour du réseau : un écran resté en erreur (module de page introuvable hors ligne,
    collection non chargée…) est relancé par son propre bouton « Réessayer », sans action. */
function retryFailedView() {
  if (navigator.onLine === false) return;
  const retry = document.querySelector("#view .error-state button");
  if (retry) retry.click();
}

function onBrowserOnline() {
  if (ctx.offline) { backOnline(); return; }
  replay().finally(retryFailedView);
}

// ------------------------------------------------------------------ bandeau
function describe({ path, body }) {
  if (path.endsWith("/owned")) return body?.owned === false ? "Retirer un tome" : "Marquer un tome possédé";
  if (path === "/api/owned/undo") return "Annulation d'une possession";
  if (path.endsWith("/follow")) return "Suivi d'une édition";
  if (/\/read(-until)?$/.test(path)) return "Lecture";
  return path === "/api/todos" ? "Ajout à la liste d'achats" : "Liste d'achats";
}
async function banner() {
  const view = document.getElementById("view");
  if (!view) return;
  let el = document.getElementById("offline-banner");
  if (!el) {
    el = document.createElement("div");
    el.id = "offline-banner";
    el.setAttribute("role", "status");
    el.hidden = true;
    view.before(el);
  }
  const queue = (await all("queue")).filter((q) => !ctx.live.has(q.id)); // en train de partir : rien à annoncer
  const conflicts = await all("conflicts");
  const elsewhere = collectionId() ? queue.filter((q) => (q.collection || FIRST) !== collectionId()).length : 0;
  el.hidden = !ctx.offline && !queue.length && !conflicts.length;
  if (el.hidden) return;
  el.className = `offline-banner${conflicts.length ? " conflict" : ""}`;
  el.replaceChildren();
  const text = document.createElement("span");
  text.textContent = [
    ctx.offline ? "Hors ligne : vous consultez la dernière copie enregistrée sur cet appareil." : "Serveur joignable.",
    queue.length ? `${queue.length} modification(s) en attente d'envoi${elsewhere ? `, dont ${elsewhere} pour une autre collection` : ""}.` : "",
    conflicts.length ? `${conflicts.length} modification(s) refusée(s) par le serveur.` : "",
  ].filter(Boolean).join(" ");
  el.append(text);
  const addButton = (label, fn) => {
    const b = document.createElement("button");
    b.type = "button"; b.className = "btn btn--small"; b.textContent = label;
    b.addEventListener("click", fn);
    el.append(b);
  };
  if (!ctx.offline && queue.length) addButton("Envoyer maintenant", () => replay());
  if (conflicts.length) {
    addButton("Voir le détail", () => {
      const lines = conflicts.map((c) => `• ${describe(c)}, le ${new Date(c.at).toLocaleDateString("fr-FR")} : ${c.error}`).join("\n");
      // Liste en texte brut, assez rare pour ne pas mériter un écran dédié.
      if (confirm(`Modifications refusées (rien n'a été écrasé) :\n\n${lines}\n\nEffacer cette liste ?`)) {
        tx("conflicts", "readwrite", (s) => s.clear()).then(banner);
      }
    });
  }
}

// ------------------------------------------------------------------ déconnexion
/** `keep` : les écritures en attente de ce compte restent. Celles des autres comptes restent toujours. */
export async function purge({ keep = false } = {}) {
  ctx.db?.close();
  ctx.db = null;
  let user = null;
  try {
    user = localStorage.getItem(USER_KEY);
    localStorage.removeItem(USER_KEY);
    localStorage.removeItem(COLLECTION_KEY);
    sessionStorage.clear();
  } catch { /* indisponible */ }
  const own = user && `${PREFIX}${user}`;
  await Promise.all([...new Set([CART, ...(own ? [own] : []), ...await localDbs()])].map((name) => (
    name === CART || (name === own && !keep) ? deleteDb(name) : forget(name))));
  if (window.caches) await Promise.all((await caches.keys()).map((k) => caches.delete(k)));
  const registrations = navigator.serviceWorker ? await navigator.serviceWorker.getRegistrations() : [];
  await Promise.all(registrations.map((r) => r.unregister()));
}

/** Déconnexion complète : purge locale puis fin de session serveur. */
export async function logout({ keep = false } = {}) {
  ctx.leaving = true;
  await purge({ keep }).catch(() => {});
  await request("/api/logout", { method: "POST", body: {} }).catch(() => {});
  location.href = "/login";
}

// ------------------------------------------------------------------ installation (PWA)
let installPrompt = null;
window.addEventListener("beforeinstallprompt", (e) => { e.preventDefault(); installPrompt = e; });
window.addEventListener("appinstalled", () => { installPrompt = null; });
/** Invite d'installation du navigateur si disponible (Chrome/Edge/Android), sinon null. */
export const getInstallPrompt = () => installPrompt;
export const isInstalled = () => isApp || window.matchMedia?.("(display-mode: standalone)").matches || navigator.standalone === true;

/** Démarrage : service worker, gestionnaire réseau, rejeu au retour. `notify` = toast. */
export function init({ notify } = {}) {
  if (notify) ctx.notify = notify;
  if (isApp) return; // application Android : les données et leur moteur sont sur le téléphone
  setLocalWriter(writeLocally);
  setNetworkHandler(handleNetworkError);
  setOnlineListener(backOnline);
  window.addEventListener("online", onBrowserOnline);
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
  ensureDb().then(banner).catch(() => {});
}
