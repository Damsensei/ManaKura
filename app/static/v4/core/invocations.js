/* Invocations : chaque édition commencée est un esprit, qui change de rang à mesure qu'on lit ses tomes. Fonctions pures, rien n'est
   enregistré. L'élément et le pouvoir viennent des genres de la série et des matrices des classes (02-genres.json, 03-titres.json).
   Rang E à A selon les seuils communs ; S pour une édition achevée intégralement possédée et lue (docs/personnage/README.md). */

import { shares } from "./classes.js";
import { isFinished, nextRank, skill } from "./mana.js";

export const RANKS = ["S", "A", "B", "C", "D", "E"];
const TEAM = 5;
const RESONANCE = 3;

/** Élément de chaque série : Map(id → { label, family, power }). Sans genre reconnu, la série n'y est pas. */
export function elements(series, rules) {
  if (!rules?.genres || !rules.archetypes) return new Map();
  return new Map((series || []).flatMap((s) => {
    const [best] = shares(s, rules.genres).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
    const found = best && rules.archetypes.get(best[0]);
    return found ? [[s.id, { id: found.id, techniques: rules.techniques?.get(found.id), label: found.libelle, family: found.famille, power: found.role }]] : [];
  }));
}

/** Esprits éveillés, du plus puissant au moins puissant : rang, puis tomes lus, puis titre. */
export function spirits({ editions, volumesOf, today, known = new Map() }) {
  return editions.flatMap((edition) => {
    const volumes = volumesOf(edition.id);
    const found = skill(edition, volumes, today);
    if (!found) return [];
    const next = found.rank !== "S" ? nextRank(found.read, found.total, isFinished(edition, volumes, today) ? "S" : "A") : null;
    return [{ edition, ...found, next, element: known.get(edition.series_id) || null }];
  }).sort((a, b) => RANKS.indexOf(a.rank) - RANKS.indexOf(b.rank) || b.read - a.read || a.edition.series.localeCompare(b.edition.series, "fr") || a.edition.id.localeCompare(b.edition.id));
}

/** L'équipe : les plus puissants, et la famille en résonance quand au moins trois la partagent. */
export function team(all) {
  const members = all.slice(0, TEAM);
  const count = new Map();
  for (const { element } of members) if (element) count.set(element.family, (count.get(element.family) || 0) + 1);
  const [family, size] = [...count].sort((a, b) => b[1] - a[1])[0] || [];
  return { members, resonance: size >= RESONANCE ? { family, size } : null };
}
