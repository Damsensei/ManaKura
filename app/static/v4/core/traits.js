/* Caractéristiques d'un personnage : six valeurs tirées des genres des mangas lus. Fonctions pures, rien n'est enregistré.
   La matrice classes/05-caracteristiques.json dit quelles familles (03-titres.json) nourrissent chaque caractéristique ;
   les poids des genres sont ceux des classes (02-genres.json).

   Une série partage ses tomes lus entre les familles de ses genres. `read` absent (Viewer) : ses tomes possédés. */

import { genreRule, shares } from "./classes.js";
import { num } from "./format.js";

const text = (v) => typeof v === "string" && v.trim() !== "";

/** Matrice prête, ou null si elle est absente ou incohérente : jamais appliquée à moitié. */
export function prepareTraits(raw, rules) {
  const list = raw?.caracteristiques;
  if (!rules?.archetypes || raw?.version !== rules.version || !Array.isArray(list) || !list.length) return null;
  const known = new Set([...rules.archetypes.values()].map((a) => a.famille));
  const families = list.flatMap((c) => c?.familles || []);
  const sound = list.every((c) => text(c?.id) && text(c.libelle) && Array.isArray(c.familles) && c.familles.length)
    && new Set(list.map((c) => c.id)).size === list.length && new Set(families).size === families.length && families.every((f) => known.has(f));
  return sound ? list.map((c) => ({ id: c.id, label: c.libelle, families: c.familles })) : null;
}

/** Ce que veut dire chaque caractéristique (identifiants de la matrice). Une nouvelle s'affiche sans phrase. */
const MEANING = {
  force: "Se battre et se dépasser.", defense: "Protéger les siens et tenir bon.", coeur: "Soigner, aimer, faire rire.",
  magie: "Plier l'invisible à sa volonté.", agilite: "Explorer, se faufiler, aller vite.", savoir: "Comprendre, prévoir, inventer.",
};

/** Les genres qui nourrissent chaque caractéristique, lus dans les matrices : [{ id, label, meaning, families, genres }]. */
export function traitSources(rules) {
  if (!rules?.traits || !rules.genres) return [];
  const all = [...rules.genres.byId.values()].filter((g) => g.archetype && g.poids);
  return rules.traits.map(({ id, label, families }) => ({ id, label, families, meaning: MEANING[id] || "",
    genres: all.filter((g) => families.includes(rules.archetypes.get(g.archetype).famille)).sort((a, b) => b.poids - a.poids || a.genre.localeCompare(b.genre, "fr")).map((g) => g.genre) }));
}

const weight = (s) => s.read ?? s.owned ?? 0;

/** [{ id, label, value, hint }] dans l'ordre de la matrice, ou [] si les règles manquent. `hint` : les genres qui l'ont nourrie. */
export function traits(series, rules) {
  if (!rules?.traits || !rules.genres) return [];
  const byFamily = new Map(rules.traits.flatMap((t) => t.families.map((f) => [f, t.id])));
  const found = new Map(rules.traits.map((t) => [t.id, { value: 0, genres: new Map() }]));
  const traitOf = (archetype) => byFamily.get(rules.archetypes.get(archetype)?.famille);
  for (const s of series || []) {
    const volumes = weight(s);
    if (!volumes) continue;
    for (const [archetype, share] of shares(s, rules.genres)) {
      const trait = found.get(traitOf(archetype));
      if (trait) trait.value += share * volumes;
    }
    for (const rule of new Set((s.genres || []).map((g) => genreRule(g, rules.genres)))) {
      const trait = rule?.archetype && rule.poids ? found.get(traitOf(rule.archetype)) : null;
      if (trait) trait.genres.set(rule.genre, (trait.genres.get(rule.genre) || 0) + volumes);
    }
  }
  return rules.traits.map(({ id, label, families }) => {
    const { value, genres } = found.get(id);
    return { id, label, value: Math.round(value), hint: ranked(genres).slice(0, 2).map((g) => g.label).join(", ") || families.join(", ") };
  });
}

const ranked = (counts) => [...counts].map(([label, volumes]) => ({ label, volumes })).sort((a, b) => b.volumes - a.volumes || a.label.localeCompare(b.label, "fr"));

/** Genres les plus lus (possédés pour un Viewer) : [{ label, volumes }]. Un tome compte dans chacun des genres de sa série ; un genre
    absent de la matrice n'en est pas un (une démographie rangée là, par exemple). */
export function topGenres(series, rules, limit = 4) {
  if (!rules?.genres) return [];
  const counts = new Map();
  for (const s of series || []) for (const label of new Set((s.genres || []).map((g) => genreRule(g, rules.genres)?.genre))) if (label && weight(s)) counts.set(label, (counts.get(label) || 0) + weight(s));
  return ranked(counts).slice(0, limit);
}

/** « Action (42), Fantasy (30) ». */
export const genresText = (genres) => genres.map((g) => `${g.label} (${num(g.volumes)})`).join(", ");
