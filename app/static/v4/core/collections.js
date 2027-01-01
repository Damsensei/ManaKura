/* Collection affichée : liste (GET /api/collections), passage de l'une à l'autre et vue d'ensemble.
   Tant qu'il n'y a qu'une collection (ou que le serveur est plus ancien), rien n'apparaît.

   Changer de collection ne recharge pas l'application. L'ordre compte :
   1. les fenêtres se ferment (une saisie en cours est demandée) ;
   2. l'autre collection est lue en entier pendant que l'ancienne reste affichée et utilisable ;
   3. les écritures commencées dans l'ancienne se terminent chez elle ;
   4. le choix est enregistré, puis tout est remplacé d'un coup (store.adopt) et la même page se redessine.
   Un échec avant l'étape 4 laisse l'ancienne collection telle quelle. Seul le dernier choix compte.

   « Toutes les collections » est un affichage de cet onglet : aucun identifiant n'est inventé, rien n'est enregistré, et
   la collection ouverte reste celle du compte. Les pages sont alors remplacées par pages/ensemble.js. */

import { COLLECTION_HEADER, collectionId, get, send, setGathered, setLostListener, settled } from "./api.js";
import { isApp } from "./android.js";
import * as offline from "./offline.js";
import * as store from "./store.js";
import { closeWindows, current as currentRoute, redraw, setGate } from "./router.js";
import { pruneView } from "./state.js";

const TOGETHER = "mt4:ensemble";
let list = [];
let pending = null; // collection en cours d'ouverture
let together = false;
try { together = sessionStorage.getItem(TOGETHER) === "1"; } catch { /* stockage indisponible */ }
const listeners = new Set();

/** Collections accessibles : [{ id, name, role, owner, archived_at, active, volumes, shared }]. */
export const collections = () => list;
export const hasSeveral = () => list.length > 1;
/** Celles proposées en un geste : ni archivée ni illisible, plus celle qui est affichée. */
export const openCollections = () => list.filter((c) => (!c.archived_at && !c.unavailable) || c.id === currentCollection()?.id);

/** Celle de cette page. « active » vaut pour le compte et a pu changer depuis un autre appareil. */
export function currentCollection() {
  const id = collectionId() || store.status()?.collection?.id;
  return list.find((c) => c.id === id) || (id ? null : list.find((c) => c.active)) || null; // jamais le nom d'une autre
}
export const pendingCollection = () => pending;
/** Collections à réunir : celles qu'on gère. Une collection seulement consultée (Viewer) n'en donne pas les chiffres. */
export const canGather = () => list.filter((c) => c.role !== "lecteur").length > 1;
/** Vue d'ensemble affichée ? Elle n'a de sens qu'avec plusieurs collections. */
export const isTogether = () => together && canGather();
/** Collection affichée en vitrine : séries et tomes seulement (app/vitrine.py). */
export const isViewer = () => Boolean(store.data()?.showcase);
/** Onglet rechargé sur la vue d'ensemble : la liste est nécessaire avant le premier écran. */
export const wantsTogether = () => together;

/** Nom à l'écran ; deux collections de même nom sont distinguées par leur propriétaire, sinon par leur rang. */
export function collectionLabel(c) {
  const same = list.filter((x) => x.name === c.name);
  if (same.length < 2) return c.name;
  if (same.filter((x) => x.owner === c.owner).length === 1) return `${c.name} (${c.owner})`;
  return `${c.name} (${same.indexOf(c) + 1})`;
}

/** Écriture impossible ici : partage en lecture ou collection archivée. */
export const isReadOnly = (c = currentCollection()) => Boolean(c && (c.role === "lecteur" || c.archived_at));

/** Collection à soi, archivée : même les préférences du compte y sont figées (elles sont rangées avec elle). */
export const isArchive = (c = currentCollection()) => Boolean(c?.archived_at && c.role === "proprietaire");

/** Être prévenu quand la liste ou la collection affichée change. Renvoie le désabonnement. */
export function onCollections(fn) { listeners.add(fn); return () => listeners.delete(fn); }
const notify = () => listeners.forEach((fn) => fn());

/** Relit la liste : au démarrage, puis après création, renommage ou archivage (événement mt4:collections). */
export async function loadCollections() {
  const before = isTogether();
  try {
    const found = await get("/api/collections", { noQueue: true, headers: { [COLLECTION_HEADER]: collectionId() || "" } });
    list = Array.isArray(found) ? found : [];
    if (list.length) offline.keepCollections(list);
    if (list.length && collectionId() && !list.some((c) => c.id === collectionId())) lost(collectionId()); // retirée depuis la dernière lecture
  } catch { // hors ligne ou serveur sans collections : garder la dernière liste connue
    if (!list.length) list = (await offline.kept("collections"))?.value || [];
  }
  setGathered(isTogether());
  notify();
  if (before !== isTogether()) redraw(() => null);
  return list;
}

// ------------------------------------------------------------------ changement
let turn = 0; // dernier choix
let lane = Promise.resolve(); // un seul remplacement à la fois
let swapping = 0;

function setPending(id) { pending = id; notify(); }
function setTogether(on) {
  together = on;
  setGathered(isTogether());
  try { if (on) sessionStorage.setItem(TOGETHER, "1"); else sessionStorage.removeItem(TOGETHER); } catch { /* indisponible */ }
}

/** Données de l'autre collection : du serveur, sinon de la copie gardée sur cet appareil. */
async function read(id) {
  try {
    return await store.fetchCollection(id, COLLECTION_HEADER);
  } catch (error) {
    if (!error.network) throw error;
    const copy = await offline.peekSnapshot(id).catch(() => null);
    if (!copy) throw new Error("Hors ligne : cette collection n'a pas encore de copie sur cet appareil. Elle s'ouvrira au retour du serveur.", { cause: error });
    return { id, data: copy.data, todos: copy.todos, snapshotAt: copy.at };
  }
}

/** Fiche d'une série que la nouvelle collection n'a pas : la liste, et la raison. */
function landing(target) {
  if (target) return { target, push: true };
  const { page, params } = currentRoute()?.route ? { page: currentRoute().route.page, params: currentRoute().params } : {};
  if (page !== "serie") return {};
  if (store.data()?.showcase) return store.data().series.some((s) => s.id === params.id) ? {} : { target: "/collection", why: "Cette série n'y figure pas : voici la collection." };
  if (!store.series(params.id)) return { target: "/collection", why: "Cette série n'y figure pas : voici la collection." };
  if (params.volumeId && !store.volume(params.volumeId)) return { target: `/serie/${encodeURIComponent(params.id)}`, why: "Ce tome n'y figure pas : voici la série." };
  return {};
}

/**
 * Ouvre une autre collection sans recharger la page. Renvoie { opened, why } ; opened faux : un choix plus récent l'a
 * remplacé, ou une saisie en cours a été gardée. Lève si elle ne peut pas s'ouvrir : l'ancienne reste affichée.
 * `target` : page à ouvrir dans cette collection, au lieu de la page courante.
 */
export async function openCollection(id, { force = false, target = null } = {}) {
  const mine = ++turn;
  if (id === collectionId() && !swapping && !force) { // déjà là : revenir de la vue d'ensemble, ou renoncer à une ouverture en cours
    setPending(null);
    if (!together) return { opened: true };
    if (!await closeWindows()) return { opened: false };
    if (mine !== turn) return { opened: false };
    let found = {};
    const done = redraw(() => { setTogether(false); found = landing(target); notify(); return found; });
    store.revalidate({ delay: 0 });
    await done;
    return { opened: true, why: found.why };
  }
  setPending(id);
  try {
    if (!await closeWindows({ force }) || mine !== turn) return { opened: false };
    const next = await read(id);
    if (mine !== turn) return { opened: false };
    const step = lane.then(() => swap(next, mine, { force, target }));
    lane = step.catch(() => {}); // libre dès le remplacement : une page lente ne retient pas le choix suivant
    const { opened, done, why } = await step;
    await done;
    return { opened, why };
  } catch (error) {
    if (mine !== turn) return { opened: false };
    throw error;
  } finally {
    if (mine === turn) setPending(null);
  }
}

/** Page et messages figés pendant le remplacement : aucun geste ne naît dans l'une pour finir dans l'autre. */
const freeze = (on) => { for (const el of document.querySelectorAll("#view, .toasts")) el.inert = on; };
const BUSY = "Un enregistrement est encore en cours dans la collection affichée. Réessayez dans un instant.";

async function swap(next, mine, { force, target }) {
  if (mine !== turn) return { opened: false };
  swapping += 1;
  try {
    freeze(true);
    if (!await closeWindows({ force }) || mine !== turn) return { opened: false }; // ouverte pendant la lecture de l'autre
    if (!await settled() && !force) throw new Error(BUSY);
    if (mine !== turn) return { opened: false };
    if (!next.snapshotAt) await send(`/api/collections/${encodeURIComponent(next.id)}/activer`, "POST", {}, { noQueue: true });
    await closeWindows({ force: true });
    if (!await settled() && !force) throw new Error(BUSY);
    list = list.map((c) => ({ ...c, active: c.id === next.id, ...(c.id === next.id && next.status?.collection?.role ? { role: next.status.collection.role } : {}) }));
    pruneView("collection", (view) => (view.filters?.lists?.length ? { filters: { ...view.filters, lists: [] } } : null)); // listes de l'ancienne
    let found = {};
    const done = redraw(() => {
      setTogether(false);
      if (mine === turn) pending = null;
      store.adopt(next);
      found = landing(target);
      return found;
    });
    const me = next.status?.me;
    if (next.snapshotAt) offline.showOffline(next.id);
    else if (next.status?.account?.username) offline.setUser({ id: me?.id, username: next.status.account.username }, next.id).catch(() => {});
    return { opened: true, done, why: found.why };
  } finally { freeze(false); swapping -= 1; }
}

/** Affiche toutes les collections ensemble. Renvoie { opened }. */
export async function openTogether() {
  const mine = ++turn;
  setPending(null);
  if (isTogether()) return { opened: true };
  if (!await closeWindows() || mine !== turn) return { opened: false };
  if (!await settled() || mine !== turn) return { opened: false };
  await redraw(() => { setTogether(true); notify(); return null; });
  return { opened: true };
}

// ------------------------------------------------------------------ accès perdu (partage retiré, collection supprimée ailleurs)
let losing = false;
async function lost(id) {
  if (losing || !store.data() || id !== collectionId()) return;
  losing = true;
  const overview = isTogether();
  try {
    const name = store.status()?.collection?.name || "";
    await loadCollections();
    const next = list.find((c) => c.active && c.id !== id) || list.find((c) => c.id !== id && !c.unavailable);
    if (!list.length) { await offline.forgetSnapshot(id); location.reload(); return; } // plus rien d'ouvert à ce compte
    if (list.some((c) => c.id === id) || !next) return;
    await offline.forgetSnapshot(id);
    await openCollection(next.id, { force: true });
    if (overview) await openTogether();
    window.dispatchEvent(new CustomEvent("mt4:acces-perdu", { detail: { name, next: next.name } }));
  } catch (error) { console.error(error); } finally { losing = false; }
}
setLostListener(lost);

// ------------------------------------------------------------------ pages de la vue d'ensemble
/* Restent telles quelles : ce qui appartient au compte. Tout le reste montre une collection : pages/ensemble.js la
   remplace par un ensemble, ou demande laquelle ouvrir. */
const ACCOUNT_SECTIONS = new Set([undefined, "profil", "compte", "collections", "apparence", "lexique", "credits"]);
/* Viewer : sa vitrine (pages/vitrine.js) partout, sauf son personnage, son profil et ce qui appartient à l'appareil. */
const VIEWER_SECTIONS = new Set(["profil", "compte", "collections", "apparence", "lexique", "credits", ...(isApp ? ["synchro", "mises-a-jour"] : [])]);
export const viewerSection = (id) => VIEWER_SECTIONS.has(id);
/* Personnage : la page choisit elle-même ce qu'elle montre (galerie pour toutes les collections, fiche réduite pour un Viewer). */
setGate((route) => {
  if (!route.route || ["histoire", "personnage"].includes(route.route.page)) return null;
  if (isViewer()) return route.route.page === "parametres" && (!route.params.section || viewerSection(route.params.section)) ? null : "vitrine";
  if (!isTogether()) return null;
  return route.route.page === "parametres" && ACCOUNT_SECTIONS.has(route.params.section) ? null : "ensemble";
});

store.subscribe(notify, "status");
window.addEventListener("mt4:collections", loadCollections);
