/* Statut du mana : l'argent réellement dépensé (`mana` de GET /api/personnages), en une phrase commune à l'accueil et à la fiche.
   Avec un budget mensuel : ce qu'il en reste, avec une jauge. Sans budget : ce qui a été consommé ce mois-ci, sans jauge.
   Un constat, jamais une récompense ni un reproche. */

import { eur } from "./format.js";

/** null (rien à montrer : Viewer, collection illisible), ou { title, text, value, max, tone }. `tone` : "danger" au-delà du budget. */
export function manaStatus(mana) {
  if (!mana) return null;
  const { month = 0, budget = null, left = null } = mana;
  if (!(budget > 0) || left === null) {
    return { title: "Mana consommé", text: month ? `${eur(month)} ce mois-ci` : "Rien ce mois-ci", value: null, max: null, tone: null };
  }
  if (left < 0) return { title: "Mana épuisé", text: `${eur(-left)} au-delà du budget de ${eur(budget)}`, value: 0, max: budget, tone: "danger" };
  const title = left === 0 ? "Mana épuisé" : left < budget / 4 ? "Mana bas" : left < budget ? "Mana disponible" : "Mana plein";
  return { title, text: `Reste ${eur(left)} sur ${eur(budget)} ce mois-ci`, value: Math.min(left, budget), max: budget, tone: null };
}
