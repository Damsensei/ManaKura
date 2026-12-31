/* Personnages : une collection = un personnage, sa classe calculée depuis ses séries. Rien n'est enregistré.
   Réunit trois modules qui s'ignorent : la liste (GET /api/personnages), les règles (class-rules.js), le calcul (classes.js). */

import { get } from "./api.js";
import { classRules } from "./class-rules.js";
import { classify } from "./classes.js";
import { collections, currentCollection } from "./collections.js";
import * as offline from "./offline.js";
import * as store from "./store.js";

/** Séries de la collection ouverte, sous la forme attendue par `classify`. Lu dans le store : marche hors ligne. */
export function shownSeries() {
  return store.seriesList().filter((s) => s.owned > 0).map((s) => {
    const { demographic = null, kinds = [], kind_ids: ids = [] } = s.main || {};
    return { id: s.id, demographic, genres: kinds.map((label, i) => ({ id: ids[i] || null, label })) };
  });
}

/** Sans serveur : la collection ouverte depuis le store, les autres depuis la dernière réponse gardée, sinon leur nom seul. */
async function offlineList() {
  const copy = await offline.kept("personnages");
  const here = currentCollection();
  const known = new Map((copy?.value || []).map((c) => [c.id, c]));
  const list = collections().map((c) => {
    const base = { id: c.id, name: c.name, role: c.role, owner: c.owner, archived: Boolean(c.archived_at), shared: c.shared, unavailable: c.unavailable };
    if (c.id !== here?.id) return known.has(c.id) ? { ...known.get(c.id), ...base } : { ...base, owned: null, read: null, series: null };
    const volumes = store.volumes().filter((v) => v.state === "possede");
    return { ...base, owned: volumes.length, read: volumes.filter((v) => v.read).length, series: shownSeries() };
  });
  return { list, at: copy?.at || null };
}

/** { characters: [{ id, name, role, owner, archived, shared, owned, read, unavailable, class }], at } ; `at` : date d'une copie hors ligne. */
export async function loadCharacters() {
  let found;
  try {
    const list = await get("/api/personnages", { noQueue: true });
    offline.keep("personnages", list);
    found = { list, at: null };
  } catch (error) {
    if (!error.network) throw error;
    found = await offlineList();
  }
  const rules = await classRules().catch(() => null);
  const characters = found.list.map(({ series, ...c }) => ({ ...c, class: series ? classify(series, rules) : { available: false, bonus: [] } }));
  return { characters, at: found.at };
}
