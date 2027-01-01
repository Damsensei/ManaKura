/* Matrices des classes : lecture des fichiers, une fois par ouverture. Chacun peut manquer sans arrêter les autres
   (core/classes.js décide de ce qui reste possible). Changer une règle = changer le fichier, pas le code. */

import { COLLECTION_HEADER, collectionId, request } from "./api.js";
import { prepare } from "./classes.js";
import { prepareTraits } from "./traits.js";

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
    const [traits, ...raw] = await Promise.all([read("05-caracteristiques"), ...names.map((n) => read(FILES[n]))]);
    const rules = prepare(Object.fromEntries(names.map((n, i) => [n, raw[i]])));
    rules.traits = prepareTraits(traits, rules);
    if (!rules.traits) rules.problems.push("caractéristiques : absentes ou incohérentes");
    if (rules.problems.length) {
      console.warn(`Matrices des classes : ${rules.problems.join(" ; ")}`);
      loading = null;
    }
    return rules;
  })();
  return loading;
}
