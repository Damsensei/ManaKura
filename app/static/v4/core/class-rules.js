/* Matrices des classes : lecture des quatre fichiers, une fois par ouverture. Chacun peut manquer sans arrêter les autres
   (core/classes.js décide de ce qui reste possible). Changer une règle = changer le fichier, pas le code. */

import { COLLECTION_HEADER, collectionId, request } from "./api.js";
import { prepare } from "./classes.js";

const FILES = { bases: "01-bases", genres: "02-genres", titles: "03-titres", bonus: "04-bonus" };
let loading = null;

async function read(name) {
  // Collection nommée : la même pour toutes, cette lecture ne s'arrête donc pas quand on en change.
  const options = { noQueue: true, headers: { [COLLECTION_HEADER]: collectionId() || "" } };
  try { return await (await request(`/assets/v4/classes/${name}.json`, options)).json(); } catch { return null; }
}

/** Règles prêtes pour `classify`. Un échec n'est pas gardé : l'affichage suivant réessaie. */
export function classRules() {
  loading ??= (async () => {
    const names = Object.keys(FILES);
    const raw = await Promise.all(names.map((n) => read(FILES[n])));
    const rules = prepare(Object.fromEntries(names.map((n, i) => [n, raw[i]])));
    if (rules.problems.length) {
      console.warn(`Matrices des classes : ${rules.problems.join(" ; ")}`);
      loading = null;
    }
    return rules;
  })();
  return loading;
}
