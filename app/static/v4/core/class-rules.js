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
    const [traits, skills, progress, ...raw] = await Promise.all([read("05-caracteristiques"), read("06-competences"), read("07-progression"), ...names.map((n) => read(FILES[n]))]);
    const rules = prepare(Object.fromEntries(names.map((n, i) => [n, raw[i]])));
    if (skills?.version === 2 && Array.isArray(skills.competences) && skills.competences.length === rules.archetypes?.size &&
        new Set(skills.competences.map((s) => s?.archetype)).size === skills.competences.length &&
        skills.competences.every((s) => rules.archetypes.has(s?.archetype) && [..."EDCBAS"].every((r) => s.techniques?.[r]?.nom && s.techniques[r].effet))) {
      rules.techniques = new Map(skills.competences.map((s) => [s.archetype, s.techniques]));
    } else rules.problems.push("compétences indisponibles");
    if (progress?.version === 2 && progress.niveaux?.seuils?.length === 100 && progress.niveaux.seuils.every((n, i, a) => Number.isInteger(n) && (i ? n > a[i - 1] : n === 0)) &&
        Array.isArray(progress.niveaux.paliers) && Array.isArray(progress.hauts_faits) && Array.isArray(progress.messages)) rules.progress = progress;
    else rules.problems.push("progression indisponible");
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
