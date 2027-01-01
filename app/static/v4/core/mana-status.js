/* Mana d'un personnage (`mana` de GET /api/personnages), en une phrase commune à l'accueil et à la fiche, et ses potions.
   Le serveur ne donne que des pour cent de la réserve ; le niveau dit combien de points elle contient. Jamais d'argent ici :
   ni montant, ni budget, ni lien vers eux. Règle et exemples : docs/personnage/README.md. */

import { num, plural } from "./format.js";

/** Points d'une réserve pleine : 100 au niveau 1, 10 de plus par niveau. */
export const reserve = (level) => 100 + 10 * (Math.max(1, level || 1) - 1);

/** null (rien à montrer : Viewer, collection illisible, copie d'avant la 0.21.1), ou { text, note, value, max }. */
export function manaStatus(mana, level) {
  if (!Number.isFinite(mana?.charge)) return null;
  const max = reserve(level);
  const points = (part) => Math.round((max * part) / 100);
  const value = points(mana.charge);
  const note = mana.potions ? `${potionCount(mana.potions)} ce mois-ci. Lire un tome rend ${num(points(mana.gain))} mana.`
    : value === max ? "Réserve pleine. Invoquer un tome en consomme, lire en rend."
      : `Lire un tome rend ${num(points(mana.gain))} mana. La réserve se remplit le 1er du mois.`;
  return { text: `${num(value)} / ${num(max)}`, note, value, max };
}

const potionCount = (n) => (n > 3 ? "Plus de 3 potions" : plural(n, "potion"));

/** Étapes du parcours : [{ day, kind, text, editions }]. */
export const potionLines = (mana, name) => (mana?.history || []).map(({ on, potions }) => ({ day: on, kind: "potion", editions: [],
  text: potions > 3 ? `${name} a vidé sa réserve de potions de mana` : `${name} a pris ${potions === 1 ? "une potion" : `${potions} potions`} de mana` }));
