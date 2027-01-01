/* Niveau d'un personnage, calculé depuis son expérience (XP = tomes possédés et lus). Jamais depuis une dépense.
   Atteindre le niveau n demande 5·n·(n−1)/2 XP : 5 pour le 2, 15 pour le 3, 50 pour le 5, 225 pour le 10. */

const needed = (level) => (5 * level * (level - 1)) / 2;

/** { level, xp, from, to, left } : `from` et `to` = XP de début et de fin du niveau, `left` = XP avant le suivant. */
export function levelOf(xp) {
  const value = Math.max(0, Math.floor(Number(xp) || 0));
  let level = 1;
  while (needed(level + 1) <= value) level += 1;
  return { level, xp: value, from: needed(level), to: needed(level + 1), left: needed(level + 1) - value };
}
