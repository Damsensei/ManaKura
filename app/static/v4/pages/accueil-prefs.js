/* Préférences durables (GET/PUT /api/preferences, objet JSON libre remplacé en entier) avec
   repli localStorage si le serveur est injoignable. Utilisé par l'accueil (`home.widgets`) et
   les statistiques (`reading.goals`). PUT remplaçant tout l'objet, on relit l'objet serveur
   juste avant d'écrire et on ne modifie que sa propre branche : les préférences posées par
   d'autres pages (vue de bibliothèque, densité…) sont conservées. */

import { collectionId, get, hold, onScope, scopeId, send } from "../core/api.js";
import { isArchive } from "../core/collections.js";

const FIRST = "principale"; // seule collection avant leur arrivée : copie sans nom de collection
const local = () => (!collectionId() || collectionId() === FIRST ? "mt4:prefs" : `mt4:prefs:${collectionId()}`);
let cache = null;
onScope(() => { cache = null; }); // rangées avec la collection

function readLocal() {
  try { return JSON.parse(localStorage.getItem(local()) || "{}") || {}; } catch { return {}; }
}
function writeLocal(prefs) {
  try { localStorage.setItem(local(), JSON.stringify(prefs)); } catch { /* navigation privée, quota */ }
}

/** Lit la valeur au chemin « a.b » dans un objet. */
export function pick(obj, path) {
  return path.split(".").reduce((o, k) => (o && typeof o === "object" ? o[k] : undefined), obj);
}
function place(obj, path, value) {
  const keys = path.split(".");
  const out = { ...obj };
  let cur = out;
  keys.forEach((k, i) => {
    if (i === keys.length - 1) cur[k] = value;
    else { cur[k] = { ...(cur[k] && typeof cur[k] === "object" ? cur[k] : {}) }; cur = cur[k]; }
  });
  return out;
}

/** Préférences (serveur, sinon copie locale). `source` = "serveur" | "appareil". */
export async function loadPrefs({ force = false } = {}) {
  if (cache && !force) return cache;
  const from = scopeId();
  try {
    const prefs = await get("/api/preferences", { noQueue: true });
    cache = { prefs: prefs && typeof prefs === "object" ? prefs : {}, source: "serveur" };
    writeLocal(cache.prefs);
  } catch (error) {
    if (from !== scopeId()) throw error; // page d'une autre collection : rien à garder
    cache = { prefs: readLocal(), source: "appareil" };
  }
  return cache;
}

/** Valeur au chemin donné (ex. "home.widgets"). */
export async function getPref(path, fallback = null) {
  const { prefs } = await loadPrefs();
  const value = pick(prefs, path);
  return value === undefined ? fallback : value;
}

/**
 * Écrit `value` au chemin donné. Renvoie "serveur" si enregistré côté serveur, "appareil" si
 * seulement en local (serveur injoignable ou refus).
 */
export const setPref = (path, value) => hold(writePref(path, value));
async function writePref(path, value) {
  let base;
  const from = scopeId();
  try { base = await get("/api/preferences", { noQueue: true }); } catch (error) {
    if (from !== scopeId()) throw error; // jamais les préférences de l'une dans l'autre
    base = cache?.prefs ?? readLocal();
  }
  const next = place(base && typeof base === "object" ? base : {}, path, value);
  writeLocal(next);
  if (isArchive()) { cache = { prefs: next, source: "appareil" }; return "appareil"; } // le serveur refuserait
  try {
    await send("/api/preferences", "PUT", next, { noQueue: true });
    cache = { prefs: next, source: "serveur" };
    return "serveur";
  } catch {
    cache = { prefs: next, source: "appareil" };
    return "appareil";
  }
}
