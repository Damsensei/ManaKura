/* Personnages : une collection = un personnage. Classe, niveau et caractéristiques sont calculés depuis ses séries ; son nom et le style
   du portrait sont enregistrés. Réunit des modules qui s'ignorent : la liste (GET /api/personnages), les règles (class-rules.js) et les
   calculs (classes.js, traits.js, level.js). */

import { get, send, collectionId } from "./api.js";
import { classRules } from "./class-rules.js";
import { classify } from "./classes.js";
import { collections, currentCollection, isReadOnly, isTogether } from "./collections.js";
import { evaluate } from "./progression.js";
import { elements } from "./powers.js";
import { experience, levelOf } from "./level.js";
import { hasXp } from "./mana.js";
import * as offline from "./offline.js";
import * as store from "./store.js";
import { topGenres, traitSources, traits } from "./traits.js";

/** Nom du personnage ; sans nom propre, celui de sa collection. */
export const displayName = (c) => c?.character || c?.name || "Ma collection";

/** Séries de la collection ouverte, sous la forme attendue par `classify` et `traits`. Lu dans le store : marche hors ligne. */
export function shownSeries() {
  return store.seriesList().filter((s) => s.owned > 0).map((s) => {
    const { demographic = null, kinds = [], kind_ids: ids = [] } = s.main || {};
    const read = s.editions.reduce((n, e) => n + store.volumesOf(e.id).filter(hasXp).length, 0);
    return { id: s.id, demographic, genres: kinds.map((label, i) => ({ id: ids[i] || null, label })), owned: s.owned, read };
  });
}

/** Sans serveur : la collection ouverte depuis le store (nom du personnage et mana : dernière réponse gardée), les autres depuis
    cette réponse, sinon leur nom seul. La vitrine d'un Viewer n'a pas les tomes un à un : sa copie suffit. */
async function offlineList() {
  const copy = await offline.kept("personnages");
  const here = currentCollection();
  const known = new Map((copy?.value || []).map((c) => [c.id, c]));
  const list = collections().map((c) => {
    const base = { id: c.id, name: c.name, role: c.role, owner: c.owner, archived: Boolean(c.archived_at), shared: c.shared, unavailable: c.unavailable };
    const old = known.get(c.id) || { character: null, mana: null, owned: null, read: null, series: null };
    if (c.id !== here?.id || !store.data() || store.data().showcase) return { ...old, ...base };
    const volumes = store.volumes().filter((v) => v.state === "possede");
    return { ...old, ...base, owned: volumes.length, read: volumes.filter(hasXp).length, series: shownSeries() };
  });
  return { list, at: copy?.at || null };
}

/** { characters: [{ id, name, character, role, owner, archived, shared, unavailable, owned, read, mana, class, traits, sources, genres, elements, level }], at }
    `sources` : ce qui nourrit chaque caractéristique ; `genres` : les plus lus ; `level` : null pour un Viewer ; `at` : date d'une copie hors ligne. */
export async function loadCharacters() {
  let found;
  try {
    const list = await get("/api/personnages", { noQueue: true });
    // Garder une seule copie après la fusion des records.
    found = { list, at: null };
  } catch (error) {
    if (!error.network) throw error;
    found = await offlineList();
  }
  const rules = await classRules().catch(() => null);
  const characters = found.list.map(({ series, ...c }) => ({
    character: null, mana: null, ...c,
    progress: rules?.progress, sources: traitSources(rules),
    candidate: series ? classify(series, rules) : { available: false, bonus: [] },
    traits: traits(series, rules), genres: topGenres(series, rules), elements: elements(series, rules),
    level: c.read === null || c.read === undefined ? null : levelOf(experience(c.owned, c.read), rules?.progress),
  }));
  for (const c of characters) {
    c.class = c.identity ? { ...c.candidate, ...c.identity, available: true } : c.candidate;
  }
  const here = characters.find((c) => c.id === currentCollection()?.id);
  if (here?.level && !isTogether() && store.data() && !store.data().showcase) {
    here.source = { editions: store.editions(), volumesOf: store.volumesOf, today: store.data().today, known: here.elements };
    here.result = evaluate(here.source, here.progress, here.records);
    const { changes } = here.result;
    if (!found.at && !isReadOnly() && here.id === collectionId() && (changes.awards.length || Object.keys(changes.ranks).length)) {
      try {
        here.records = await send("/api/personnage/records", "POST", changes, { noQueue: true });
        const saved = found.list.find((c) => c.id === here.id);
        saved.records = here.records;

      } catch (error) {
        if (error?.name === "AbortError") throw error;
        here.pendingRecords = true;
      }
    }
  }
  if (!found.at) offline.keep("personnages", found.list);
  return { characters, at: found.at };
}
