/* Collection affichée : liste (GET /api/collections), sélecteur de la coquille et changement.
   Tant qu'il n'y a qu'une collection (ou que le serveur est plus ancien), rien n'apparaît.

   Changer de collection recharge la page : aucun écran, brouillon ou cache en mémoire de l'ancienne
   collection ne peut ainsi survivre dans la nouvelle. */

import { get, send } from "./api.js";
import * as store from "./store.js";

let list = [];
const listeners = new Set();

/** Collections accessibles : [{ id, name, role, owner, archived_at, active, volumes, shared }]. */
export const collections = () => list;
export const hasSeveral = () => list.length > 1;

/** Celle de cette page. /api/status répond pour la collection de l'onglet ; « active » vaut pour le
    compte et a pu changer depuis un autre appareil. */
export function currentCollection() {
  const id = store.status()?.collection?.id;
  return list.find((c) => c.id === id) || list.find((c) => c.active) || null;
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
  try {
    const found = await get("/api/collections", { noQueue: true });
    list = Array.isArray(found) ? found : [];
  } catch { /* hors ligne ou serveur sans collections : garder la dernière liste connue */ }
  notify();
  return list;
}

/** Ouvre une autre collection : choix enregistré par le serveur, puis page rechargée sur l'accueil. */
export async function openCollection(id) {
  await send(`/api/collections/${encodeURIComponent(id)}/activer`, "POST", {}, { noQueue: true });
  history.replaceState(null, "", "#/");
  location.reload();
}

store.subscribe(notify, "status");
window.addEventListener("mt4:collections", loadCollections);
