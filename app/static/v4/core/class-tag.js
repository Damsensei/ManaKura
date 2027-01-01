/* Classe du personnage affiché, pour l'en-tête. Calculée après coup depuis le store : si les règles manquent, rien ne s'affiche
   et rien d'autre ne change. */

import { shownSeries } from "./characters.js";
import { classRules } from "./class-rules.js";
import { classify } from "./classes.js";
import { isTogether, onCollections } from "./collections.js";
import * as store from "./store.js";

let title = null;
let timer = null;
const listeners = new Set();

/** Titre de la classe, ou null (vue d'ensemble, règles absentes, pas encore calculé). */
export const currentClass = () => title;
/** Prévenu quand le titre change. Renvoie le désabonnement. */
export function onClass(fn) { listeners.add(fn); return () => listeners.delete(fn); }

async function compute() {
  let next = null;
  try {
    const rules = await classRules();
    if (store.data() && !store.data().showcase && !isTogether()) next = store.data().character_identity?.title || classify(shownSeries(), rules).title;
  } catch { /* règles illisibles : pas de classe */ }
  if (next === title) return;
  title = next;
  listeners.forEach((fn) => fn());
}
const later = () => { clearTimeout(timer); timer = setTimeout(compute, 60); };
store.subscribe(later, "data");
onCollections(later);
